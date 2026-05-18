"""
Season management helpers:
  - create_rank_leagues: 6 auto-leagues per season (one per tier)
  - assign_users_to_rank_leagues: put users into their tier's league
  - distribute_season_rewards: top10/top25/participation rewards
"""
import uuid
from datetime import datetime, timezone
from sqlalchemy.orm import Session

from league_svc.models.league import League, LeagueMember, Season, LeagueType, SeasonStatus
from league_svc.core.rank import TIER_ORDER

TIER_LEAGUE_NAMES = {
    "iron":     ("Iron League",     "Iron rank oyuncuların ligi"),
    "bronze":   ("Bronze League",   "Bronze rank oyuncuların ligi"),
    "silver":   ("Silver League",   "Silver rank oyuncuların ligi"),
    "gold":     ("Gold League",     "Gold rank oyuncuların ligi"),
    "platinum": ("Platinum League", "Platinum rank oyuncuların ligi"),
    "diamond":  ("Diamond League",  "Diamond rank oyuncuların ligi"),
}


def create_rank_leagues(db: Session, season_id: str, admin_user_id: str) -> list:
    """Create 6 rank-tier leagues for the given season. Returns created leagues.

    admin_user_id: caller must provide an admin/system user ID (fetched from user-service).
    """
    season = db.query(Season).filter(Season.id == season_id).first()
    if not season:
        raise ValueError("Season not found")

    created = []
    for tier in TIER_ORDER:
        name, desc = TIER_LEAGUE_NAMES[tier]
        # Check if already exists for this season
        existing = db.query(League).filter(
            League.season_id == season_id,
            League.is_rank_league == True,
            League.rank_tier_requirement == tier,
        ).first()
        if existing:
            created.append(existing)
            continue

        league = League(
            id=str(uuid.uuid4()),
            name=name,
            description=desc,
            creator_id=admin_user_id,
            season_id=season_id,
            league_type=LeagueType.public,
            join_code=None,
            max_members=100,
            is_active=True,
            is_rank_league=True,
            rank_tier_requirement=tier,
        )
        db.add(league)
        created.append(league)

    season.rank_leagues_created = True
    db.flush()
    return created


def assign_users_to_rank_leagues(db: Session, season_id: str, users: list[dict]) -> int:
    """
    Assign users to the rank league matching their current rank_tier.
    Skips users already in that league.

    users: list of {id, rank_tier} dicts (pre-fetched from user-service).
    Returns count of newly added members.
    """
    # Build tier -> league map
    rank_leagues = db.query(League).filter(
        League.season_id == season_id,
        League.is_rank_league == True,
    ).all()
    tier_to_league = {lg.rank_tier_requirement: lg for lg in rank_leagues}

    added = 0
    for user in users:
        tier = user.get("rank_tier", "iron")
        if hasattr(tier, "value"):
            tier = tier.value
        league = tier_to_league.get(tier)
        if not league:
            continue

        # Already a member?
        exists = db.query(LeagueMember).filter(
            LeagueMember.league_id == league.id,
            LeagueMember.user_id == user["id"],
        ).first()
        if exists:
            continue

        member = LeagueMember(
            league_id=league.id,
            user_id=user["id"],
        )
        db.add(member)
        added += 1

    db.flush()
    return added


def distribute_season_rewards(db: Session, season_id: str) -> dict:
    """
    Distribute season-end rewards for all rank leagues in this season.
    Top 10%:  +500 XP, +200 RP, rank promotion, reward_claimed=True
    Top 25%:  +250 XP, +100 RP, reward_claimed=True
    Others:   +50 XP,  reward_claimed=True

    Returns a summary dict and a list of reward deltas for caller to POST to user-service.

    NOTE: XP and RP changes must be applied by the caller via user-service HTTP:
    POST {USER_SERVICE_URL}/internal/users/{user_id}/xp {"delta": xp, "reason": "..."}
    POST {USER_SERVICE_URL}/internal/users/{user_id}/rank-points {"delta": rp}
    POST {USER_SERVICE_URL}/internal/users/{user_id}/promote-rank (for top10)
    """
    rank_leagues = db.query(League).filter(
        League.season_id == season_id,
        League.is_rank_league == True,
    ).all()

    summary = {"leagues_processed": 0, "top10": 0, "top25": 0, "participation": 0}
    # Collect reward deltas for caller to apply via user-service
    reward_actions = []

    XP_TOP10 = 500
    XP_TOP25 = 250
    XP_PARTICIPATION = 50

    for league in rank_leagues:
        members = (
            db.query(LeagueMember)
            .filter(LeagueMember.league_id == league.id)
            .order_by(LeagueMember.points.desc())
            .all()
        )
        total = len(members)
        if total == 0:
            continue

        # Assign final ranks
        for idx, m in enumerate(members, start=1):
            m.season_final_rank = idx

        top10_cutoff = max(1, int(total * 0.10))
        top25_cutoff = max(1, int(total * 0.25))

        for idx, member in enumerate(members, start=1):
            user_id = member.user_id
            if member.reward_claimed:
                continue

            if idx <= top10_cutoff:
                # Top 10%
                member.xp_earned += XP_TOP10
                member.reward_claimed = True
                summary["top10"] += 1
                reward_actions.append({
                    "user_id": user_id,
                    "xp_delta": XP_TOP10,
                    "rp_delta": 200,
                    "promote": True,
                    "reason": "season_reward_top10",
                })

            elif idx <= top25_cutoff:
                # Top 25%
                member.xp_earned += XP_TOP25
                member.reward_claimed = True
                summary["top25"] += 1
                reward_actions.append({
                    "user_id": user_id,
                    "xp_delta": XP_TOP25,
                    "rp_delta": 100,
                    "promote": False,
                    "reason": "season_reward_top25",
                })

            else:
                # Participation
                member.xp_earned += XP_PARTICIPATION
                member.reward_claimed = True
                summary["participation"] += 1
                reward_actions.append({
                    "user_id": user_id,
                    "xp_delta": XP_PARTICIPATION,
                    "rp_delta": 0,
                    "promote": False,
                    "reason": "season_reward_participation",
                })

        summary["leagues_processed"] += 1

    # Mark season completed
    season = db.query(Season).filter(Season.id == season_id).first()
    if season:
        season.status = SeasonStatus.completed

    db.flush()
    summary["reward_actions"] = reward_actions
    return summary
