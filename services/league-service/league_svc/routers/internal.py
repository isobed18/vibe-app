"""
Internal service-to-service endpoints for league-service.
These are NOT exposed through the nginx gateway.

Endpoints:
  POST /internal/matchups/attach-post   — attach a post to an existing matchup
  POST /internal/ranked/enter           — auto-enter ranked queue after post creation
"""
import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session
from typing import Optional

from league_svc.database import get_db
from league_svc.models.league import (
    League,
    LeagueType,
    LeagueMember,
    Matchup,
    MatchupStatus,
    RankedQueueEntry,
    QueueStatus,
)
from league_svc.schemas.league import AttachPostRequest, AttachPostOut
from league_svc.config import USER_SERVICE_URL, FREESTYLE_VIBE

logger = logging.getLogger("league_svc.internal")

router = APIRouter(prefix="/internal", tags=["internal"])


# ── Attach post to an existing matchup ───────────────────────────────────────

@router.post("/matchups/attach-post", response_model=AttachPostOut)
def attach_post_to_matchup(
    body: AttachPostRequest,
    db: Session = Depends(get_db),
):
    matchup = (
        db.query(Matchup)
        .filter(
            Matchup.league_id == body.league_id,
            Matchup.vibe_id == body.vibe_id,
            Matchup.status != MatchupStatus.resolved,
            or_(
                Matchup.challenger_id == body.user_id,
                Matchup.opponent_id == body.user_id,
            ),
        )
        .first()
    )
    if not matchup:
        raise HTTPException(status_code=404, detail="No unresolved matchup found for this user")

    was_active = matchup.status == MatchupStatus.active

    if matchup.challenger_id == body.user_id:
        side = "challenger"
        current_post_id = matchup.challenger_post_id
        if current_post_id and current_post_id != body.post_id:
            raise HTTPException(status_code=409, detail="Challenger post already attached")
        matchup.challenger_post_id = body.post_id
    else:
        side = "opponent"
        current_post_id = matchup.opponent_post_id
        if current_post_id and current_post_id != body.post_id:
            raise HTTPException(status_code=409, detail="Opponent post already attached")
        matchup.opponent_post_id = body.post_id

    posts_ready = bool(matchup.challenger_post_id and matchup.opponent_post_id)
    requires_approval = matchup.league_id in {"RANKED_GLOBAL", "CUSTOM_BATTLES"}
    approvals_ready = (not requires_approval) or bool(matchup.challenger_approved and matchup.opponent_approved)
    publish_after_commit: list[str] = []
    notify_after_commit: list[tuple[str, str, str, str]] = []
    if posts_ready and approvals_ready and not was_active:
        matchup.status = MatchupStatus.active
        publish_after_commit = [matchup.challenger_post_id, matchup.opponent_post_id]
        for uid in (matchup.challenger_id, matchup.opponent_id):
            notify_after_commit.append((
                uid,
                "battle_live",
                "Düello yayında! ⚔️",
                "İki tarafın postu ve onayı tamamlandı. Oylama başladı.",
            ))
    elif posts_ready and not was_active:
        for uid in (matchup.challenger_id, matchup.opponent_id):
            notify_after_commit.append((
                uid,
                "battle_posts_ready",
                "Düello postları hazır",
                "İki video yüklendi. Oylamanın başlaması için iki tarafın onayı gerekiyor.",
            ))

    db.commit()
    db.refresh(matchup)
    if publish_after_commit:
        _publish_posts(publish_after_commit)
    for uid, notif_type, title, body_text in notify_after_commit:
        _notify_user(uid, notif_type, title, body_text, related_id=matchup.id)
    status = matchup.status.value if hasattr(matchup.status, "value") else matchup.status
    return AttachPostOut(
        matchup_id=matchup.id,
        side=side,
        status=status,
        challenger_post_id=matchup.challenger_post_id,
        opponent_post_id=matchup.opponent_post_id,
    )


# ── Ranked queue auto-entry ───────────────────────────────────────────────────

class RankedEnterInternal(BaseModel):
    user_id: str
    vibe_id: Optional[str] = None   # None/empty → freestyle queue
    post_id: str


def _fetch_user_rank_points(user_id: str) -> int:
    """Get user's current rank_points from user-service. Defaults to 1000 on error."""
    try:
        resp = httpx.get(
            f"{USER_SERVICE_URL}/internal/users",
            params={"ids": user_id},
            timeout=3.0,
        )
        if resp.status_code == 200:
            data = resp.json()
            return int(data.get(user_id, {}).get("rank_points", 1000))
    except Exception as exc:
        logger.warning("_fetch_user_rank_points failed for %s: %s", user_id, exc)
    return 1000


def _touch_rank_and_get_rp(user_id: str) -> int:
    """
    Apply inactivity decay + stamp ranked activity in user-service, returning the
    (possibly decayed) rank_points for matchmaking. Falls back to a plain RP
    fetch if the decay endpoint is unavailable.
    """
    try:
        resp = httpx.post(
            f"{USER_SERVICE_URL}/internal/users/{user_id}/apply-rank-decay",
            timeout=3.0,
        )
        if resp.status_code == 200:
            return int(resp.json().get("rank_points", 1000))
    except Exception as exc:
        logger.warning("_touch_rank_and_get_rp failed for %s: %s", user_id, exc)
    return _fetch_user_rank_points(user_id)


def _fetch_promo_active(user_id: str) -> bool:
    """Is the user's next ranked match a promotion (rank-up) match?"""
    try:
        r = httpx.get(f"{USER_SERVICE_URL}/internal/users", params={"ids": user_id}, timeout=3.0)
        if r.status_code == 200:
            return bool((r.json().get(user_id) or {}).get("promo_active"))
    except Exception as exc:
        logger.warning("_fetch_promo_active failed for %s: %s", user_id, exc)
    return False


def _publish_posts(post_ids: list[str]) -> None:
    """Tell content-service to flip queued ranked posts public (match found)."""
    from league_svc.config import CONTENT_SERVICE_URL
    try:
        httpx.post(
            f"{CONTENT_SERVICE_URL}/posts/internal/publish",
            json={"post_ids": [pid for pid in post_ids if pid]},
            timeout=5.0,
        )
    except Exception as exc:
        logger.warning("_publish_posts failed for %s: %s", post_ids, exc)


def _ws_match_found(matchup) -> None:
    """Push the match_found event to both players over the live socket.

    Sync endpoints run in a worker thread; the sockets live on the server's
    event loop, so the coroutine is scheduled onto that loop thread-safely.
    """
    import asyncio
    from league_svc.routers.websocket import manager

    event = {
        "type": "match_found",
        "data": {
            "matchup_id": matchup.id,
            "vibe_id": matchup.vibe_id,
            "challenger_id": matchup.challenger_id,
            "opponent_id": matchup.opponent_id,
        },
    }

    async def _send():
        await manager.send_to_user(matchup.challenger_id, event)
        await manager.send_to_user(matchup.opponent_id, event)
        await manager.broadcast_to_league("all", event)

    loop = getattr(manager, "loop", None)
    if loop is None:
        logger.warning("_ws_match_found: no event loop captured yet; skipping WS push")
        return
    try:
        asyncio.run_coroutine_threadsafe(_send(), loop)
    except Exception as exc:
        logger.warning("_ws_match_found failed: %s", exc)


def _notify_user(user_id: str, notif_type: str, title: str, body: str, related_id: Optional[str] = None):
    """Fire-and-forget: create notification + push via user-service."""
    try:
        httpx.post(
            f"{USER_SERVICE_URL}/internal/users/{user_id}/notify",
            json={
                "type": notif_type,
                "title": title,
                "body": body,
                "related_id": related_id,
                "send_push": True,
            },
            timeout=3.0,
        )
    except Exception as exc:
        logger.warning("_notify_user failed for %s: %s", user_id, exc)


def _declined_pair_for_post(
    db: Session,
    *,
    user_id: str,
    opponent_id: str,
    vibe_id: str,
    user_post_id: str,
    opponent_post_id: str,
) -> bool:
    """Avoid rematching the same two users for the same pending post.

    A declined matchup should only block the refused post pairing. If either
    user uploads a new post later, normal matchmaking can consider them again.
    """
    blocked_posts = [pid for pid in [user_post_id, opponent_post_id] if pid]
    if not blocked_posts:
        return False
    return db.query(Matchup.id).filter(
        Matchup.status == MatchupStatus.declined,
        Matchup.vibe_id == vibe_id,
        or_(
            and_(Matchup.challenger_id == user_id, Matchup.opponent_id == opponent_id),
            and_(Matchup.challenger_id == opponent_id, Matchup.opponent_id == user_id),
        ),
        or_(
            Matchup.challenger_post_id.in_(blocked_posts),
            Matchup.opponent_post_id.in_(blocked_posts),
        ),
    ).first() is not None


def _first_allowed_opponent(
    db: Session,
    candidates: list[RankedQueueEntry],
    *,
    user_id: str,
    vibe_id: str,
    post_id: str,
) -> RankedQueueEntry | None:
    for candidate in candidates:
        if not _declined_pair_for_post(
            db,
            user_id=user_id,
            opponent_id=candidate.user_id,
            vibe_id=vibe_id,
            user_post_id=post_id,
            opponent_post_id=candidate.post_id,
        ):
            return candidate
    return None


@router.get("/matchups/involves")
def matchup_involves(user_id: str, post_id: str, db: Session = Depends(get_db)):
    """Is this post part of a matchup the user is fighting in?

    content-service asks before accepting a star rating: players can never
    rate the posts of their OWN battle (neither side).
    """
    m = (
        db.query(Matchup)
        .filter(
            or_(Matchup.challenger_post_id == post_id, Matchup.opponent_post_id == post_id),
            or_(Matchup.challenger_id == user_id, Matchup.opponent_id == user_id),
        )
        .first()
    )
    return {"involved": m is not None, "matchup_id": m.id if m else None}


@router.post("/ranked/enter")
def internal_enter_ranked_queue(
    body: RankedEnterInternal,
    db: Session = Depends(get_db),
):
    """
    Called by content-service after every post creation.
    Auto-enters the user into the ranked queue for the vibe.
    Matches with an opponent if one is waiting in ±300 RP range.
    """
    user_id = body.user_id
    vibe_id = body.vibe_id or FREESTYLE_VIBE
    post_id = body.post_id

    # Skip if user already has a waiting/matched entry for this vibe
    existing = db.query(RankedQueueEntry).filter(
        RankedQueueEntry.user_id == user_id,
        RankedQueueEntry.vibe_id == vibe_id,
        RankedQueueEntry.status == QueueStatus.waiting,
    ).first()
    if existing:
        logger.info("User %s already in ranked queue for vibe %s", user_id, vibe_id)
        return {"status": "already_waiting"}

    # Also skip if there's already an active matchup for this user+vibe
    active_matchup = db.query(Matchup).filter(
        Matchup.vibe_id == vibe_id,
        Matchup.status.in_([MatchupStatus.pending, MatchupStatus.active]),
        or_(
            Matchup.challenger_id == user_id,
            Matchup.opponent_id == user_id,
        ),
    ).first()
    if active_matchup:
        # Attach post to existing matchup
        if active_matchup.challenger_id == user_id and not active_matchup.challenger_post_id:
            active_matchup.challenger_post_id = post_id
        elif active_matchup.opponent_id == user_id and not active_matchup.opponent_post_id:
            active_matchup.opponent_post_id = post_id
        db.commit()
        return {"status": "attached_to_existing", "matchup_id": active_matchup.id}

    # Fetch user's RP for matchmaking, applying inactivity decay on entry.
    user_rp = _touch_rank_and_get_rp(user_id)

    # MMR: a promotion (rank-up) match prefers an opponent from ABOVE — you
    # must beat the tier you're entering. Falls back to the normal window.
    opponent = None
    if _fetch_promo_active(user_id):
        promo_candidates = (
            db.query(RankedQueueEntry)
            .filter(
                RankedQueueEntry.vibe_id == vibe_id,
                RankedQueueEntry.status == QueueStatus.waiting,
                RankedQueueEntry.user_id != user_id,
                RankedQueueEntry.rank_points > user_rp,
                RankedQueueEntry.rank_points <= user_rp + 600,
            )
            .order_by(RankedQueueEntry.rank_points.asc())  # closest above first
            .limit(20)
            .all()
        )
        opponent = _first_allowed_opponent(
            db,
            promo_candidates,
            user_id=user_id,
            vibe_id=vibe_id,
            post_id=post_id,
        )
        if opponent:
            logger.info("Promo match: %s (RP=%d) vs higher-ranked %s (RP=%d)",
                        user_id, user_rp, opponent.user_id, opponent.rank_points)

    # Standard window: ±300 RP, oldest waiter first.
    if opponent is None:
        standard_candidates = (
            db.query(RankedQueueEntry)
            .filter(
                RankedQueueEntry.vibe_id == vibe_id,
                RankedQueueEntry.status == QueueStatus.waiting,
                RankedQueueEntry.user_id != user_id,
                RankedQueueEntry.rank_points >= user_rp - 300,
                RankedQueueEntry.rank_points <= user_rp + 300,
            )
            .order_by(RankedQueueEntry.joined_at.asc())  # oldest waiter first
            .limit(20)
            .all()
        )
        opponent = _first_allowed_opponent(
            db,
            standard_candidates,
            user_id=user_id,
            vibe_id=vibe_id,
            post_id=post_id,
        )

    if opponent:
        # Ensure RANKED_GLOBAL league exists
        global_league_id = "RANKED_GLOBAL"
        gl = db.query(League).filter(League.id == global_league_id).first()
        if not gl:
            gl = League(
                id=global_league_id,
                name="Global Ranked",
                creator_id="system",
                league_type=LeagueType.public,
                is_rank_league=True,
            )
            db.add(gl)
            db.flush()

        # Add both users as league members if not already
        for uid in [opponent.user_id, user_id]:
            member = db.query(LeagueMember).filter(
                LeagueMember.league_id == global_league_id,
                LeagueMember.user_id == uid,
            ).first()
            if not member:
                db.add(LeagueMember(league_id=global_league_id, user_id=uid))

        matchup = Matchup(
            league_id=global_league_id,
            vibe_id=vibe_id,
            challenger_id=opponent.user_id,
            opponent_id=user_id,
            challenger_post_id=opponent.post_id,
            opponent_post_id=post_id,
            # Dual-approval: the VS goes live only after both sides confirm.
            status=MatchupStatus.pending,
        )
        db.add(matchup)
        opponent.status = QueueStatus.matched
        db.commit()
        db.refresh(matchup)

        logger.info(
            "Ranked match created: %s vs %s (vibe=%s, matchup=%s)",
            opponent.user_id, user_id, vibe_id, matchup.id,
        )

        # Posts stay hidden (queued) until BOTH players approve the duel.
        # Live WS event (instant VS screen) + push/in-app notification.
        _ws_match_found(matchup)
        for uid in (opponent.user_id, user_id):
            _notify_user(
                uid,
                "battle_matched",
                "Rakip bulundu! ⚔️",
                "Düelloyu onayla — iki taraf da onaylayınca oylama başlar. "
                "Onaydan önce videonu değiştirebilirsin.",
                related_id=matchup.id,
            )

        return {"status": "matched", "matchup_id": matchup.id}
    else:
        # No opponent yet — join the queue
        entry = RankedQueueEntry(
            user_id=user_id,
            vibe_id=vibe_id,
            post_id=post_id,
            rank_points=user_rp,
            status=QueueStatus.waiting,
        )
        db.add(entry)
        db.commit()
        logger.info("User %s added to ranked queue for vibe %s (RP=%d)", user_id, vibe_id, user_rp)
        return {"status": "waiting"}
