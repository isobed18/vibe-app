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
from sqlalchemy import or_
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

    if matchup.challenger_post_id and matchup.opponent_post_id:
        matchup.status = MatchupStatus.active

    db.commit()
    db.refresh(matchup)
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
        Matchup.status != MatchupStatus.resolved,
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
        if active_matchup.challenger_post_id and active_matchup.opponent_post_id:
            active_matchup.status = MatchupStatus.active
        db.commit()
        return {"status": "attached_to_existing", "matchup_id": active_matchup.id}

    # Fetch user's RP for matchmaking, applying inactivity decay on entry.
    user_rp = _touch_rank_and_get_rp(user_id)

    # Find an opponent waiting for the same vibe in RP range
    opponent = (
        db.query(RankedQueueEntry)
        .filter(
            RankedQueueEntry.vibe_id == vibe_id,
            RankedQueueEntry.status == QueueStatus.waiting,
            RankedQueueEntry.user_id != user_id,
            RankedQueueEntry.rank_points >= user_rp - 300,
            RankedQueueEntry.rank_points <= user_rp + 300,
        )
        .order_by(RankedQueueEntry.joined_at.asc())  # oldest waiter first
        .first()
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
            status=MatchupStatus.active,
        )
        db.add(matchup)
        opponent.status = QueueStatus.matched
        db.commit()
        db.refresh(matchup)

        logger.info(
            "Ranked match created: %s vs %s (vibe=%s, matchup=%s)",
            opponent.user_id, user_id, vibe_id, matchup.id,
        )

        # Notify both players
        _notify_user(
            opponent.user_id,
            "battle_matched",
            "Rakip bulundu! ⚔️",
            "Ranked karşılaşman başladı. Oylamayı takip et!",
            related_id=matchup.id,
        )
        _notify_user(
            user_id,
            "battle_matched",
            "Rakip bulundu! ⚔️",
            "Ranked karşılaşman başladı. Oylamayı takip et!",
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
