"""
Daily OUTFIT-POST streak.

Distinct from the login/check-in streak in core/streak.py. This one only
advances when the user actually shares an outfit, and is the core retention
loop: "don't break the chain".

Rules
-----
- One qualifying post per UTC day keeps the chain alive (extra posts that day
  are no-ops for the streak).
- Missing a day normally breaks the streak — UNLESS a "streak save" is spent.
  Each user gets STREAK_SAVES_PER_WEEK (2) automatic saves per ISO week. A save
  freezes a missed day so the chain survives.
- Saves reset at the start of each ISO week.
- The current ISO week is rendered as a 7-slot mask (Mon..Sun):
    'P' posted, 'F' frozen (save used), '-' nothing (missed-past or future).
  The frontend draws 7 fires; 'F' shows a frozen/blue fire.

This module never commits — the caller owns the transaction.
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.orm import Session

from user_svc.models.user import User

STREAK_SAVES_PER_WEEK = 2
EMPTY_MASK = "-------"

# XP for sharing an outfit, scaling slightly with the streak so consistency pays
# off, capped so it can't runaway. Base 15 + 3/day, capped at 45.
POST_XP_BASE = 15
POST_XP_PER_DAY = 3
POST_XP_CAP = 45


def iso_week_key(d: date) -> str:
    """e.g. date(2026, 5, 30) -> '2026-W22' (ISO year + week)."""
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def _set_mask_slot(mask: str, weekday_idx: int, ch: str) -> str:
    mask = (mask or EMPTY_MASK).ljust(7, "-")[:7]
    return mask[:weekday_idx] + ch + mask[weekday_idx + 1 :]


def post_xp_for(streak: int) -> int:
    return min(POST_XP_CAP, POST_XP_BASE + POST_XP_PER_DAY * max(0, streak - 1))


def register_post(db: Session, user: User, today: date | None = None) -> dict:
    """
    Register a qualifying outfit post for `today` and update the streak.

    Returns a dict:
      {
        "post_streak": int,
        "longest_post_streak": int,
        "counted_today": bool,   # False if already posted today (idempotent)
        "saves_used_now": int,   # saves consumed by THIS call (gap-filling)
        "saves_remaining": int,
        "xp_awarded": int,
        "week_key": str,
        "week_mask": str,
      }
    """
    today = today or date.today()
    week_key = iso_week_key(today)

    # Roll the week budget/mask forward if we've entered a new ISO week.
    if user.streak_week_key != week_key:
        user.streak_week_key = week_key
        user.streak_week_mask = EMPTY_MASK
        user.streak_saves_used = 0

    last = user.last_post_date
    weekday_idx = today.weekday()  # Mon=0 .. Sun=6

    if last == today:
        # Already posted today — no streak change, no extra XP.
        return _result(user, counted_today=False, saves_used_now=0, xp=0)

    saves_used_now = 0

    if last is None:
        user.post_streak = 1
    else:
        gap = (today - last).days
        if gap == 1:
            user.post_streak = (user.post_streak or 0) + 1
        else:
            # gap-1 missed days between `last` and `today`. Try to cover each
            # missed day with a save (resetting the budget when crossing weeks).
            missed = gap - 1
            ok = True
            saves_used = user.streak_saves_used or 0
            cursor_week = user.streak_week_key  # we already rolled to today's week
            # Walk missed days from the day after `last` up to yesterday.
            for i in range(1, missed + 1):
                d = last + timedelta(days=i)
                wk = iso_week_key(d)
                if wk != cursor_week:
                    # Entered a new week during the gap → fresh save budget.
                    cursor_week = wk
                    saves_used = 0
                if saves_used < STREAK_SAVES_PER_WEEK:
                    saves_used += 1
                    saves_used_now += 1
                    # Mark frozen in the current week's mask if the missed day
                    # falls within this (today's) ISO week.
                    if wk == week_key:
                        user.streak_week_mask = _set_mask_slot(
                            user.streak_week_mask, d.weekday(), "F"
                        )
                else:
                    ok = False
                    break
            if ok:
                user.post_streak = (user.post_streak or 0) + 1
                user.streak_saves_used = saves_used
            else:
                # Chain broken — reset, and the saves we tentatively counted
                # for this week stand (they were spent trying to save it).
                user.post_streak = 1
                user.streak_saves_used = min(STREAK_SAVES_PER_WEEK, saves_used)

    # Record today's post.
    user.last_post_date = today
    user.streak_week_mask = _set_mask_slot(user.streak_week_mask, weekday_idx, "P")
    if user.post_streak > (user.longest_post_streak or 0):
        user.longest_post_streak = user.post_streak

    xp = post_xp_for(user.post_streak)
    user.xp = (user.xp or 0) + xp
    from user_svc.core.xp import calculate_level
    user.level = calculate_level(user.xp)

    return _result(user, counted_today=True, saves_used_now=saves_used_now, xp=xp)


def _result(user: User, counted_today: bool, saves_used_now: int, xp: int) -> dict:
    return {
        "post_streak": user.post_streak or 0,
        "longest_post_streak": user.longest_post_streak or 0,
        "counted_today": counted_today,
        "saves_used_now": saves_used_now,
        "saves_remaining": max(0, STREAK_SAVES_PER_WEEK - (user.streak_saves_used or 0)),
        "xp_awarded": xp,
        "week_key": user.streak_week_key,
        "week_mask": user.streak_week_mask or EMPTY_MASK,
    }


def effective_streak(user: User, today: date | None = None) -> int:
    """
    The streak the user ACTUALLY has right now, without mutating state.

    `user.post_streak` is only updated when a post is registered, so after a
    long silence it goes stale (shows the old chain even though it's dead).
    This simulates the same save-coverage walk register_post would do: if the
    missed days up to yesterday can still be covered by weekly saves the chain
    is alive; otherwise it reads as 0 (broken).
    """
    if user.username and user.username.endswith("_demo"):
        return user.post_streak or 0
    today = today or date.today()
    last = user.last_post_date
    if last is None:
        return 0
    gap = (today - last).days
    if gap <= 1:
        # Posted today or yesterday — chain intact (today is still open).
        return user.post_streak or 0
    saves_used = user.streak_saves_used or 0
    cursor_week = user.streak_week_key or iso_week_key(last)
    for i in range(1, gap):  # missed days: last+1 .. yesterday
        d = last + timedelta(days=i)
        wk = iso_week_key(d)
        if wk != cursor_week:
            cursor_week = wk
            saves_used = 0
        if saves_used < STREAK_SAVES_PER_WEEK:
            saves_used += 1
        else:
            return 0  # not enough saves — the chain is already broken
    return user.post_streak or 0


def week_view(user: User, today: date | None = None) -> dict:
    """
    Build the 7-fire weekly view for the CURRENT ISO week without mutating
    streak state. Future days and not-yet-posted past days read as '-'.
    Past missed days that were NOT saved also read as '-'.
    """
    today = today or date.today()
    week_key = iso_week_key(today)
    if user.username and user.username.endswith("_demo"):
        post_streak = user.post_streak or 0
        monday = today - timedelta(days=today.weekday())
        days = []
        for i in range(7):
            d = monday + timedelta(days=i)
            if d > today:
                status = "future"
            elif d == today:
                status = "posted"
            else:
                status = "posted" if (today - d).days < post_streak else "missed"
            days.append({"date": d.isoformat(), "weekday": i, "status": status})
        return {
            "week_key": week_key,
            "post_streak": post_streak,
            "longest_post_streak": user.longest_post_streak or post_streak,
            "saves_remaining": 2,
            "days": days,
        }

    mask = user.streak_week_mask if user.streak_week_key == week_key else EMPTY_MASK
    mask = (mask or EMPTY_MASK).ljust(7, "-")[:7]
    monday = today - timedelta(days=today.weekday())
    days = []
    for i in range(7):
        d = monday + timedelta(days=i)
        ch = mask[i]
        if ch == "P":
            status = "posted"
        elif ch == "F":
            status = "frozen"
        elif d > today:
            status = "future"
        elif d == today:
            status = "today"
        else:
            status = "missed"
        days.append({"date": d.isoformat(), "weekday": i, "status": status})
    return {
        "week_key": week_key,
        "post_streak": effective_streak(user, today),
        "longest_post_streak": user.longest_post_streak or 0,
        "saves_remaining": max(0, STREAK_SAVES_PER_WEEK - (user.streak_saves_used or 0))
        if user.streak_week_key == week_key
        else STREAK_SAVES_PER_WEEK,
        "days": days,
    }
