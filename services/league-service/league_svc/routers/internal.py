from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from league_svc.database import get_db
from league_svc.models.league import Matchup, MatchupStatus
from league_svc.schemas.league import AttachPostRequest, AttachPostOut

router = APIRouter(prefix="/internal", tags=["internal"])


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
