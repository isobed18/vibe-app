"""
Achievements / badges — concrete goals that reward the behaviours that make the
app addictive: sharing outfits, winning battles, building a following, and
showing up every day.

The catalog is defined in code (no seed table needed). Each achievement has a
`metric` (a counter we can read off the User row) and a `threshold`. When a
user's metric reaches the threshold the badge unlocks: a UserAchievement row is
written, a notification is created, and a one-off XP bonus is granted.

`evaluate_achievements()` is idempotent and self-contained — call it after any
event that could move a metric (post created, battle won, new follower, streak
advanced, level up). It runs to a fixed point so a bonus that triggers a level
achievement unlocks that too, in the same pass.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List

from sqlalchemy.orm import Session

from user_svc.models.user import User
from user_svc.models.achievement import UserAchievement


@dataclass(frozen=True)
class Achievement:
    code: str
    title: str
    description: str
    emoji: str
    category: str        # "creator" | "competitor" | "social" | "dedication" | "progression"
    metric: str          # attribute on User to compare
    threshold: int
    xp_reward: int


# Ordered by category then difficulty. `metric` must be a User attribute.
ACHIEVEMENTS: List[Achievement] = [
    # ── Creator (sharing outfits) ─────────────────────────────────────────
    Achievement("first_post", "İlk Kombin", "İlk kombinini paylaş", "👕", "creator", "posts_count", 1, 25),
    Achievement("posts_10", "Stil Üreticisi", "10 kombin paylaş", "🧥", "creator", "posts_count", 10, 75),
    Achievement("posts_50", "Stil İkonu", "50 kombin paylaş", "✨", "creator", "posts_count", 50, 250),
    # ── Competitor (battles) ──────────────────────────────────────────────
    Achievement("first_win", "İlk Zafer", "İlk battle'ını kazan", "🥇", "competitor", "battle_wins", 1, 50),
    Achievement("wins_10", "Yarışçı", "10 battle kazan", "⚔️", "competitor", "battle_wins", 10, 150),
    Achievement("wins_50", "Şampiyon", "50 battle kazan", "🏆", "competitor", "battle_wins", 50, 500),
    # ── Competitor (weekly-vibe battles — the headline ladder) ────────────
    Achievement("weekly_win_1", "Haftanın Savaşçısı", "İlk Haftalık Vibe battle'ını kazan", "⭐", "competitor", "weekly_battle_wins", 1, 75),
    Achievement("weekly_win_10", "Vibe Ustası", "10 Haftalık Vibe battle kazan", "🌟", "competitor", "weekly_battle_wins", 10, 250),
    # ── Social (followers) ────────────────────────────────────────────────
    Achievement("first_follower", "Tanınıyorsun", "İlk takipçini kazan", "👋", "social", "followers_count", 1, 25),
    Achievement("followers_10", "Popüler", "10 takipçiye ulaş", "🌟", "social", "followers_count", 10, 100),
    Achievement("followers_100", "Fenomen", "100 takipçiye ulaş", "💫", "social", "followers_count", 100, 500),
    # ── Dedication (login streak) ─────────────────────────────────────────
    Achievement("streak_3", "Isınıyor", "3 günlük seri yakala", "🔥", "dedication", "longest_streak", 3, 30),
    Achievement("streak_7", "Alev Alev", "7 günlük seri yakala", "🔥", "dedication", "longest_streak", 7, 75),
    Achievement("streak_30", "Sarsılmaz", "30 günlük seri yakala", "💥", "dedication", "longest_streak", 30, 300),
    # ── Dedication (daily outfit-post streak) ─────────────────────────────
    Achievement("post_streak_3", "Günlük Stil", "3 gün üst üste kombin paylaş", "🔥", "dedication", "longest_post_streak", 3, 40),
    Achievement("post_streak_7", "Haftalık Seri", "7 gün üst üste kombin paylaş", "🔥", "dedication", "longest_post_streak", 7, 100),
    Achievement("post_streak_30", "Vazgeçmeyen", "30 gün üst üste kombin paylaş", "🌋", "dedication", "longest_post_streak", 30, 400),
    # ── Progression (level) ───────────────────────────────────────────────
    Achievement("level_5", "Yükseliyor", "5. seviyeye ulaş", "📈", "progression", "level", 5, 0),
    Achievement("level_10", "Efsane", "10. seviyeye ulaş", "👑", "progression", "level", 10, 0),
]

ACHIEVEMENTS_BY_CODE = {a.code: a for a in ACHIEVEMENTS}


def _grant_xp(user: User, amount: int) -> None:
    """Apply a one-off XP bonus directly (no recursion through award_xp)."""
    if amount <= 0:
        return
    from user_svc.core.xp import calculate_level
    user.xp = (user.xp or 0) + amount
    user.level = calculate_level(user.xp)


def evaluate_achievements(db: Session, user: User) -> List[dict]:
    """
    Unlock any achievements the user newly qualifies for. Idempotent: badges
    already unlocked are skipped. Does NOT commit — the caller owns the txn.

    Returns a list of newly-unlocked achievement dicts (possibly empty).
    """
    unlocked_codes = {
        code for (code,) in db.query(UserAchievement.code)
        .filter(UserAchievement.user_id == user.id)
        .all()
    }

    newly: List[dict] = []
    # Fixed-point loop: an XP bonus may push the user over a level threshold,
    # which can unlock a progression badge in the same pass. Bounded for safety.
    for _ in range(len(ACHIEVEMENTS) + 1):
        progressed = False
        for ach in ACHIEVEMENTS:
            if ach.code in unlocked_codes:
                continue
            current = getattr(user, ach.metric, 0) or 0
            if current >= ach.threshold:
                db.add(UserAchievement(user_id=user.id, code=ach.code))
                unlocked_codes.add(ach.code)
                _grant_xp(user, ach.xp_reward)
                _notify_unlock(db, user, ach)
                newly.append({
                    "code": ach.code,
                    "title": ach.title,
                    "emoji": ach.emoji,
                    "xp_reward": ach.xp_reward,
                })
                progressed = True
        if not progressed:
            break

    return newly


def _notify_unlock(db: Session, user: User, ach: Achievement) -> None:
    from user_svc.core.notifications import create_notification
    bonus = f" (+{ach.xp_reward} XP)" if ach.xp_reward else ""
    create_notification(
        db=db,
        user_id=user.id,
        type="achievement_unlocked",
        title=f"Rozet kazandın: {ach.emoji} {ach.title}{bonus}",
        body=ach.description,
        related_id=ach.code,
    )
