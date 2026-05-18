from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from datetime import datetime, timezone

from league_svc.database import get_db
from league_svc.core.auth import get_current_user_id, get_admin_user_id
from league_svc.core.seasons import create_rank_leagues, assign_users_to_rank_leagues, distribute_season_rewards
from league_svc.models.league import Season, SeasonStatus
from league_svc.schemas.league import SeasonCreate, SeasonOut

router = APIRouter(prefix="/seasons", tags=["seasons"])


@router.post("", response_model=SeasonOut, status_code=201)
def create_season(
    body: SeasonCreate,
    admin_id: str = Depends(get_admin_user_id),
    db: Session = Depends(get_db),
):
    if body.end_date <= body.start_date:
        raise HTTPException(400, "end_date must be after start_date")
    season = Season(
        name=body.name,
        start_date=body.start_date,
        end_date=body.end_date,
        status=SeasonStatus.upcoming,
    )
    db.add(season)
    db.commit()
    db.refresh(season)
    return season


@router.get("/active")
def get_active_season(
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    season = db.query(Season).filter(Season.status == SeasonStatus.active).first()
    if not season:
        season = db.query(Season).filter(Season.status == SeasonStatus.upcoming).order_by(Season.start_date.asc()).first()
    if not season:
        return None
    return {
        "id": season.id,
        "name": season.name,
        "start_date": season.start_date,
        "end_date": season.end_date,
        "status": season.status.value if hasattr(season.status, 'value') else season.status,
        "rank_leagues_created": season.rank_leagues_created,
    }


@router.post("/{season_id}/launch")
def launch_season(
    season_id: str,
    admin_id: str = Depends(get_admin_user_id),
    db: Session = Depends(get_db),
):
    season = db.query(Season).filter(Season.id == season_id).first()
    if not season:
        raise HTTPException(404, "Season not found")
    season.status = SeasonStatus.active
    leagues = create_rank_leagues(db, season_id, admin_user_id=admin_id)
    # NOTE: assign_users_to_rank_leagues needs user list from user-service in production.
    # For now, pass empty list (users will be assigned when they join via rank league banner).
    members_added = assign_users_to_rank_leagues(db, season_id, users=[])
    db.commit()
    return {
        "season_id": season_id,
        "status": "active",
        "rank_leagues_created": len(leagues),
        "members_assigned": members_added,
    }


@router.post("/{season_id}/close")
def close_season(
    season_id: str,
    admin_id: str = Depends(get_admin_user_id),
    db: Session = Depends(get_db),
):
    season = db.query(Season).filter(Season.id == season_id).first()
    if not season:
        raise HTTPException(404, "Season not found")
    if season.status == SeasonStatus.completed:
        raise HTTPException(400, "Season already completed")
    summary = distribute_season_rewards(db, season_id)
    db.commit()
    return {"season_id": season_id, "status": "completed", "rewards": summary}


@router.get("")
def list_seasons(
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    seasons = db.query(Season).order_by(Season.start_date.desc()).all()
    return [
        {
            "id": s.id,
            "name": s.name,
            "start_date": s.start_date,
            "end_date": s.end_date,
            "status": s.status.value if hasattr(s.status, 'value') else s.status,
            "rank_leagues_created": s.rank_leagues_created,
        }
        for s in seasons
    ]
