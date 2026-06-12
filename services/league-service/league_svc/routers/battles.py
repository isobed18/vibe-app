"""
Battle feed endpoints for league-service.
Posts are fetched via HTTP from content-service when needed.
"""
import httpx
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, Query
from jose import jwt
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session
from typing import List, Optional

from league_svc.database import get_db
from league_svc.core.auth import get_current_user_id
from league_svc.models.league import Matchup, MatchupStatus, LeagueMember, RankedQueueEntry, League, LeagueType
from pydantic import BaseModel
from league_svc.config import ALGORITHM, CONTENT_SERVICE_URL, SECRET_KEY, FREESTYLE_VIBE

router = APIRouter(prefix="", tags=["battles"])


def _fetch_post(post_id: str, rater_id: str) -> Optional[dict]:
    """Fetch post data from content-service."""
    try:
        token = jwt.encode(
            {"sub": rater_id, "exp": datetime.utcnow() + timedelta(minutes=5)},
            SECRET_KEY,
            algorithm=ALGORITHM,
        )
        r = httpx.get(
            f"{CONTENT_SERVICE_URL}/posts/{post_id}",
            headers={"Authorization": f"Bearer {token}"},
            timeout=3.0,
        )
        if r.status_code == 200:
            return r.json()
    except Exception:
        pass
    return None


def _build_battle(matchup: Matchup, current_user_id: str) -> dict:
    from league_svc.core.services import fetch_usernames

    c_post = _fetch_post(matchup.challenger_post_id, current_user_id) if matchup.challenger_post_id else None
    o_post = _fetch_post(matchup.opponent_post_id, current_user_id) if matchup.opponent_post_id else None
    status_val = matchup.status.value if hasattr(matchup.status, 'value') else matchup.status
    # Rank tiers + avatars for both fighters — powers the VS rank animations.
    profiles = fetch_usernames([matchup.challenger_id, matchup.opponent_id])
    c_prof = profiles.get(matchup.challenger_id, {})
    o_prof = profiles.get(matchup.opponent_id, {})
    # While the duel awaits approval nobody may see the opponent's video:
    # participants see only their own side, spectators see neither.
    if status_val == "pending":
        if current_user_id != matchup.challenger_id:
            c_post = None
        if current_user_id != matchup.opponent_id:
            o_post = None
    return {
        "matchup_id": matchup.id,
        "league_id": matchup.league_id,
        "vibe_id": matchup.vibe_id,
        "status": status_val,
        "challenger_id": matchup.challenger_id,
        "opponent_id": matchup.opponent_id,
        "challenger_post": c_post,
        "opponent_post": o_post,
        "challenger_rank": c_prof.get("rank_tier"),
        "opponent_rank": o_prof.get("rank_tier"),
        "challenger_avatar": c_prof.get("avatar_url"),
        "opponent_avatar": o_prof.get("avatar_url"),
        "challenger_username": c_prof.get("username"),
        "opponent_username": o_prof.get("username"),
        "winner_id": matchup.winner_id,
        "challenger_approved": bool(matchup.challenger_approved),
        "opponent_approved": bool(matchup.opponent_approved),
        "created_at": matchup.created_at,
        "resolved_at": matchup.resolved_at,
    }


@router.get("/feed/battles", response_model=List[dict])
def battle_feed(
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=30),
    league_id: Optional[str] = Query(None),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    my_league_ids = [
        m.league_id for m in db.query(LeagueMember).filter(LeagueMember.user_id == user_id).all()
    ]
    visible_league_ids = my_league_ids or ["__none__"]

    q = db.query(Matchup).filter(
        or_(
            and_(
                Matchup.league_id.in_(visible_league_ids),
                or_(
                    Matchup.status == MatchupStatus.active,
                    # Pending approvals are only the fighters' business.
                    and_(
                        Matchup.status == MatchupStatus.pending,
                        or_(Matchup.challenger_id == user_id, Matchup.opponent_id == user_id),
                    ),
                ),
            ),
            # Global ranked battles are public once both sides approve, even if
            # the spectator has not explicitly joined the synthetic league.
            and_(
                Matchup.league_id == "RANKED_GLOBAL",
                Matchup.status == MatchupStatus.active,
            ),
        ),
    )
    if league_id:
        q = q.filter(Matchup.league_id == league_id)

    matchups = q.order_by(Matchup.created_at.desc()).offset((page - 1) * limit).limit(limit).all()
    return [_build_battle(m, user_id) for m in matchups]


@router.get("/battles/active", response_model=List[dict])
def active_battles(
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    my_league_ids = [
        m.league_id for m in db.query(LeagueMember).filter(LeagueMember.user_id == user_id).all()
    ]
    if not my_league_ids:
        return []
    matchups = db.query(Matchup).filter(
        Matchup.league_id.in_(my_league_ids),
        Matchup.status != MatchupStatus.resolved,
    ).order_by(Matchup.created_at.desc()).all()
    return [_build_battle(m, user_id) for m in matchups]


@router.get("/battles/{matchup_id}", response_model=dict)
def get_battle(
    matchup_id: str,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    matchup = db.query(Matchup).filter(Matchup.id == matchup_id).first()
    if not matchup:
        raise HTTPException(404, "Battle bulunamadı")
    is_member = db.query(LeagueMember).filter(
        LeagueMember.league_id == matchup.league_id,
        LeagueMember.user_id == user_id,
    ).first()
    if not is_member:
        raise HTTPException(403, "Bu battle'a erişim izniniz yok")
    return _build_battle(matchup, user_id)


class RankedEnterReq(BaseModel):
    vibe_id: Optional[str] = None   # None/empty → freestyle queue (no weekly vibe)
    post_id: str

@router.post("/battles/ranked/enter")
def enter_ranked_queue(
    req: RankedEnterReq,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """
    Enter the ranked queue. Delegates to the same matchmaking core the
    internal (post-creation) path uses, so promo-aware opponent selection,
    post publishing, notifications and the live match_found event behave
    identically no matter how the queue was entered.
    """
    from league_svc.routers.internal import RankedEnterInternal, internal_enter_ranked_queue

    return internal_enter_ranked_queue(
        RankedEnterInternal(user_id=user_id, vibe_id=req.vibe_id, post_id=req.post_id),
        db=db,
    )


@router.post("/battles/{matchup_id}/approve")
def approve_battle(
    matchup_id: str,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Approve a pending VS. When BOTH sides approve, the duel goes public:
    posts are published, voting opens, and both players are notified."""
    from league_svc.routers.internal import _notify_user, _publish_posts

    matchup = db.query(Matchup).filter(Matchup.id == matchup_id).first()
    if not matchup:
        raise HTTPException(404, "Battle bulunamadı")
    if user_id not in (matchup.challenger_id, matchup.opponent_id):
        raise HTTPException(403, "Bu düellonun tarafı değilsin")
    status_val = matchup.status.value if hasattr(matchup.status, "value") else matchup.status
    if status_val != "pending":
        raise HTTPException(400, "Bu düello onay aşamasında değil")

    if user_id == matchup.challenger_id:
        matchup.challenger_approved = True
    else:
        matchup.opponent_approved = True

    both = bool(matchup.challenger_approved and matchup.opponent_approved)
    ready_for_voting = bool(both and matchup.challenger_post_id and matchup.opponent_post_id)
    if ready_for_voting:
        matchup.status = MatchupStatus.active
        _publish_posts([matchup.challenger_post_id, matchup.opponent_post_id])
        for uid in (matchup.challenger_id, matchup.opponent_id):
            _notify_user(
                uid, "battle_live",
                "Düello yayında! ⚔️",
                "İki taraf da onayladı — oylama başladı. Bol şans!",
                related_id=matchup.id,
            )
    elif both:
        for uid in (matchup.challenger_id, matchup.opponent_id):
            _notify_user(
                uid,
                "battle_posts_needed",
                "Düello onaylandı, post bekleniyor",
                "İki taraf da onayladı. Oylamanın başlaması için iki video da yüklenmeli.",
                related_id=matchup.id,
            )
    else:
        other = matchup.opponent_id if user_id == matchup.challenger_id else matchup.challenger_id
        _notify_user(
            other, "battle_approval",
            "Rakibin düelloyu onayladı ✅",
            "Senin onayın bekleniyor — onaylayınca oylama başlar.",
            related_id=matchup.id,
        )

    db.commit()
    return {"status": "active" if ready_for_voting else "pending",
            "challenger_approved": bool(matchup.challenger_approved),
            "opponent_approved": bool(matchup.opponent_approved)}


@router.post("/battles/{matchup_id}/decline")
def decline_battle(
    matchup_id: str,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Decline a pending VS (MMR dodge rules):

    - the innocent side is automatically re-queued with the same post
    - the decliner's ranked post is withdrawn so they can submit a new one
    - repeated declines carry an ESCALATING RP penalty (first 3 are free),
      tracked and decayed by user-service like a matchmaking dodge timer
    """
    from league_svc.routers.internal import (
        RankedEnterInternal,
        _notify_user,
        internal_enter_ranked_queue,
    )
    from league_svc.config import USER_SERVICE_URL, CONTENT_SERVICE_URL

    matchup = db.query(Matchup).filter(Matchup.id == matchup_id).first()
    if not matchup:
        raise HTTPException(404, "Battle bulunamadı")
    if user_id not in (matchup.challenger_id, matchup.opponent_id):
        raise HTTPException(403, "Bu düellonun tarafı değilsin")
    status_val = matchup.status.value if hasattr(matchup.status, "value") else matchup.status
    if status_val != "pending":
        raise HTTPException(400, "Bu düello onay aşamasında değil")

    matchup.status = MatchupStatus.declined
    decliner_is_challenger = user_id == matchup.challenger_id
    innocent_id = matchup.opponent_id if decliner_is_challenger else matchup.challenger_id
    innocent_post = matchup.opponent_post_id if decliner_is_challenger else matchup.challenger_post_id
    decliner_post = matchup.challenger_post_id if decliner_is_challenger else matchup.opponent_post_id
    db.commit()

    # Escalating dodge penalty via user-service (it owns the RP ledger).
    penalty = {}
    try:
        r = httpx.post(f"{USER_SERVICE_URL}/internal/users/{user_id}/register-decline", timeout=5.0)
        if r.status_code == 200:
            penalty = r.json()
    except Exception:
        pass

    # Withdraw the decliner's ranked post so they can re-shoot and re-enter.
    if decliner_post:
        try:
            httpx.post(f"{CONTENT_SERVICE_URL}/posts/internal/deactivate",
                       json={"post_id": decliner_post}, timeout=5.0)
        except Exception:
            pass

    # Auto re-queue the innocent side with the same post.
    requeue = {}
    if innocent_post:
        try:
            requeue = internal_enter_ranked_queue(
                RankedEnterInternal(user_id=innocent_id, vibe_id=matchup.vibe_id, post_id=innocent_post),
                db=db,
            )
        except Exception:
            requeue = {"status": "requeue_failed"}

    _notify_user(
        innocent_id, "battle_declined",
        "Rakibin düelloyu reddetti 😕",
        "Sorun değil — aynı postunla otomatik olarak tekrar sıraya alındın.",
        related_id=matchup.id,
    )

    return {"status": "declined", "penalty": penalty, "innocent_requeue": requeue}


@router.get("/battles/ranked/status")
def ranked_queue_status(
    vibe_id: Optional[str] = None,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    q = db.query(RankedQueueEntry).filter(
        RankedQueueEntry.user_id == user_id
    )
    if vibe_id:
        q = q.filter(RankedQueueEntry.vibe_id == vibe_id)

    entry = q.order_by(RankedQueueEntry.joined_at.desc()).first()
    if not entry:
        return {"status": "none"}
    return {"status": entry.status.value if hasattr(entry.status, 'value') else entry.status}


class CustomChallengeReq(BaseModel):
    opponent_id: str
    vibe_id: Optional[str] = None   # optional — None → freestyle custom battle


@router.post("/battles/custom/challenge")
def challenge_friend(
    req: CustomChallengeReq,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    custom_league_id = "CUSTOM_BATTLES"
    cl = db.query(League).filter(League.id == custom_league_id).first()
    if not cl:
        cl = League(
            id=custom_league_id,
            name="Custom Challenges",
            creator_id="system",
            league_type=LeagueType.private,
            is_rank_league=False,
        )
        db.add(cl)
        db.flush()
    elif cl.league_type != LeagueType.private:
        cl.league_type = LeagueType.private

    # Ensure both users are members of the CUSTOM_BATTLES league
    for uid in [user_id, req.opponent_id]:
        member = db.query(LeagueMember).filter(
            LeagueMember.league_id == custom_league_id,
            LeagueMember.user_id == uid,
        ).first()
        if not member:
            db.add(LeagueMember(league_id=custom_league_id, user_id=uid))

    # Create the Matchup (vibe optional — freestyle custom battle when absent)
    matchup = Matchup(
        league_id=custom_league_id,
        vibe_id=req.vibe_id or FREESTYLE_VIBE,
        challenger_id=user_id,
        opponent_id=req.opponent_id,
        status=MatchupStatus.pending,
        challenger_approved=True,
    )
    db.add(matchup)
    db.commit()
    db.refresh(matchup)

    # Notify opponent they have been challenged
    challenger_name = user_id
    try:
        from league_svc.core.services import get_username
        challenger_name = get_username(user_id)
    except Exception:
        pass

    try:
        from league_svc.routers.internal import _notify_user
        _notify_user(
            req.opponent_id,
            "custom_battle_invite",
            f"@{challenger_name} seni düelloya davet etti! ⚔️",
            "Meydan okumayı kabul et ve kombinini yükle!",
            related_id=matchup.id,
        )
    except Exception:
        pass

    return {"status": "pending", "matchup_id": matchup.id}
