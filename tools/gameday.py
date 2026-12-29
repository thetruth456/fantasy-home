#!/usr/bin/env python3
"""NFL game-day window and the stay-alive refresh loop.

Pacific time (America/Los_Angeles). Endpoints are inclusive to the minute.

  Thursday  3:30 PM - 9:00 PM     Thursday Night Football
                                  (starts early so a kickstarted loop is
                                  already running before a ~5:15 PM lock)
  Saturday  1:00 PM through Sunday 11:30 PM
                                  Saturday games, the Sunday slate, and
                                  Sunday Night Football. SNF ends around
                                  9:30 PM; 11:30 PM leaves room for a long game.
  Monday    3:30 PM - 9:30 PM     Monday Night Football
                                  (starts early so a kickstarted loop is
                                  already running before a ~5:15 PM lock)

Inside the window the loop still refreshes hourly. It also shortens a sleep
so a refresh starts about 15 minutes before each known kickoff (the 10-20
minute pre-lock band). Kickoff times come from the Sleeper scores feed, then
the ESPN scoreboard, then the fixed fallback slate below. GitHub cron is not
the pre-lock clock: once a loop is running, the loop itself wakes for lock.

The loop no longer exits between game days. After the last game it sleeps
until the next window start or the next pre-lock wake, in chunks that fit
inside the 5h30m job budget, then dispatches a successor. That way a first
kickoff does not wait for GitHub cron, which on Dec 24-28 2026 landed hours
late (Thursday 5:27 PM PT after a 5:15 lock, Saturday 3:43 PM PT after a
1:30 lock, Monday 5:54 PM PT after a 5:15 lock). Unusual kickoff days use
the live slate even when the hardcoded window is closed.

Previous loop behavior, so this can be reverted without archaeology:

  The loop, the gate, and tools/gameday_kickstart.sh all required
  in_gameday_window. Outside that window the loop printed
  "Outside the game window; loop stopping." and exited. GitHub cron
  (gameday-loop.yml and the update.yml kickstart) was the only restart.
  Saturday still opened at 1:00 PM PT, 30 minutes before a 1:30 kickoff.
  Restore those `inside` checks, drop stay-alive idle sleeps, and make
  sleep-seconds hourly-or-prelock only while a refresh stamp exists.

Previous windows, so this can be reverted without archaeology:

  Thursday  5:00 PM - 9:00 PM
  Saturday  1:00 PM through Sunday 11:30 PM
  Monday    5:00 PM - 9:30 PM
  Sleeps were hourly only (60 minutes after the previous refresh start).
  Thursday 4:59 PM and Monday 4:59 PM were outside the window.

The older hourly window, also kept for a revert, was Saturday 1:00 PM PT
through Sunday 10:59 AM PT only. Thursday night, Sunday after 10:59 AM, and
Monday night were not hourly; outside that window tools/update.py refreshed
a file set only when its newest commit was missing, older than about 20
hours, or not on today's Pacific date. legacy_weekend_window below is that
old check. Hourly refreshes still use in_gameday_window. The stay-alive
loop also refreshes around live kickoffs on other days.

  python tools/gameday.py inside
      exit 0 inside the window, 1 outside. Prints "inside" or "outside" and the PT clock.
  python tools/gameday.py refresh-due
      exit 0 when a refresh should start now (window hourly/pre-lock, or a
      live kickoff on an unusual day). Optional FH_REFRESH_START.
  python tools/gameday.py handoff-due
      exit 0 when this job must dispatch a successor instead of starting a refresh.
      Reads FH_JOB_START (epoch seconds or ISO). FH_NOW overrides the clock (testing).
  python tools/gameday.py sleep-seconds
      print how long to sleep so the next refresh starts at the earlier of
      60 minutes after FH_REFRESH_START and ~15 minutes before the next kickoff.
      Outside the game window, sleep until the next window start or pre-lock
      wake instead of refreshing hourly.
  python tools/gameday.py sleep-crosses-budget
      exit 0 when that sleep would reach the 5h30m job budget.
  python tools/gameday.py budget-remaining
      print seconds left before the 5h30m handoff. Reads FH_JOB_START.
  python tools/gameday.py kickoffs
      print the kickoff times the pre-lock sleep is using.

FH_KICKOFFS overrides the schedule (comma-separated ISO times). An empty
value means hourly only. FH_SCHEDULE=fallback skips the network.
Nothing here reads or prints FH_REPORT_PASSWORD.
"""
import datetime as dt
import json
import os
import sys
import urllib.request
from zoneinfo import ZoneInfo

PT = ZoneInfo("America/Los_Angeles")

# Minutes from midnight, inclusive.
# Previous Thursday/Monday start, for an easy revert: 17 * 60 (5:00 PM PT).
THU_START = 15 * 60 + 30
THU_END = 21 * 60
SAT_START = 13 * 60
SUN_END = 23 * 60 + 30
MON_START = 15 * 60 + 30
MON_END = 21 * 60 + 30

# Hand off before the runner's 6 hour kill. 5h30 leaves time to dispatch.
# Do not start a refresh in the last 45 minutes of that budget: a slow cycle
# is capped at 40 minutes and the dispatch still has to run.
BUDGET_SECONDS = 5 * 60 * 60 + 30 * 60
INTERVAL_SECONDS = 60 * 60
REFRESH_RESERVE_SECONDS = 45 * 60

# Start the pre-lock refresh 15 minutes before kickoff (inside the 10-20
# minute band). A refresh that already started in [kickoff-20m, kickoff)
# covers that lock.
PRELOCK_LEAD_SECONDS = 15 * 60
PRELOCK_MAX_LEAD_SECONDS = 20 * 60
# After a kickoff, keep hourly refreshes for a typical game length even on
# a day the hardcoded window does not cover (Friday, Christmas, Wednesday).
GAME_HOLD_SECONDS = 4 * 60 * 60
FALLBACK_HORIZON_DAYS = 8

# Typical US slate, used only when Sleeper and ESPN cannot be read.
# weekday(): Monday=0 ... Sunday=6. Times are Pacific.
FALLBACK_KICKOFFS = {
    3: ((17, 15),),                          # Thursday night
    5: ((13, 30), (17, 0)),                  # Saturday
    6: ((10, 0), (13, 5), (13, 25), (17, 20)),  # Sunday
    0: ((17, 15),),                          # Monday night
}

SLEEPER = "https://api.sleeper.app"
ESPN_SCOREBOARD = (
    "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard"
    "?week=%s&seasontype=2&dates=%s"
)
KICKOFF_CACHE_SECONDS = 10 * 60
_KICKOFF_MEMO = {"when": None, "kickoffs": None, "source": None}


def legacy_weekend_window(now_pt):
    """Previous hourly window: Saturday 1:00 PM PT through Sunday 10:59 AM PT.

    Not used by the gate. Point in_hourly_window back at this to revert the
    Thursday / Sunday-evening / Monday extension.
    """
    wd, h = now_pt.weekday(), now_pt.hour
    return (wd == 5 and h >= 13) or (wd == 6 and h <= 10)


def legacy_night_window(now_pt):
    """Previous Thursday/Monday window: 5:00 PM PT start.

    Not used by the gate. Restore THU_START and MON_START to 17 * 60 to
    revert the early afternoon start.
    """
    wd = now_pt.weekday()
    minutes = _minutes(now_pt)
    if wd == 3:
        return 17 * 60 <= minutes <= THU_END
    if wd == 0:
        return 17 * 60 <= minutes <= MON_END
    return in_gameday_window(now_pt)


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


def _as_utc(when):
    if when.tzinfo is None:
        when = when.replace(tzinfo=dt.timezone.utc)
    return when.astimezone(dt.timezone.utc)


def unique_kickoffs(kickoffs):
    """Sorted unique kickoff instants. Games that share a minute are one lock."""
    seen = set()
    out = []
    for raw in kickoffs or []:
        when = _as_utc(raw).replace(second=0, microsecond=0)
        if when in seen:
            continue
        seen.add(when)
        out.append(when)
    out.sort()
    return out


def fallback_kickoffs(now):
    """Fixed PT slate for nearby Pacific dates.

    Previous horizon, for an easy revert: yesterday through tomorrow
    (`range(-1, 3)`). The stay-alive loop needs the next game day even
    when it is several sleeps away, so the fallback now looks eight days
    ahead.
    """
    now_pt = _as_utc(now).astimezone(PT)
    out = []
    for delta in range(-1, FALLBACK_HORIZON_DAYS + 1):
        day = (now_pt + dt.timedelta(days=delta)).date()
        for hour, minute in FALLBACK_KICKOFFS.get(day.weekday(), ()):
            local = dt.datetime(day.year, day.month, day.day, hour, minute, tzinfo=PT)
            out.append(local.astimezone(dt.timezone.utc))
    return unique_kickoffs(out)


def kickoff_covered(refresh_started, kickoff):
    """True when this refresh already started inside the 20-minute pre-lock band."""
    start = _as_utc(refresh_started)
    kick = _as_utc(kickoff)
    lead = (kick - start).total_seconds()
    return 0 < lead <= PRELOCK_MAX_LEAD_SECONDS


def in_kickoff_period(now, kickoffs):
    """True from 20 minutes before a known kickoff until about four hours after."""
    now = _as_utc(now)
    for kick in unique_kickoffs(kickoffs):
        start = kick - dt.timedelta(seconds=PRELOCK_MAX_LEAD_SECONDS)
        end = kick + dt.timedelta(seconds=GAME_HOLD_SECONDS)
        if start <= now <= end:
            return True
    return False


def in_refresh_period(now, kickoffs=None):
    """True when the loop should keep the hourly cadence."""
    now_pt = _as_utc(now).astimezone(PT)
    if in_gameday_window(now_pt):
        return True
    return bool(kickoffs) and in_kickoff_period(now, kickoffs)


def next_window_start(now):
    """Next instant the hardcoded hourly window opens, or None if already inside."""
    now_pt = _as_utc(now).astimezone(PT).replace(second=0, microsecond=0)
    if in_gameday_window(now_pt):
        return None
    cursor = now_pt + dt.timedelta(minutes=1)
    limit = now_pt + dt.timedelta(days=FALLBACK_HORIZON_DAYS)
    while cursor <= limit:
        if in_gameday_window(cursor):
            return cursor.astimezone(dt.timezone.utc)
        cursor += dt.timedelta(minutes=1)
    return None


def next_prelock_at(now, kickoffs, refresh_started=None):
    """When the next uncovered pre-lock refresh should start, or None."""
    now = _as_utc(now)
    best = None
    for kick in unique_kickoffs(kickoffs):
        if kick <= now:
            continue
        if refresh_started is not None and kickoff_covered(refresh_started, kick):
            continue
        pre = kick - dt.timedelta(seconds=PRELOCK_LEAD_SECONDS)
        if pre <= now:
            return now
        if best is None or pre < best:
            best = pre
    return best


def next_idle_wake(now, kickoffs):
    """Outside the hourly window: wake for the next window start or pre-lock."""
    now = _as_utc(now)
    candidates = []
    pre = next_prelock_at(now, kickoffs)
    if pre is not None:
        candidates.append(pre)
    window = next_window_start(now)
    if window is not None:
        candidates.append(window)
    if not candidates:
        return now + dt.timedelta(seconds=INTERVAL_SECONDS)
    return min(candidates)


def refresh_due(now, refresh_started=None, kickoffs=None):
    """True when a refresh should start at `now`."""
    now = _as_utc(now)
    kicks = unique_kickoffs(kickoffs)
    start = _as_utc(refresh_started) if refresh_started is not None else None
    for kick in kicks:
        if kick <= now:
            continue
        pre = kick - dt.timedelta(seconds=PRELOCK_LEAD_SECONDS)
        if pre <= now < kick and (start is None or not kickoff_covered(start, kick)):
            return True
    if not in_refresh_period(now, kicks):
        return False
    if start is None:
        return True
    if (now - start).total_seconds() >= INTERVAL_SECONDS:
        return True
    return next_refresh_at(start, now, kicks) <= now


def next_refresh_at(refresh_started, now, kickoffs=None, interval_s=INTERVAL_SECONDS):
    """When the next refresh should start: hourly cadence, or sooner for a lock."""
    start = _as_utc(refresh_started)
    now = _as_utc(now)
    target = start + dt.timedelta(seconds=interval_s)
    for kick in unique_kickoffs(kickoffs):
        if kick <= now:
            continue
        if kickoff_covered(start, kick):
            continue
        pre = kick - dt.timedelta(seconds=PRELOCK_LEAD_SECONDS)
        if pre <= now:
            return now
        if pre < target:
            target = pre
    return target


def sleep_seconds(refresh_started, now, interval_s=INTERVAL_SECONDS, kickoffs=None):
    """Seconds until the next refresh. 0 if that time is already past.

    Without kickoffs this is the previous hourly rule: 60 minutes after the
    previous refresh start. Pass kickoffs=[] to keep that hourly-only rule.

    Previous kickoff-aware rule, for an easy revert: always use
    next_refresh_at, which never sleeps longer than one hour. That rule is
    kept when kickoffs is empty. A non-empty slate now sleeps until the next
    window or pre-lock wake while the hourly window is closed, so the loop
    can stay alive between game days without refreshing all night.
    """
    if kickoffs is None:
        remain = interval_s - (_as_utc(now) - _as_utc(refresh_started)).total_seconds()
        if remain <= 0:
            return 0
        return int(remain)
    now = _as_utc(now)
    if refresh_due(now, refresh_started, kickoffs):
        return 0
    if kickoffs and not in_refresh_period(now, kickoffs):
        target = next_idle_wake(now, kickoffs)
    else:
        target = next_refresh_at(refresh_started, now, kickoffs, interval_s)
    remain = (target - now).total_seconds()
    if remain <= 0:
        return 0
    return int(remain)


def budget_remaining(job_started, now, budget_s=BUDGET_SECONDS):
    """Seconds left before this job must hand off. Never negative."""
    elapsed = (_as_utc(now) - _as_utc(job_started)).total_seconds()
    remain = budget_s - elapsed
    if remain <= 0:
        return 0
    return int(remain)


def sleep_crosses_budget(job_started, refresh_started, now, budget_s=BUDGET_SECONDS,
                         interval_s=INTERVAL_SECONDS, kickoffs=None):
    """True when sleeping until the next cadence point would reach the job budget.

    A job killed at the runner limit cannot dispatch its successor, so that
    sleep is skipped and the caller dispatches instead.
    """
    remain = sleep_seconds(refresh_started, now, interval_s, kickoffs)
    if remain <= 0:
        return False
    wake = _as_utc(now) + dt.timedelta(seconds=remain)
    cap = _as_utc(job_started) + dt.timedelta(seconds=budget_s)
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


def _http_json(url, timeout=20):
    req = urllib.request.Request(url, headers={
        "User-Agent": "fantasy-home-gameday",
        "Accept": "application/json",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def _parse_kickoff_value(raw):
    if raw is None or raw == "":
        return None
    if isinstance(raw, (int, float)):
        value = float(raw)
        if value > 1e12:
            value = value / 1000.0
        return dt.datetime.fromtimestamp(value, dt.timezone.utc)
    text = str(raw).strip()
    if not text:
        return None
    if text.isdigit():
        return _parse_kickoff_value(int(text))
    try:
        return _parse_when(text)
    except ValueError:
        return None


def kickoffs_from_sleeper_scores(rows):
    out = []
    for row in rows or []:
        md = row.get("metadata") or {}
        when = (_parse_kickoff_value(row.get("start_time"))
                or _parse_kickoff_value(md.get("date_time")))
        if when is not None:
            out.append(when)
    return out


def kickoffs_from_espn_scoreboard(payload):
    out = []
    for event in (payload or {}).get("events") or []:
        comp = (event.get("competitions") or [{}])[0]
        when = _parse_kickoff_value(comp.get("startDate") or event.get("date"))
        if when is not None:
            out.append(when)
    return out


def _sleeper_week_kickoffs(season, week, season_type="regular"):
    rows = _http_json("%s/scores/nfl/%s/%s/%s" % (SLEEPER, season_type, season, week))
    if not isinstance(rows, list):
        raise RuntimeError("Sleeper scores were not a list")
    found = kickoffs_from_sleeper_scores(rows)
    if not found:
        raise RuntimeError("Sleeper scores had no kickoff times")
    return found


def _espn_week_kickoffs(season, week, season_type=2):
    url = (
        "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard"
        "?week=%s&seasontype=%s&dates=%s" % (week, season_type, season)
    )
    payload = _http_json(url)
    found = kickoffs_from_espn_scoreboard(payload)
    if not found:
        raise RuntimeError("ESPN scoreboard had no kickoff times")
    return found


def _season_and_weeks(now):
    state = _http_json(SLEEPER + "/v1/state/nfl")
    season = str(state.get("season") or _as_utc(now).astimezone(PT).year)
    week = int(state.get("week") or 1)
    weeks = [week]
    if week < 18:
        weeks.append(week + 1)
    if week < 17:
        weeks.append(week + 2)
    if week > 1:
        weeks.append(week - 1)
    return season, weeks


def fetch_live_kickoffs(now):
    """Sleeper scores first, then ESPN. Raises if both sources fail.

    Regular-season and postseason feeds are both tried so a playoff kickoff
    on an unusual day still wakes the stay-alive loop.
    """
    season, weeks = _season_and_weeks(now)
    sleeper = []
    sleeper_error = None
    for season_type in ("regular", "post"):
        for week in weeks:
            try:
                sleeper.extend(_sleeper_week_kickoffs(season, week, season_type))
            except Exception as exc:  # noqa: BLE001 - try the next week, then ESPN
                sleeper_error = exc
    if sleeper:
        return unique_kickoffs(sleeper), "sleeper"
    espn = []
    espn_error = None
    for season_type in (2, 3):
        for week in weeks:
            try:
                espn.extend(_espn_week_kickoffs(season, week, season_type))
            except Exception as exc:  # noqa: BLE001
                espn_error = exc
    if espn:
        return unique_kickoffs(espn), "espn"
    raise RuntimeError("no live kickoffs (Sleeper: %s; ESPN: %s)" % (sleeper_error, espn_error))


def _cache_path():
    return os.environ.get("FH_KICKOFF_CACHE", "").strip() or os.path.join(
        os.environ.get("RUNNER_TEMP") or "/tmp", "fh-kickoffs.json")


def _read_cache(now):
    path = _cache_path()
    try:
        with open(path) as fh:
            blob = json.load(fh)
        saved = _parse_when(blob["saved"])
        if (_as_utc(now) - saved).total_seconds() > KICKOFF_CACHE_SECONDS:
            return None
        kicks = [_parse_when(x) for x in blob.get("kickoffs") or []]
        return unique_kickoffs(kicks), blob.get("source") or "cache"
    except Exception:  # noqa: BLE001 - cache is optional
        return None


def _write_cache(now, kickoffs, source):
    path = _cache_path()
    try:
        with open(path, "w") as fh:
            json.dump({
                "saved": _as_utc(now).isoformat(),
                "source": source,
                "kickoffs": [_as_utc(k).isoformat() for k in kickoffs],
            }, fh)
    except Exception:  # noqa: BLE001
        pass


def parse_kickoff_env(raw):
    raw = raw.strip()
    if not raw:
        return []
    out = []
    for part in raw.split(","):
        part = part.strip()
        if part:
            out.append(_parse_when(part))
    return unique_kickoffs(out)


def load_kickoffs(now=None):
    """Kickoffs for the pre-lock sleep. Never raises: falls back to the fixed slate."""
    if now is None:
        now = current_time()
    if "FH_KICKOFFS" in os.environ:
        return parse_kickoff_env(os.environ.get("FH_KICKOFFS", "")), "env"
    mode = os.environ.get("FH_SCHEDULE", "").strip().lower()
    if mode in ("fallback", "offline", "none"):
        return fallback_kickoffs(now), "fallback"
    memo_age = None
    if _KICKOFF_MEMO["when"] is not None:
        memo_age = (_as_utc(now) - _KICKOFF_MEMO["when"]).total_seconds()
    if memo_age is not None and 0 <= memo_age <= KICKOFF_CACHE_SECONDS:
        return _KICKOFF_MEMO["kickoffs"], _KICKOFF_MEMO["source"]
    cached = _read_cache(now)
    if cached is not None:
        _KICKOFF_MEMO.update(when=_as_utc(now), kickoffs=cached[0], source=cached[1])
        return cached
    try:
        kickoffs, source = fetch_live_kickoffs(now)
    except Exception:  # noqa: BLE001 - the loop must still schedule
        kickoffs, source = fallback_kickoffs(now), "fallback"
    _write_cache(now, kickoffs, source)
    _KICKOFF_MEMO.update(when=_as_utc(now), kickoffs=kickoffs, source=source)
    return kickoffs, source


def planned_kickoffs(now=None):
    kickoffs, _source = load_kickoffs(now)
    return kickoffs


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
    if cmd == "refresh-due":
        kickoffs = planned_kickoffs(now)
        started = os.environ.get("FH_REFRESH_START", "").strip()
        due = refresh_due(now, _parse_when(started) if started else None, kickoffs)
        sys.stdout.write("%s\n" % ("due" if due else "wait"))
        return 0 if due else 1
    if cmd == "handoff-due":
        due = handoff_due(_need("FH_JOB_START"), now)
        sys.stdout.write("%s\n" % ("due" if due else "ok"))
        return 0 if due else 1
    if cmd == "sleep-seconds":
        kickoffs = planned_kickoffs(now)
        started = os.environ.get("FH_REFRESH_START", "").strip() or os.environ.get("FH_JOB_START", "").strip()
        if not started:
            sys.stderr.write("FH_REFRESH_START is not set\n")
            return 2
        sys.stdout.write("%d\n" % sleep_seconds(_parse_when(started), now, kickoffs=kickoffs))
        return 0
    if cmd == "sleep-crosses-budget":
        kickoffs = planned_kickoffs(now)
        started = os.environ.get("FH_REFRESH_START", "").strip() or _need("FH_JOB_START")
        crosses = sleep_crosses_budget(
            _need("FH_JOB_START"), _parse_when(started), now, kickoffs=kickoffs)
        sys.stdout.write("%s\n" % ("yes" if crosses else "no"))
        return 0 if crosses else 1
    if cmd == "budget-remaining":
        sys.stdout.write("%d\n" % budget_remaining(_need("FH_JOB_START"), now))
        return 0
    if cmd == "kickoffs":
        kickoffs, source = load_kickoffs(now)
        sys.stdout.write("source %s\n" % source)
        for kick in kickoffs:
            local = kick.astimezone(PT)
            sys.stdout.write("%s %s\n" % (local.strftime("%a %Y-%m-%d %H:%M %Z"), kick.isoformat()))
        return 0
    sys.stderr.write("unknown command %s\n" % cmd)
    return 2


if __name__ == "__main__":
    sys.exit(main())
