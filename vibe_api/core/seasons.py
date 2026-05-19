"""
Season management helpers:
  - create_rank_leagues: 6 auto-leagues per season (one per tier)
  - assign_users_to_rank_leagues: put users into their tier's league
  - distribute_season_rewards: top10/top25/participation XP + RP + rank promotion
"""
import uuid
from datetime import datetime, timezone
from sqlalchemy.orm import Session
from sqlalchemy import func

from vibe_api.models.league import League, LeagueMember, Season, LeagueType, SeasonStatus
from vibe_api.models.user import User, RankTier
from vibe_api.core.xp import award_xp, XP_GAINS
from vibe_api.core.rank import award_rank_points, promote_rank_tier, TIER_ORDER
from vibe_api.core.notifications import notify_season_reward, notify_rank_change

TIER_LEAGUE_NAMES = {
    "iron":     ("🔩 Iron League",     "Iron rank oyuncuların ligi"),
    "bronze":   ("🥉 Bronze League",   "Bronze rank oyuncuların ligi"),
    "silver":   ("🥈 Silver League",   "Silver rank oyuncuların ligi"),
    "gold":     ("🥇 Gold League",     "Gold rank oyuncuların ligi"),
    "platinum": ("💎 Platinum League", "Platinum rank oyuncuların ligi"),
    "diamond":  ("👑 Diamond League",  "Diamond rank oyuncuların ligi"),
}


def create_rank_leagues(db: Session, season_id: str) -> list:
    """Create 6 rank-tier leagues for the given season. Returns created leagues."""
    season = db.query(Season).filter(Season.id == season_id).first()
    if not season:
        raise ValueError("Season not found")

    # Find or create a system admin user as league creator
    system_user = db.query(User).filter(User.is_admin == True).first()
    if not system_user:
        raise ValueError("No admin user found to create rank leagues")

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
            creator_id=system_user.id,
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


def assign_users_to_rank_leagues(db: Session, season_id: str) -> int:
    """
    Assign all active users to the rank league matching their current rank_tier.
    Skips users already in that league.
    Returns count of newly added members.
    """
    # Build tier → league map
    rank_leagues = db.query(League).filter(
        League.season_id == season_id,
        League.is_rank_league == True,
    ).all()
    tier_to_league = {lg.rank_tier_requirement: lg for lg in rank_leagues}

    users = db.query(User).filter(User.is_active == True).all()
    added = 0

    for user in users:
        tier = user.rank_tier.value if hasattr(user.rank_tier, 'value') else user.rank_tier
        league = tier_to_league.get(tier)
        if not league:
            continue

        # Already a member?
        exists = db.query(LeagueMember).filter(
            LeagueMember.league_id == league.id,
            LeagueMember.user_id == user.id,
        ).first()
        if exists:
            continue

        member = LeagueMember(
            league_id=league.id,
            user_id=user.id,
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

    Returns summary dict.
    """
    rank_leagues = db.query(League).filter(
        League.season_id == season_id,
        League.is_rank_league == True,
    ).all()

    summary = {"leagues_processed": 0, "top10": 0, "top25": 0, "participation": 0}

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
                user_before = db.query(User).filter(User.id == user_id).first()
                old_tier = user_before.rank_tier.value if hasattr(user_before.rank_tier, 'value') else user_before.rank_tier

                award_xp(db, user_id, XP_GAINS["season_reward_top10"], "season_reward_top10")
                award_rank_points(db, user_id, 200)
                promote_rank_tier(db, user_id)

                user_after = db.query(User).filter(User.id == user_id).first()
                new_tier = user_after.rank_tier.value if hasattr(user_after.rank_tier, 'value') else user_after.rank_tier
                if old_tier != new_tier:
                    notify_rank_change(db, user_id, old_tier, new_tier)

                notify_season_reward(db, user_id, f"Top 10% bitirdin! +500 XP, +200 RP, Rank Promotion!")
                member.xp_earned += XP_GAINS["season_reward_top10"]
                member.reward_claimed = True
                summary["top10"] += 1

            elif idx <= top25_cutoff:
                # Top 25%
                award_xp(db, user_id, XP_GAINS["season_reward_top25"], "season_reward_top25")
                award_rank_points(db, user_id, 100)
                notify_season_reward(db, user_id, f"Top 25% bitirdin! +250 XP, +100 RP!")
                member.xp_earned += XP_GAINS["season_reward_top25"]
                member.reward_claimed = True
                summary["top25"] += 1

            else:
                # Participation
                award_xp(db, user_id, XP_GAINS["season_reward_participation"], "season_reward_participation")
                notify_season_reward(db, user_id, "Katılım için teşekkürler! +50 XP")
                member.xp_earned += XP_GAINS["season_reward_participation"]
                member.reward_claimed = True
                summary["participation"] += 1

        summary["leagues_processed"] += 1

    # Mark season completed
    season = db.query(Season).filter(Season.id == season_id).first()
    if season:
        season.status = SeasonStatus.completed

    db.flush()
    return summary
