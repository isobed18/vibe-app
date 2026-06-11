"""Unit tests for the daily outfit-post streak (register_post + effective_streak).

Run offline — a SimpleNamespace stands in for the User row, sqlalchemy is only
needed at import time for type hints in the module under test.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
USER_SERVICE = PROJECT_ROOT / "services" / "user-service"
if str(USER_SERVICE) not in sys.path:
    sys.path.insert(0, str(USER_SERVICE))

pytest.importorskip("sqlalchemy")

from user_svc.core.post_streak import (  # noqa: E402
    STREAK_SAVES_PER_WEEK,
    effective_streak,
    iso_week_key,
    register_post,
    week_view,
)


def make_user(**overrides):
    user = SimpleNamespace(
        xp=0, level=1,
        post_streak=0, longest_post_streak=0,
        last_post_date=None,
        streak_week_key=None, streak_week_mask=None, streak_saves_used=0,
    )
    for k, v in overrides.items():
        setattr(user, k, v)
    return user


class TestRegisterPost:
    def test_consecutive_days_grow_streak(self):
        user = make_user()
        d = date(2026, 6, 1)  # Monday
        register_post(None, user, today=d)
        r = register_post(None, user, today=date(2026, 6, 2))
        assert r["post_streak"] == 2
        assert r["counted_today"] is True

    def test_same_day_is_idempotent(self):
        user = make_user()
        d = date(2026, 6, 1)
        register_post(None, user, today=d)
        r = register_post(None, user, today=d)
        assert r["counted_today"] is False
        assert r["xp_awarded"] == 0
        assert user.post_streak == 1

    def test_one_missed_day_is_covered_by_a_save(self):
        user = make_user()
        register_post(None, user, today=date(2026, 6, 1))
        r = register_post(None, user, today=date(2026, 6, 3))  # missed 6/2
        assert r["post_streak"] == 2
        assert r["saves_used_now"] == 1
        assert r["saves_remaining"] == STREAK_SAVES_PER_WEEK - 1

    def test_too_many_missed_days_break_the_chain(self):
        user = make_user()
        register_post(None, user, today=date(2026, 6, 1))
        # 6/2, 6/3, 6/4 missed (same ISO week) → only 2 saves → broken.
        r = register_post(None, user, today=date(2026, 6, 5))
        assert r["post_streak"] == 1


class TestEffectiveStreak:
    def test_alive_when_posted_yesterday(self):
        user = make_user(post_streak=5, last_post_date=date(2026, 6, 1),
                         streak_week_key=iso_week_key(date(2026, 6, 1)))
        assert effective_streak(user, today=date(2026, 6, 2)) == 5

    def test_alive_when_saves_can_cover_the_gap(self):
        user = make_user(post_streak=5, last_post_date=date(2026, 6, 1),
                         streak_week_key=iso_week_key(date(2026, 6, 1)))
        # 6/2 and 6/3 missed → 2 saves cover it; today 6/4 still open.
        assert effective_streak(user, today=date(2026, 6, 4)) == 5

    def test_dead_when_gap_exceeds_saves(self):
        user = make_user(post_streak=5, last_post_date=date(2026, 6, 1),
                         streak_week_key=iso_week_key(date(2026, 6, 1)))
        # 6/2..6/4 missed (3 days, same week) → only 2 saves → dead.
        assert effective_streak(user, today=date(2026, 6, 5)) == 0

    def test_week_view_reports_effective_not_stored_streak(self):
        user = make_user(post_streak=9, last_post_date=date(2026, 6, 1),
                         streak_week_key=iso_week_key(date(2026, 6, 1)),
                         streak_week_mask="P------")
        view = week_view(user, today=date(2026, 6, 8))
        assert view["post_streak"] == 0  # chain died days ago — don't show 9

    def test_no_posts_means_zero(self):
        assert effective_streak(make_user(), today=date(2026, 6, 1)) == 0
