"""
Battle feed endpoints for league-service.
Posts are fetched via HTTP from content-service when needed.
"""
import httpx
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, Query
from jose import jwt
from sqlalchemy.orm import Session
from typing import List, Optional

from league_svc.database import get_db
from league_svc.core.auth import get_current_user_id
from league_svc.models.league import Matchup, MatchupStatus, LeagueMember, RankedQueueEntry, QueueStatus, League, LeagueType
from pydantic import BaseModel
from league_svc.config import ALGORITHM, CONTENT_SERVICE_URL, SECRET_KEY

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
    c_post = _fetch_post(matchup.challenger_post_id, current_user_id) if matchup.challenger_post_id else None
    o_post = _fetch_post(matchup.opponent_post_id, current_user_id) if matchup.opponent_post_id else None
    status_val = matchup.status.value if hasattr(matchup.status, 'value') else matchup.status
    return {
        "matchup_id": matchup.id,
        "league_id": matchup.league_id,
        "vibe_id": matchup.vibe_id,
        "status": status_val,
        "challenger_id": matchup.challenger_id,
        "opponent_id": matchup.opponent_id,
        "challenger_post": c_post,
        "opponent_post": o_post,
        "winner_id": matchup.winner_id,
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
    if not my_league_ids:
        return []

    q = db.query(Matchup).filter(
        Matchup.league_id.in_(my_league_ids),
        Matchup.status != MatchupStatus.resolved,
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
    vibe_id: str
    post_id: str

@router.post("/battles/ranked/enter")
def enter_ranked_queue(
    req: RankedEnterReq,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    # Check if already in queue
    existing = db.query(RankedQueueEntry).filter(
        RankedQueueEntry.user_id == user_id,
        RankedQueueEntry.status == QueueStatus.waiting
    ).first()

    if existing:
        return {"status": "waiting", "message": "Already in queue"}

    # Get user's RP via user-service
    user_rp = 1000 # default fallback
    try:
        r = httpx.get(f"{CONTENT_SERVICE_URL.replace('content', 'user')}/users/{user_id}")
        if r.status_code == 200:
            user_rp = r.json().get("rank_points", 1000)
    except Exception:
        pass

    # Find opponent
    opponent = db.query(RankedQueueEntry).filter(
        RankedQueueEntry.vibe_id == req.vibe_id,
        RankedQueueEntry.status == QueueStatus.waiting,
        RankedQueueEntry.user_id != user_id,
        RankedQueueEntry.rank_points >= user_rp - 300,
        RankedQueueEntry.rank_points <= user_rp + 300
    ).first()

    if opponent:
        global_league_id = "RANKED_GLOBAL"
        gl = db.query(League).filter(League.id == global_league_id).first()
        if not gl:
            gl = League(id=global_league_id, name="Global Ranked", creator_id="system", league_type=LeagueType.public, is_rank_league=True)
            db.add(gl)
            db.commit()

        matchup = Matchup(
            league_id=global_league_id,
            vibe_id=req.vibe_id,
            challenger_id=opponent.user_id,
            opponent_id=user_id,
            challenger_post_id=opponent.post_id,
            opponent_post_id=req.post_id,
            status=MatchupStatus.active
        )
        db.add(matchup)
        opponent.status = QueueStatus.matched

        db.commit()
        db.refresh(matchup)
        return {"status": "matched", "matchup_id": matchup.id}
    else:
        entry = RankedQueueEntry(
            user_id=user_id,
            vibe_id=req.vibe_id,
            post_id=req.post_id,
            rank_points=user_rp,
            status=QueueStatus.waiting
        )
        db.add(entry)
        db.commit()
        return {"status": "waiting"}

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
