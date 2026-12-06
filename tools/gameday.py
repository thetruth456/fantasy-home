#!/usr/bin/env python3
"""NFL game-day window for the hourly refresh loop.

Pacific time (America/Los_Angeles). Endpoints are inclusive to the minute.

  Thursday  5:00 PM - 9:00 PM     Thursday Night Football
  Saturday  1:00 PM through Sunday 11:30 PM
                                  Saturday games, the Sunday slate, and
                                  Sunday Night Football. SNF ends around
                                  9:30 PM; 11:30 PM leaves room for a long game.
  Monday    5:00 PM - 9:30 PM     Monday Night Football

The previous hourly window, so this can be reverted without archaeology, was
Saturday 1:00 PM PT through Sunday 10:59 AM PT only. Thursday night, Sunday
after 10:59 AM, and Monday night were not hourly; outside that window
tools/update.py refreshed a file set only when its newest commit was missing,
older than about 20 hours, or not on today's Pacific date. legacy_weekend_window
below is that old check. The gate uses in_gameday_window.

  python tools/gameday.py inside
      exit 0 inside the window, 1 outside. Prints "inside" or "outside" and the PT clock.
  python tools/gameday.py handoff-due
      exit 0 when this job must dispatch a successor instead of starting a refresh.
      Reads FH_JOB_START (epoch seconds or ISO). FH_NOW overrides the clock (testing).
  python tools/gameday.py sleep-seconds
      print how long to sleep so the next refresh starts 60 minutes after FH_REFRESH_START.
  python tools/gameday.py sleep-crosses-budget
      exit 0 when that sleep would reach the 5h30m job budget (do not sleep; dispatch).

Nothing here reads or prints FH_REPORT_PASSWORD.
"""
import datetime as dt
import os
import sys
from zoneinfo import ZoneInfo

PT = ZoneInfo("America/Los_Angeles")

# Minutes from midnight, inclusive.
THU_START = 17 * 60
THU_END = 21 * 60
SAT_START = 13 * 60
SUN_END = 23 * 60 + 30
MON_START = 17 * 60
MON_END = 21 * 60 + 30

# Hand off before the runner's 6 hour kill. 5h30 leaves time to dispatch.
# Do not start a refresh in the last 45 minutes of that budget: a slow cycle
# is capped at 40 minutes and the dispatch still has to run.
BUDGET_SECONDS = 5 * 60 * 60 + 30 * 60
INTERVAL_SECONDS = 60 * 60
REFRESH_RESERVE_SECONDS = 45 * 60


def legacy_weekend_window(now_pt):
    """Previous hourly window: Saturday 1:00 PM PT through Sunday 10:59 AM PT.

    Not used by the gate. Point in_hourly_window back at this to revert the
    Thursday / Sunday-evening / Monday extension.
    """
    wd, h = now_pt.weekday(), now_pt.hour
    return (wd == 5 and h >= 13) or (wd == 6 and h <= 10)


def _minutes(now_pt):
    return now_pt.hour * 60 + now_pt.minute


def in_gameday_window(now_pt):
    """True during the NFL game-day hourly windows. now_pt is America/Los_Angeles."""
    wd = now_pt.weekday()
    minutes = _minutes(now_pt)
    if wd == 3:  # Thursday, TNF
        return THU_START <= minutes <= THU_END
    if wd == 5:  # Saturday 1:00 PM through midnight
        return minutes >= SAT_START
    if wd == 6:  # Sunday through 11:30 PM
        return minutes <= SUN_END
    if wd == 0:  # Monday, MNF
        return MON_START <= minutes <= MON_END
    return False


def handoff_due(job_started, now, budget_s=BUDGET_SECONDS, reserve_s=REFRESH_RESERVE_SECONDS):
    """True when there is not enough time left to refresh and still dispatch."""
    elapsed = (now - job_started).total_seconds()
    return elapsed + reserve_s >= budget_s


def sleep_seconds(refresh_started, now, interval_s=INTERVAL_SECONDS):
    """Seconds until 60 minutes after the previous refresh start. 0 if that is already past."""
    remain = interval_s - (now - refresh_started).total_seconds()
    if remain <= 0:
        return 0
    return int(remain)


def sleep_crosses_budget(job_started, refresh_started, now, budget_s=BUDGET_SECONDS, interval_s=INTERVAL_SECONDS):
    """True when sleeping until the next cadence point would reach the job budget.

    A job killed at the runner limit cannot dispatch its successor, so that
    sleep is skipped and the caller dispatches instead.
    """
    remain = sleep_seconds(refresh_started, now, interval_s)
    if remain <= 0:
        return False
    wake = now + dt.timedelta(seconds=remain)
    cap = job_started + dt.timedelta(seconds=budget_s)
    return wake >= cap


def _parse_when(raw):
    raw = str(raw).strip()
    if raw.isdigit():
        return dt.datetime.fromtimestamp(int(raw), dt.timezone.utc)
    when = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if when.tzinfo is None:
        when = when.replace(tzinfo=dt.timezone.utc)
    return when.astimezone(dt.timezone.utc)


def current_time():
    raw = os.environ.get("FH_NOW", "").strip()
    if not raw:
        return dt.datetime.now(dt.timezone.utc)
    return _parse_when(raw)


def _need(name):
    raw = os.environ.get(name, "").strip()
    if not raw:
        sys.stderr.write("%s is not set\n" % name)
        raise SystemExit(2)
    return _parse_when(raw)


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    cmd = argv[0] if argv else "inside"
    now = current_time()
    if cmd == "inside":
        now_pt = now.astimezone(PT)
        inside = in_gameday_window(now_pt)
        sys.stdout.write("%s %s\n" % ("inside" if inside else "outside", now_pt.strftime("%a %Y-%m-%d %H:%M %Z")))
        return 0 if inside else 1
    if cmd == "handoff-due":
        due = handoff_due(_need("FH_JOB_START"), now)
        sys.stdout.write("%s\n" % ("due" if due else "ok"))
        return 0 if due else 1
    if cmd == "sleep-seconds":
        sys.stdout.write("%d\n" % sleep_seconds(_need("FH_REFRESH_START"), now))
        return 0
    if cmd == "sleep-crosses-budget":
        crosses = sleep_crosses_budget(_need("FH_JOB_START"), _need("FH_REFRESH_START"), now)
        sys.stdout.write("%s\n" % ("yes" if crosses else "no"))
        return 0 if crosses else 1
    sys.stderr.write("unknown command %s\n" % cmd)
    return 2


if __name__ == "__main__":
    sys.exit(main())
