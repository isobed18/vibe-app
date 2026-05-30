"""
Daily at-risk streak reminder runner.

Calls user-service's internal reminder endpoint, which notifies every user with
an active outfit-post streak who hasn't posted yet today (so they can post
before the streak breaks at midnight UTC).

Schedule this once a day in the early evening, e.g. ~20:00 local:

  Windows Task Scheduler:
    program:   python
    arguments: C:\Users\ishak\WardrobeAware\scripts\send_streak_reminders.py
    trigger:   daily 20:00

  cron:
    0 20 * * *  python /path/to/scripts/send_streak_reminders.py

The endpoint is idempotent per day (one reminder per user per day), so running
it more than once is harmless.
"""
import os
import sys

import httpx

USER_SVC = os.getenv("USER_SERVICE_URL", "http://localhost:8001")


def main() -> int:
    try:
        resp = httpx.post(f"{USER_SVC}/internal/streak/send-reminders", timeout=60.0)
        resp.raise_for_status()
        data = resp.json()
        print(f"streak reminders: reminded={data.get('reminded')} of {data.get('candidates')} at-risk")
        return 0
    except Exception as exc:
        print(f"streak reminder run failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
