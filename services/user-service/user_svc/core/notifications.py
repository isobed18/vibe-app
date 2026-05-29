"""
Notification creation helpers.
"""
import logging

from sqlalchemy.orm import Session
from user_svc.models.notification import Notification

logger = logging.getLogger("vibe.user")


def create_notification(
    db: Session,
    user_id: str,
    type: str,
    title: str,
    body: str = None,
    related_id: str = None,
) -> Notification:
    notif = Notification(
        user_id=user_id,
        type=type,
        title=title,
        body=body,
        related_id=related_id,
    )
    db.add(notif)
    db.flush()

    # Best-effort real-time push to a connected WebSocket client. Imported lazily
    # to avoid a circular import (websocket router ← core.auth ← ...).
    try:
        from user_svc.routers.websocket import push_notification_threadsafe
        push_notification_threadsafe(user_id, {
            "id": notif.id,
            "type": type,
            "title": title,
            "body": body,
            "related_id": related_id,
            "created_at": notif.created_at.isoformat() if notif.created_at else None,
        })
    except Exception as exc:  # pragma: no cover - never break notification creation
        logger.debug("ws push skipped: %s", exc)

    return notif


def notify_new_follower(db: Session, follower, following) -> Notification:
    return create_notification(
        db=db,
        user_id=following.id,
        type="new_follower",
        title=f"@{follower.username} seni takip etmeye başladı!",
        body=None,
        related_id=follower.id,
    )


def notify_matchup_resolved(db: Session, matchup, winner_id: str) -> None:
    """Notify both battle participants of the result."""
    challenger_id = matchup.challenger_id
    opponent_id = matchup.opponent_id

    for user_id in [challenger_id, opponent_id]:
        is_winner = user_id == winner_id
        if winner_id is None:
            title = "Battle berabere bitti! Her iki oyuncu da XP kazandı."
        elif is_winner:
            title = "Battle'ı kazandın! 🏆 XP ve RP kazandın."
        else:
            title = "Battle'ı kaybettin. Ama katılım XP'si kazandın, bir dahaki sefere!"
        create_notification(
            db=db,
            user_id=user_id,
            type="matchup_resolved",
            title=title,
            related_id=matchup.id,
        )


def notify_season_reward(db: Session, user_id: str, reward_desc: str) -> Notification:
    return create_notification(
        db=db,
        user_id=user_id,
        type="season_reward",
        title=f"Sezon ödülün hazır! {reward_desc}",
        related_id=None,
    )


def notify_rank_change(db: Session, user_id: str, old_tier: str, new_tier: str) -> Notification:
    tier_emoji = {
        "iron": "🔩", "bronze": "🥉", "silver": "🥈",
        "gold": "🥇", "platinum": "💎", "diamond": "👑"
    }
    emoji = tier_emoji.get(new_tier, "⭐")
    return create_notification(
        db=db,
        user_id=user_id,
        type="rank_change",
        title=f"Rank atladın! {old_tier.capitalize()} → {new_tier.capitalize()} {emoji}",
        related_id=None,
    )
