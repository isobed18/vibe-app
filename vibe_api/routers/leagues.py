import random
import string
import asyncio
from fastapi import APIRouter, Depends, HTTPException, status, Query, BackgroundTasks
from sqlalchemy.orm import Session
from typing import List, Optional
from vibe_api.database import get_db
from vibe_api.models.user import User
from vibe_api.models.league import League, LeagueMember, LeagueType, Matchup, MatchupStatus
from vibe_api.models.vibe import Vibe
from vibe_api.schemas.league import LeagueCreate, LeagueOut, LeagueDetailOut, LeagueMemberOut, MatchupOut, SeasonCreate, SeasonOut
from vibe_api.core.auth import get_current_user, get_admin_user
from vibe_api.core.points import refresh_league_ranks, resolve_matchup
from datetime import datetime, timezone

router = APIRouter(prefix="/leagues", tags=["leagues"])


def _generate_join_code() -> str:
    return "".join(random.choices(string.ascii_uppercase + string.digits, k=8))


def _league_to_out(league: League, db: Session) -> LeagueOut:
    count = db.query(LeagueMember).filter(LeagueMember.league_id == league.id).count()
    data = LeagueOut.model_validate(league)
    data.member_count = count
    return data


@router.post("", response_model=LeagueOut, status_code=status.HTTP_201_CREATED)
def create_league(body: LeagueCreate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    join_code = _generate_join_code() if body.league_type == LeagueType.private else None
    league = League(
        name=body.name,
        description=body.description,
        creator_id=current_user.id,
        season_id=body.season_id,
        league_type=body.league_type,
        join_code=join_code,
        max_members=body.max_members,
    )
    db.add(league)
    db.flush()

    member = LeagueMember(league_id=league.id, user_id=current_user.id)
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(League).filter(League.is_active == True)

    if my_leagues:
        joined_ids = [m.league_id for m in db.query(LeagueMember).filter(LeagueMember.user_id == current_user.id).all()]
        q = q.filter(League.id.in_(joined_ids))
    else:
        q = q.filter(League.league_type == LeagueType.public)

    if search:
        q = q.filter(League.name.ilike(f"%{search}%"))

    leagues = q.offset(skip).limit(limit).all()
    return [_league_to_out(l, db) for l in leagues]


@router.get("/{league_id}", response_model=LeagueDetailOut)
def get_league(league_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    league = db.query(League).filter(League.id == league_id, League.is_active == True).first()
    if not league:
        raise HTTPException(status_code=404, detail="League not found")

    members = (
        db.query(LeagueMember, User)
        .join(User, LeagueMember.user_id == User.id)
        .filter(LeagueMember.league_id == league_id)
        .order_by(LeagueMember.points.desc())
        .all()
    )

    member_outs = [
        LeagueMemberOut(
            user_id=m.user_id,
            username=u.username,
            avatar_url=u.avatar_url,
            points=m.points,
            rank=m.rank,
            wins=m.wins,
            losses=m.losses,
            xp_earned=m.xp_earned,
            rank_tier=u.rank_tier.value if hasattr(u.rank_tier, 'value') else u.rank_tier,
        )
        for m, u in members
    ]

    out = LeagueDetailOut.model_validate(league)
    out.member_count = len(member_outs)
    out.members = member_outs
    return out


@router.post("/{league_id}/join", response_model=LeagueMemberOut)
def join_league(
    league_id: str,
    join_code: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    league = db.query(League).filter(League.id == league_id, League.is_active == True).first()
    if not league:
        raise HTTPException(status_code=404, detail="League not found")

    if league.league_type == LeagueType.private:
        if join_code != league.join_code:
            raise HTTPException(status_code=403, detail="Invalid join code")

    existing = db.query(LeagueMember).filter(
        LeagueMember.league_id == league_id, LeagueMember.user_id == current_user.id
    ).first()
    if existing:
        raise HTTPException(status_code=409, detail="Already a member")

    count = db.query(LeagueMember).filter(LeagueMember.league_id == league_id).count()
    if count >= league.max_members:
        raise HTTPException(status_code=409, detail="League is full")

    member = LeagueMember(league_id=league_id, user_id=current_user.id)
    db.add(member)
    db.commit()
    db.refresh(member)

    return LeagueMemberOut(
        user_id=current_user.id,
        username=current_user.username,
        avatar_url=current_user.avatar_url,
        points=member.points,
        rank=member.rank,
        wins=member.wins,
        losses=member.losses,
    )


@router.post("/{league_id}/leave", status_code=status.HTTP_204_NO_CONTENT)
def leave_league(league_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    league = db.query(League).filter(League.id == league_id).first()
    if not league:
        raise HTTPException(status_code=404, detail="League not found")
    if league.creator_id == current_user.id:
        raise HTTPException(status_code=400, detail="Creator cannot leave their own league")

    member = db.query(LeagueMember).filter(
        LeagueMember.league_id == league_id, LeagueMember.user_id == current_user.id
    ).first()
    if not member:
        raise HTTPException(status_code=404, detail="Not a member")

    db.delete(member)
    db.commit()


@router.post("/{league_id}/matchups/generate", response_model=List[MatchupOut])
def generate_matchups(
    league_id: str,
    vibe_id: str = Query(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    league = db.query(League).filter(League.id == league_id, League.is_active == True).first()
    if not league:
        raise HTTPException(status_code=404, detail="League not found")
    if league.creator_id != current_user.id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Only the league creator can generate matchups")

    vibe = db.query(Vibe).filter(Vibe.id == vibe_id).first()
    if not vibe:
        raise HTTPException(status_code=404, detail="Vibe not found")

    existing = db.query(Matchup).filter(Matchup.league_id == league_id, Matchup.vibe_id == vibe_id).count()
    if existing > 0:
        raise HTTPException(status_code=409, detail="Matchups already generated for this vibe")

    members = db.query(LeagueMember).filter(LeagueMember.league_id == league_id).all()
    if len(members) < 2:
        raise HTTPException(status_code=400, detail="Need at least 2 members to generate matchups")

    ids = [m.user_id for m in members]
    random.shuffle(ids)

    matchups = []
    for i in range(0, len(ids) - 1, 2):
        m = Matchup(
            league_id=league_id,
            vibe_id=vibe_id,
            challenger_id=ids[i],
            opponent_id=ids[i + 1],
        )
        db.add(m)
        matchups.append(m)

    db.commit()
    for m in matchups:
        db.refresh(m)

    return [
        MatchupOut(
            id=m.id,
            league_id=m.league_id,
            vibe_id=m.vibe_id,
            challenger_id=m.challenger_id,
            challenger_username=db.query(User).get(m.challenger_id).username,
            opponent_id=m.opponent_id,
            opponent_username=db.query(User).get(m.opponent_id).username,
            winner_id=m.winner_id,
            created_at=m.created_at,
            resolved_at=m.resolved_at,
        )
        for m in matchups
    ]


@router.post("/{league_id}/matchups/resolve", status_code=status.HTTP_200_OK)
def resolve_league_matchups(
    league_id: str,
    vibe_id: str = Query(...),
    background_tasks: BackgroundTasks = BackgroundTasks(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    league = db.query(League).filter(League.id == league_id).first()
    if not league:
        raise HTTPException(status_code=404, detail="League not found")
    if league.creator_id != current_user.id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Only the league creator can resolve matchups")

    matchups = db.query(Matchup).filter(
        Matchup.league_id == league_id,
        Matchup.vibe_id == vibe_id,
        Matchup.status != MatchupStatus.resolved,
    ).all()

    for matchup in matchups:
        resolve_matchup(db, matchup)

    refresh_league_ranks(db, league_id)
    db.commit()

    # Broadcast updated standings via WebSocket
    members = (
        db.query(LeagueMember, User)
        .join(User, LeagueMember.user_id == User.id)
        .filter(LeagueMember.league_id == league_id)
        .order_by(LeagueMember.points.desc())
        .all()
    )
    standings = [
        {"user_id": m.user_id, "username": u.username, "points": m.points,
         "rank": m.rank, "wins": m.wins, "losses": m.losses}
        for m, u in members
    ]
    from vibe_api.routers.websocket import manager
    event = {"type": "standing_update", "data": {"league_id": league_id, "standings": standings}}
    background_tasks.add_task(manager.broadcast_to_league, league_id, event)

    # Also send matchup_resolved events for each resolved matchup
    for matchup in matchups:
        event2 = {
            "type": "matchup_resolved",
            "data": {
                "matchup_id": matchup.id,
                "winner_id": matchup.winner_id,
                "challenger_id": matchup.challenger_id,
                "opponent_id": matchup.opponent_id,
            },
        }
        background_tasks.add_task(manager.broadcast_to_league, league_id, event2)

    return {"resolved": len(matchups)}


@router.get("/{league_id}/matchups", response_model=List[MatchupOut])
def get_matchups(
    league_id: str,
    vibe_id: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Matchup).filter(Matchup.league_id == league_id)
    if vibe_id:
        q = q.filter(Matchup.vibe_id == vibe_id)
    matchups = q.all()

    return [
        MatchupOut(
            id=m.id,
            league_id=m.league_id,
            vibe_id=m.vibe_id,
            challenger_id=m.challenger_id,
            challenger_username=db.query(User).get(m.challenger_id).username,
            opponent_id=m.opponent_id,
            opponent_username=db.query(User).get(m.opponent_id).username,
            winner_id=m.winner_id,
            created_at=m.created_at,
            resolved_at=m.resolved_at,
        )
        for m in matchups
    ]
