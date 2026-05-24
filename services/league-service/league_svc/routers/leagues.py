import random
import string
from fastapi import APIRouter, Depends, HTTPException, status, Query, BackgroundTasks
from sqlalchemy.orm import Session
from typing import List, Optional

from league_svc.database import get_db
from league_svc.core.auth import get_current_user_id
from league_svc.core.services import fetch_usernames
from league_svc.models.league import League, LeagueMember, LeagueType, Matchup, MatchupStatus
from league_svc.schemas.league import LeagueCreate, LeagueOut, LeagueDetailOut, LeagueMemberOut, MatchupOut

router = APIRouter(prefix="/leagues", tags=["leagues"])


def _generate_join_code() -> str:
    return "".join(random.choices(string.ascii_uppercase + string.digits, k=8))


def _league_to_dict(league: League) -> dict:
    """Convert League ORM → plain dict (avoids Pydantic touching ORM relationships)."""
    return {
        "id": league.id,
        "name": league.name,
        "description": league.description,
        "league_type": league.league_type,
        "join_code": league.join_code,
        "max_members": league.max_members,
        "is_active": league.is_active,
        "is_rank_league": league.is_rank_league,
        "rank_tier_requirement": league.rank_tier_requirement,
        "created_at": league.created_at,
    }


def _league_to_out(league: League, db: Session) -> LeagueOut:
    count = db.query(LeagueMember).filter(LeagueMember.league_id == league.id).count()
    return LeagueOut(**_league_to_dict(league), member_count=count)


@router.post("", response_model=LeagueOut, status_code=status.HTTP_201_CREATED)
def create_league(
    body: LeagueCreate,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    join_code = _generate_join_code() if body.league_type == LeagueType.private else None
    league = League(
        name=body.name,
        description=body.description,
        creator_id=user_id,
        season_id=body.season_id,
        league_type=body.league_type,
        join_code=join_code,
        max_members=body.max_members,
    )
    db.add(league)
    db.flush()
    member = LeagueMember(league_id=league.id, user_id=user_id)
    db.add(member)
    db.commit()
    db.refresh(league)
    return _league_to_out(league, db)


@router.get("", response_model=List[LeagueOut])
def list_leagues(
    search: Optional[str] = Query(None),
    my_leagues: bool = Query(False),
    skip: int = 0,
    limit: int = 20,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    q = db.query(League).filter(League.is_active.is_(True))
    if my_leagues:
        joined_ids = [m.league_id for m in db.query(LeagueMember).filter(LeagueMember.user_id == user_id).all()]
        q = q.filter(League.id.in_(joined_ids))
    else:
        q = q.filter(League.league_type == LeagueType.public)
    if search:
        q = q.filter(League.name.ilike(f"%{search}%"))
    leagues = q.offset(skip).limit(limit).all()
    return [_league_to_out(lg, db) for lg in leagues]


@router.get("/{league_id}", response_model=LeagueDetailOut)
def get_league(
    league_id: str,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    league = db.query(League).filter(League.id == league_id, League.is_active.is_(True)).first()
    if not league:
        raise HTTPException(status_code=404, detail="League not found")

    members = (
        db.query(LeagueMember)
        .filter(LeagueMember.league_id == league_id)
        .order_by(LeagueMember.points.desc())
        .all()
    )

    # Batch-fetch usernames from user-service
    user_ids = [m.user_id for m in members]
    user_profiles = fetch_usernames(user_ids)

    member_outs = [
        LeagueMemberOut(
            user_id=m.user_id,
            username=user_profiles.get(m.user_id, {}).get("username", m.user_id),
            avatar_url=user_profiles.get(m.user_id, {}).get("avatar_url"),
            points=m.points,
            rank=m.rank,
            wins=m.wins,
            losses=m.losses,
            xp_earned=m.xp_earned,
            rank_tier=user_profiles.get(m.user_id, {}).get("rank_tier"),
        )
        for m in members
    ]

    return LeagueDetailOut(
        **_league_to_dict(league),
        member_count=len(member_outs),
        members=member_outs,
    )


@router.post("/{league_id}/join", response_model=LeagueMemberOut)
def join_league(
    league_id: str,
    join_code: Optional[str] = Query(None),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    league = db.query(League).filter(League.id == league_id, League.is_active.is_(True)).first()
    if not league:
        raise HTTPException(404, "League not found")
    if league.league_type == LeagueType.private and join_code != league.join_code:
        raise HTTPException(403, "Invalid join code")
    existing = db.query(LeagueMember).filter(
        LeagueMember.league_id == league_id, LeagueMember.user_id == user_id
    ).first()
    if existing:
        raise HTTPException(409, "Already a member")
    count = db.query(LeagueMember).filter(LeagueMember.league_id == league_id).count()
    if count >= league.max_members:
        raise HTTPException(409, "League is full")
    member = LeagueMember(league_id=league_id, user_id=user_id)
    db.add(member)
    db.commit()
    db.refresh(member)
    return LeagueMemberOut(
        user_id=user_id, username=user_id, avatar_url=None,
        points=member.points, rank=member.rank, wins=member.wins, losses=member.losses,
    )


@router.post("/{league_id}/leave", status_code=status.HTTP_204_NO_CONTENT)
def leave_league(
    league_id: str,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    league = db.query(League).filter(League.id == league_id).first()
    if not league:
        raise HTTPException(404, "League not found")
    if league.creator_id == user_id:
        raise HTTPException(400, "Creator cannot leave their own league")
    member = db.query(LeagueMember).filter(
        LeagueMember.league_id == league_id, LeagueMember.user_id == user_id
    ).first()
    if not member:
        raise HTTPException(404, "Not a member")
    db.delete(member)
    db.commit()


@router.post("/{league_id}/matchups/generate", response_model=List[MatchupOut])
def generate_matchups(
    league_id: str,
    vibe_id: str = Query(...),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    league = db.query(League).filter(League.id == league_id, League.is_active.is_(True)).first()
    if not league:
        raise HTTPException(404, "League not found")
    if league.creator_id != user_id:
        raise HTTPException(403, "Only the league creator can generate matchups")
    existing = db.query(Matchup).filter(Matchup.league_id == league_id, Matchup.vibe_id == vibe_id).count()
    if existing > 0:
        raise HTTPException(409, "Matchups already generated for this vibe")
    members = db.query(LeagueMember).filter(LeagueMember.league_id == league_id).all()
    if len(members) < 2:
        raise HTTPException(400, "Need at least 2 members")
    ids = [m.user_id for m in members]
    random.shuffle(ids)
    matchups = []
    for i in range(0, len(ids) - 1, 2):
        m = Matchup(league_id=league_id, vibe_id=vibe_id, challenger_id=ids[i], opponent_id=ids[i + 1])
        db.add(m)
        matchups.append(m)
    db.commit()
    for m in matchups:
        db.refresh(m)
    all_user_ids = list({uid for m in matchups for uid in [m.challenger_id, m.opponent_id]})
    profiles = fetch_usernames(all_user_ids)
    return [
        MatchupOut(
            id=m.id, league_id=m.league_id, vibe_id=m.vibe_id,
            challenger_id=m.challenger_id,
            challenger_username=profiles.get(m.challenger_id, {}).get("username", m.challenger_id),
            opponent_id=m.opponent_id,
            opponent_username=profiles.get(m.opponent_id, {}).get("username", m.opponent_id),
            winner_id=m.winner_id, status=m.status,
            challenger_post_id=m.challenger_post_id,
            opponent_post_id=m.opponent_post_id,
            created_at=m.created_at, resolved_at=m.resolved_at,
        )
        for m in matchups
    ]


@router.post("/{league_id}/matchups/resolve")
def resolve_league_matchups(
    league_id: str,
    vibe_id: str = Query(...),
    background_tasks: BackgroundTasks = BackgroundTasks(),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    league = db.query(League).filter(League.id == league_id).first()
    if not league:
        raise HTTPException(404, "League not found")
    if league.creator_id != user_id:
        raise HTTPException(403, "Only the league creator can resolve matchups")
    matchups = db.query(Matchup).filter(
        Matchup.league_id == league_id,
        Matchup.vibe_id == vibe_id,
        Matchup.status != MatchupStatus.resolved,
    ).all()
    from league_svc.core.points import resolve_matchup, refresh_league_ranks
    for matchup in matchups:
        resolve_matchup(db, matchup)
    refresh_league_ranks(db, league_id)
    db.commit()

    members = (
        db.query(LeagueMember)
        .filter(LeagueMember.league_id == league_id)
        .order_by(LeagueMember.points.desc())
        .all()
    )
    user_ids = [m.user_id for m in members]
    user_profiles = fetch_usernames(user_ids)
    standings = [
        {
            "user_id": m.user_id,
            "username": user_profiles.get(m.user_id, {}).get("username", m.user_id),
            "avatar_url": user_profiles.get(m.user_id, {}).get("avatar_url"),
            "points": m.points,
            "rank": m.rank,
            "wins": m.wins,
            "losses": m.losses,
        }
        for m in members
    ]
    from league_svc.routers.websocket import manager
    event = {"type": "standing_update", "data": {"league_id": league_id, "standings": standings}}
    background_tasks.add_task(manager.broadcast_to_league, league_id, event)
    return {"resolved": len(matchups)}


@router.get("/{league_id}/matchups", response_model=List[MatchupOut])
def get_matchups(
    league_id: str,
    vibe_id: Optional[str] = Query(None),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    q = db.query(Matchup).filter(Matchup.league_id == league_id)
    if vibe_id:
        q = q.filter(Matchup.vibe_id == vibe_id)
    matchups = q.all()
    all_user_ids = list({uid for m in matchups for uid in [m.challenger_id, m.opponent_id]})
    profiles = fetch_usernames(all_user_ids) if all_user_ids else {}
    return [
        MatchupOut(
            id=m.id, league_id=m.league_id, vibe_id=m.vibe_id,
            challenger_id=m.challenger_id,
            challenger_username=profiles.get(m.challenger_id, {}).get("username", m.challenger_id),
            opponent_id=m.opponent_id,
            opponent_username=profiles.get(m.opponent_id, {}).get("username", m.opponent_id),
            winner_id=m.winner_id, status=m.status,
            challenger_post_id=m.challenger_post_id,
            opponent_post_id=m.opponent_post_id,
            created_at=m.created_at, resolved_at=m.resolved_at,
        )
        for m in matchups
    ]
