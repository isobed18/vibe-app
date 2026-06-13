"""
Internal service-to-service endpoints.
These are NOT exposed through the nginx gateway — only reachable within the
Docker network (league-service → user-service:8001/internal/...).

Endpoints:
  GET  /internal/users?ids=id1,id2,...        — batch username/profile lookup (includes rank_points)
  GET  /internal/users/{user_id}/following-ids — list user IDs followed by a user
  GET  /internal/users/{user_id}/follow-status?ids=id1,id2 — batch follow status lookup
  POST /internal/users/{user_id}/award        — award XP + RP after matchup resolve
  POST /internal/users/{user_id}/notify       — create in-app notification + optional push
  POST /internal/users/{user_id}/push-token   — store Expo push token for user
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session
from typing import Optional
import uuid

from user_svc.database import get_db
from user_svc.core.xp import award_xp
from user_svc.core.rank import SHIELD_GAMES, award_rank_points
from user_svc.core.push import send_push_to_user
from user_svc.core.achievements import evaluate_achievements
from user_svc.core.post_streak import register_post
from user_svc.core.notifications import create_notification
from user_svc.models.user import User
from user_svc.models.notification import Notification
from user_svc.models.follow import UserFollow

router = APIRouter(prefix="/internal", tags=["internal"])


class AwardRequest(BaseModel):
    xp: int = 0
    rp: int = 0
    reason: str = "internal"


class NotifyRequest(BaseModel):
    type: str
    title: str
    body: Optional[str] = None
    related_id: Optional[str] = None
    send_push: bool = True


class PushTokenRequest(BaseModel):
    push_token: str


@router.get("/users")
def internal_batch_users(
    ids: str = Query(..., description="Comma-separated user IDs"),
    db: Session = Depends(get_db),
):
    """
    Batch username lookup for cross-service use.
    GET /internal/users?ids=id1,id2,id3
    Returns: {user_id: {id, username, avatar_url, rank_tier, rank_points}}
    """
    user_ids = [uid.strip() for uid in ids.split(",") if uid.strip()]
    if not user_ids:
        return {}
    users = db.query(User).filter(User.id.in_(user_ids)).all()
    return {
        u.id: {
            "id": u.id,
            "username": u.username,
            "avatar_url": u.avatar_url,
            "rank_tier": u.rank_tier.value if hasattr(u.rank_tier, "value") else u.rank_tier,
            "rank_points": u.rank_points,
            "level": u.level,
            "gender": u.gender,
            "is_admin": bool(u.is_admin),
            "promo_active": bool(getattr(u, "promo_active", False)),
        }
        for u in users
    }


@router.get("/users/{user_id}/following-ids")
def internal_following_ids(
    user_id: str,
    db: Session = Depends(get_db),
):
    """
    Return IDs followed by a user for service-to-service feed filtering.
    """
    exists = db.query(User.id).filter(User.id == user_id, User.is_active.is_(True)).first()
    if not exists:
        return {"user_ids": []}

    rows = (
        db.query(UserFollow.following_id)
        .filter(UserFollow.follower_id == user_id)
        .all()
    )
    return {"user_ids": [row[0] for row in rows]}


@router.get("/users/{user_id}/follow-status")
def internal_follow_status(
    user_id: str,
    ids: str = Query(..., description="Comma-separated target user IDs"),
    db: Session = Depends(get_db),
):
    """
    Batch-check whether user_id follows each target ID.
    Returns: {target_user_id: true|false}
    """
    target_ids = [uid.strip() for uid in ids.split(",") if uid.strip()]
    if not target_ids:
        return {}

    followed = {
        row[0] for row in (
            db.query(UserFollow.following_id)
            .filter(
                UserFollow.follower_id == user_id,
                UserFollow.following_id.in_(target_ids),
            )
            .all()
        )
    }
    return {target_id: target_id in followed for target_id in target_ids}


@router.post("/users/{user_id}/award")
def internal_award(
    user_id: str,
    body: AwardRequest,
    db: Session = Depends(get_db),
):
    """
    Award XP and/or RP to a user (called by league-service after matchup resolve).
    POST /internal/users/{user_id}/award
    Body: {xp: int, rp: int, reason: str}
    """
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    leveled_up = False
    if body.xp != 0:
        result = award_xp(db, user_id, body.xp, body.reason)
        if result:
            user, leveled_up = result

    # Maintain lifetime counters that back achievements. Both content-service
    # (post create) and league-service (matchup resolve) funnel through here.
    reason = (body.reason or "").lower()
    if "post_created" in reason or "post_create" in reason:
        user.posts_count = (user.posts_count or 0) + 1
    if "matchup_win" in reason or "battle_win" in reason:
        user.battle_wins = (user.battle_wins or 0) + 1
        # Weekly-vibe wins also feed a dedicated counter for special badges.
        if "weekly" in reason:
            user.weekly_battle_wins = (user.weekly_battle_wins or 0) + 1
    # Any ranked battle outcome counts as ranked activity (resets decay clock).
    if "matchup" in reason or "battle" in reason:
        from datetime import datetime, timezone
        user.last_ranked_at = datetime.now(timezone.utc)

    old_tier = user.rank_tier.value if hasattr(user.rank_tier, "value") else user.rank_tier
    rank_events: dict = {}
    if body.rp != 0:
        _, rank_events = award_rank_points(db, user_id, body.rp)

    # MMR moment notifications (promo armed / promoted / failed / demoted).
    _TIER_TR = {"iron": "Demir", "bronze": "Bronz", "silver": "Gümüş", "gold": "Altın",
                "platinum": "Platin", "diamond": "Elmas", "master": "Usta", "grandmaster": "Büyükusta"}
    if "promo_started" in rank_events:
        t = _TIER_TR.get(rank_events["promo_started"], rank_events["promo_started"])
        create_notification(
            db, user_id, type="rank_promo",
            title=f"Rank atlama maçı! ⚔️ {t}",
            body=f"Bir sonraki düelloyu kazan, {t} ligine yüksel. Rakibin üst ligden gelecek!",
        )
    if "promoted" in rank_events:
        t = _TIER_TR.get(rank_events["promoted"], rank_events["promoted"])
        create_notification(
            db, user_id, type="rank_up",
            title=f"{t} ligine yükseldin! 🛡️",
            body=f"Tebrikler! {SHIELD_GAMES} maç boyunca düşme koruması aktif.",
        )
    if "promo_failed" in rank_events:
        create_notification(
            db, user_id, type="rank_promo_failed",
            title="Rank atlama maçı kaybedildi 😤",
            body="Puan topla, tekrar dene — bir dahaki sefere!",
        )
    if "demoted" in rank_events:
        t = _TIER_TR.get(rank_events["demoted"], rank_events["demoted"])
        create_notification(
            db, user_id, type="rank_down",
            title=f"{t} ligine düştün 📉",
            body="Geri dönüş zamanı — birkaç galibiyetle toparlarsın.",
        )

    # Unlock any achievements newly satisfied by the updated counters/level.
    newly_unlocked = evaluate_achievements(db, user)

    db.commit()
    db.refresh(user)
    tier = user.rank_tier.value if hasattr(user.rank_tier, "value") else user.rank_tier
    tier_changed = tier != old_tier

    return {
        "user_id": user_id,
        "new_xp": user.xp,
        "new_level": user.level,
        "leveled_up": leveled_up,
        "new_rank_points": user.rank_points,
        "new_rank_tier": tier,
        "tier_changed": tier_changed,
        "promo_active": bool(user.promo_active),
        "rank_shield": user.rank_shield or 0,
        "rank_events": rank_events,
        "reason": body.reason,
        "achievements_unlocked": newly_unlocked,
    }


# Inactivity rank-decay tuning (kept in sync with league-service intent).
_DECAY_GRACE_DAYS = 10
_DECAY_PER_DAY = 3
_DECAY_CAP = 150
_DECAY_FLOOR = 400


@router.post("/streak/send-reminders")
def internal_send_streak_reminders(db: Session = Depends(get_db)):
    """
    Notify users whose outfit-post streak is at risk: they have an active streak
    but haven't posted yet today. Meant to be called once daily (e.g. by a cron
    at ~20:00) before the streak would break at midnight UTC. Idempotent per day
    via a one-reminder-per-user-per-day guard on the notification.
    """
    from datetime import date, datetime, time, timezone
    today = date.today()
    today_start = datetime.combine(today, time.min, tzinfo=timezone.utc)
    at_risk = (
        db.query(User)
        .filter(User.post_streak > 0)
        .filter((User.last_post_date.is_(None)) | (User.last_post_date < today))
        .all()
    )
    sent = 0
    for user in at_risk:
        # Skip if we already reminded them today.
        already = (
            db.query(Notification)
            .filter(
                Notification.user_id == user.id,
                Notification.type == "streak_at_risk",
                Notification.created_at >= today_start,
            )
            .first()
        )
        if already:
            continue
        saves_left = max(0, 2 - (user.streak_saves_used or 0))
        body = (
            f"{user.post_streak} günlük serini korumak için bugün bir kombin paylaş! "
            + (f"({saves_left} jokerin var)" if saves_left else "Joker hakkın kalmadı!")
        )
        create_notification(
            db, user.id, type="streak_at_risk",
            title="🔥 Serin tehlikede!", body=body,
        )
        sent += 1
    db.commit()
    return {"reminded": sent, "candidates": len(at_risk)}


@router.post("/users/{user_id}/apply-rank-decay")
def internal_apply_rank_decay(
    user_id: str,
    db: Session = Depends(get_db),
):
    """
    Apply inactivity rank decay and stamp ranked activity. Called by
    league-service when a user re-enters the ranked queue. Decay is small,
    capped, and never pushes a user below a protective RP floor. Returns the
    (possibly reduced) rank_points for matchmaking.
    """
    from datetime import datetime, timezone
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    now = datetime.now(timezone.utc)
    decayed = 0
    last = user.last_ranked_at
    if last is not None and (user.rank_points or 0) > _DECAY_FLOOR:
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        idle_days = (now - last).days
        if idle_days > _DECAY_GRACE_DAYS:
            raw = (idle_days - _DECAY_GRACE_DAYS) * _DECAY_PER_DAY
            decayed = min(_DECAY_CAP, raw)
            new_rp = max(_DECAY_FLOOR, (user.rank_points or 0) - decayed)
            decayed = (user.rank_points or 0) - new_rp
            if decayed > 0:
                from user_svc.core.rank import award_rank_points
                award_rank_points(db, user_id, -decayed)

    user.last_ranked_at = now
    db.commit()
    db.refresh(user)
    return {
        "user_id": user_id,
        "rank_points": user.rank_points,
        "rank_tier": user.rank_tier.value if hasattr(user.rank_tier, "value") else user.rank_tier,
        "decayed": decayed,
    }


@router.post("/users/{user_id}/register-decline")
def internal_register_decline(
    user_id: str,
    db: Session = Depends(get_db),
):
    """Register a ranked-duel decline and apply escalating dodge penalties.

    First three declines are a warning buffer. After that, RP penalties grow
    exponentially. The counter decays only after a clean period whose length
    increases with the user's current decline streak.
    """
    from datetime import datetime, timedelta, timezone

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    now = datetime.now(timezone.utc)
    last = user.last_decline_at
    streak = user.ranked_declines or 0
    if last is not None:
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        clean_days_needed = min(30, 3 + max(0, streak - 3) * 2)
        if now - last >= timedelta(days=clean_days_needed):
            streak = 0

    streak += 1
    user.ranked_declines = streak
    user.last_decline_at = now

    penalty = 0
    if streak > 3:
        penalty = min(80, 5 * (2 ** (streak - 4)))
        award_rank_points(db, user_id, -penalty)

    if penalty > 0:
        create_notification(
            db,
            user_id,
            type="ranked_decline_penalty",
            title=f"Ranked iptal cezası: -{penalty} RP",
            body="İlk üç red ücretsizdir; sık reddetmek ceza süresini ve RP kaybını artırır.",
        )

    db.commit()
    db.refresh(user)
    return {
        "user_id": user_id,
        "decline_streak": user.ranked_declines or 0,
        "penalty_rp": penalty,
        "rank_points": user.rank_points,
        "next_free_after_days": min(30, 3 + max(0, (user.ranked_declines or 0) - 3) * 2),
    }


@router.post("/users/{user_id}/register-post")
def internal_register_post(
    user_id: str,
    db: Session = Depends(get_db),
):
    """
    Register a daily outfit post for the streak system. Called by
    content-service when a user creates a post. Advances the post streak
    (spending weekly saves to cover missed days), awards streak XP, evaluates
    streak badges, and emits a "streak saved" / milestone notification.
    """
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    # Lifetime post counter (backs the creator badges) — every post counts.
    user.posts_count = (user.posts_count or 0) + 1

    result = register_post(db, user)

    # Streak notifications only on the first qualifying post of the day.
    if result["counted_today"]:
        if result["saves_used_now"] > 0:
            # A save was auto-spent to keep the chain alive → let them know.
            create_notification(
                db, user_id, type="streak_saved",
                title=f"Serin kurtarıldı! 🧊🔥 {result['post_streak']} gün",
                body=f"Bu hafta {result['saves_remaining']} jokerin kaldı.",
            )
        elif result["post_streak"] > 1 and result["post_streak"] % 7 == 0:
            create_notification(
                db, user_id, type="streak_milestone",
                title=f"{result['post_streak']} günlük kombin serisi! 🔥",
                body="Zinciri kırma, böyle devam!",
            )

    # Counters changed every post → re-evaluate badges (idempotent unlocks).
    newly_unlocked = evaluate_achievements(db, user)

    db.commit()
    return {"user_id": user_id, **result, "achievements_unlocked": newly_unlocked}


@router.post("/users/{user_id}/register-battle")
def internal_register_battle(
    user_id: str,
    db: Session = Depends(get_db),
):
    """
    Register a daily battle participation for the battle streak system.
    """
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    from user_svc.core.battle_streak import register_battle_participation
    result = register_battle_participation(db, user)
    db.commit()
    return {"user_id": user_id, **result}


@router.post("/users/{user_id}/notify")
def internal_notify(
    user_id: str,
    body: NotifyRequest,
    db: Session = Depends(get_db),
):
    """
    Create an in-app notification for a user, and optionally send an Expo push.
    POST /internal/users/{user_id}/notify
    Body: {type, title, body, related_id?, send_push?}
    """
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    notif = Notification(
        id=str(uuid.uuid4()),
        user_id=user_id,
        type=body.type,
        title=body.title,
        body=body.body,
        related_id=body.related_id,
        is_read=False,
    )
    db.add(notif)
    db.commit()
    db.refresh(notif)

    # Real-time WebSocket push (best-effort; no-op if user isn't connected).
    try:
        from user_svc.routers.websocket import push_notification_threadsafe
        push_notification_threadsafe(user_id, {
            "id": notif.id,
            "type": notif.type,
            "title": notif.title,
            "body": notif.body,
            "related_id": notif.related_id,
            "created_at": notif.created_at.isoformat() if notif.created_at else None,
        })
    except Exception:
        pass

    pushed = False
    if body.send_push and user.push_token:
        pushed = send_push_to_user(
            db,
            user_id,
            title=body.title,
            body=body.body,
            data={"type": body.type, "related_id": body.related_id},
        )

    return {"notification_id": notif.id, "pushed": pushed}


@router.post("/users/{user_id}/push-token")
def internal_store_push_token(
    user_id: str,
    body: PushTokenRequest,
    db: Session = Depends(get_db),
):
    """
    Store or update the Expo push token for a user.
    Called by user-service auth endpoint.
    """
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.push_token = body.push_token
    db.commit()
    return {"ok": True}
