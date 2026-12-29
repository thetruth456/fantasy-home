#!/usr/bin/env python3
"""Rebuild the site's data files (*-report.js) from Sleeper, Fieldwork props, FantasyPros ranks and Yahoo Sports consensus ranks.

Run by .github/workflows/update.yml. The schedule gate below decides
whether that run rewrites the weekly reports. The same clock, with its own
staleness check, is reported to the workflow as GITHUB_OUTPUT keys
`reports` and `rankings` so the workflow can regenerate power rankings and luck.

Inside the game-day window (Thursday 3:30-9:00 PM, Saturday 1:00 PM through
Sunday 11:30 PM, Monday 3:30-9:30 PM, Pacific) a run always refreshes.
Previous Thursday/Monday start, for an easy revert: 5:00 PM PT.
Outside it, a file set refreshes when its newest commit is missing, older
than about 20 hours, or not on today's Pacific date. The hour of the run is
not part of that outside-window decision. The previous hourly window was
Saturday 1:00 PM PT through Sunday 10:59 AM PT only (tools/gameday.py).

Environment:
  FORCE=true       skip the time gate and always write (the "Refresh everything" button sets this)
  FH_NOW=<iso>     pretend it is this UTC time (testing the gate)
  FH_OUT_DIR=<dir> write the data files here instead of the repo root (testing)
  FH_CACHE_DIR     where the Sleeper players dump is cached (default <repo>/.cache)
  FH_REPORT_PASSWORD  required to write reports: files are encrypted (tools/seal.py); without it nothing is written
  GITHUB_OUTPUT    when set, append reports=true/false and rankings=true/false

Weather uses the public Open-Meteo forecast (no key) and the ESPN scoreboard for the real stadium.
"""
import datetime as dt
import json
import os
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build  # noqa: E402
import gameday  # noqa: E402
import keepers  # noqa: E402
import seal  # noqa: E402
import sources as S  # noqa: E402
import weather  # noqa: E402
from sources import log  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
USER_ID = "861321841237696512"  # kfelder30
PT = ZoneInfo("America/Los_Angeles")

# key -> (data file, Sleeper league id, FantasyPros flex ranking page)
LEAGUES = {
    "best": ("best-league-report.js", "1389358450705727488", "half-point-ppr-flex"),
    "zbt": ("zbt-report.js", "1389375330296279040", "ppr-flex"),
    "oops": ("oopsilons-report.js", "1389754735367589888", "ppr-flex"),
    "spacex": ("spacex-report.js", "1398902725940367360", "ppr-flex"),
}
TIME_FIELDS = ("generated", "asof", "sources")
GROUPS = ("STARTERS", "BENCH", "WAIVER", "DEFENSE", "KICKERS", "QBS", "TES", "KEEPERS")


# ------------------------------------------------------------------ schedule gate
# About 20 hours: long enough that a second cron the same PT date does not
# rebuild immediately, short enough that a run which landed before dawn does
# not leave the site stale until the next morning.
STALE_AFTER = dt.timedelta(hours=20)


def in_hourly_window(now_pt):
    """Game-day hourly window. See gameday.in_gameday_window.

    Thursday 3:30 PM-9:00 PM PT, Saturday 1:00 PM through Sunday 11:30 PM PT,
    Monday 3:30 PM-9:30 PM PT. Previous Thursday/Monday start, for an easy
    revert: 5:00 PM PT. Older window, Saturday 1:00 PM PT through Sunday
    10:59 AM PT only:

        return gameday.legacy_weekend_window(now_pt)
    """
    return gameday.in_gameday_window(now_pt)


def _as_pt(when):
    if when is None:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=dt.timezone.utc)
    return when.astimezone(PT)


def kwargs_kickoffs(now_pt):
    """Kickoffs for the stay-alive gate. Empty unless the cycle asked for them.

    Tests call should_run without this env, so the hardcoded window stays the
    only hourly path unless a test sets FH_KICKOFFS or FH_KICKOFF_GATE.
    """
    if os.environ.get("FH_KICKOFF_GATE", "").strip().lower() not in ("1", "true", "yes") \
            and "FH_KICKOFFS" not in os.environ:
        return []
    now = now_pt.astimezone(dt.timezone.utc) if now_pt.tzinfo else now_pt.replace(tzinfo=PT).astimezone(dt.timezone.utc)
    kicks, _source = gameday.load_kickoffs(now)
    return kicks


def should_run(now_pt, force, last_commit=None):
    """Whether this invocation should write.

    The game-day window stays hourly: Thursday 3:30 PM-9:00 PM PT, Saturday
    1:00 PM through Sunday 11:30 PM PT, and Monday 3:30 PM-9:30 PM PT. Outside
    that window, refresh when the newest commit touching this file set is
    missing, older than about 20 hours, or not on today's Pacific date. The
    hour of the run is not a gate. GitHub's cron often lands around 3 AM PT;
    the old rule that waited for the first run at or after 9 AM never fired
    on those days, so weekday reports stayed stale.

    Saturday morning, Sunday after 11:30 PM, and Monday outside 3:30-9:30 PM
    stay outside the hourly window, so they use this same staleness check.
    Previous Monday/Thursday start, for an easy revert: 5:00 PM PT.
    FORCE skips both checks. last_commit is ignored inside the hourly window.

    Previous hourly window, for an easy revert: Saturday 1:00 PM PT through
    Sunday 10:59 AM PT (gameday.legacy_weekend_window). Sunday afternoon was
    not hourly under that rule.

    Previous daily gate, kept here so it can be reverted without archaeology.
    Restore the hour check and pass committed_today from committed_on()
    instead of last_commit:

        if now_pt.hour < 9:
            return False, "outside the window and before 9 AM PT"
        if committed_today:
            return False, "already committed for this PT date"
        return True, "daily run at or after 9 AM PT"
    """
    if force:
        return True, "forced"
    if in_hourly_window(now_pt):
        return True, "inside the game-day hourly window"
    # Stay-alive loop: a live kickoff can land on a day the hardcoded window
    # does not cover. Previous gate, for an easy revert: skip this block and
    # keep only in_hourly_window plus the staleness check below.
    kickoffs = kwargs_kickoffs(now_pt)
    if kickoffs and gameday.in_refresh_period(now_pt, kickoffs):
        return True, "inside a kickoff refresh period"
    when = _as_pt(last_commit)
    if when is None:
        return True, "no commit on this file set yet"
    now_local = now_pt.astimezone(PT)
    if when.date() != now_local.date():
        return True, "last commit is not on this PT date"
    if now_local - when >= STALE_AFTER:
        return True, "last commit is older than 20 hours"
    return False, "already refreshed on this PT date within 20 hours"


REPORT_FILES = (
    "best-league-report.js",
    "zbt-report.js",
    "oopsilons-report.js",
    "spacex-report.js",
)
RANK_FILES = (
    "best-power-data.js", "best-podcast-data.js", "best-playoff-data.js",
    "zbt-power-data.js", "zbt-podcast-data.js", "zbt-playoff-data.js",
    "oops-power-data.js", "oops-podcast-data.js", "oops-playoff-data.js",
    "spacex-power-data.js", "spacex-podcast-data.js", "spacex-playoff-data.js",
)


def _commit_times(paths, root=None):
    """Committer times of commits touching paths, newest first.

    None when git cannot be read. An empty list means those paths have no
    commits. Either result is "not already done": missing history should
    refresh, not stay stale.
    """
    root = root or ROOT
    try:
        proc = subprocess.run(
            ["git", "-C", root, "log", "--pretty=format:%cI", "--", *list(paths)],
            capture_output=True, text=True, timeout=30, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        log("WARNING: could not read commit dates (%s); treating the file set as due" % e)
        return None
    if proc.returncode != 0:
        err = (proc.stderr or "").strip().splitlines()
        log("WARNING: git log failed (%s); treating the file set as due" % (err[0] if err else proc.returncode))
        return None
    times = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            when = dt.datetime.fromisoformat(line)
        except ValueError:
            continue
        if when.tzinfo is None:
            when = when.replace(tzinfo=dt.timezone.utc)
        times.append(when)
    return times


def latest_commit(paths, root=None):
    """Committer time of the newest commit touching paths, or None if there is none."""
    times = _commit_times(paths, root=root)
    if not times:
        return None
    return times[0]


def committed_on(now_pt, paths, root=None):
    """True when a commit touching one of paths has a committer time on now_pt's Pacific date.

    The daily gate uses latest_commit (age and date of the newest commit), not
    this boolean. This stays so the Pacific-date boundary of the git log can
    still be tested, including a revert to the old once-per-date check.
    A git failure does not skip the run: missing history should refresh, not stay stale.
    """
    times = _commit_times(paths, root=root)
    if not times:
        return False
    day = now_pt.astimezone(PT)
    start = day.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + dt.timedelta(days=1)
    for when in times:
        local = when.astimezone(PT)
        if start <= local < end:
            return True
    return False


def emit_output(key, value):
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as f:
        f.write("%s=%s\n" % (key, "true" if value else "false"))


# ------------------------------------------------------------------ data file io
def read_data(path, key, K):
    return seal.read(path, "REPORTS." + key, K)


def write_data(path, key, d, K):
    """Always encrypted (tools/seal.py); there is no plaintext path."""
    obj = {"META": d["META"]}
    for g in GROUPS:
        obj[g] = d.get(g) or []
    K.write(path, "REPORTS." + key, obj)


def canon(d):
    if not d:
        return None
    m = {k: v for k, v in (d.get("META") or {}).items() if k not in TIME_FIELDS}
    return json.dumps([m] + [d.get(g) or [] for g in GROUPS], sort_keys=True)


def iso(t):
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def final_week_stats(season, week, sched, current_stats):
    """Stat lines for weeks whose games are all final. The in-progress week is left out."""
    weeks = [w for w in range(1, int(week)) if build.schedule_complete(sched, w)]
    try:
        if S.week_final(season, week):
            weeks.append(int(week))
    except Exception as e:  # noqa: BLE001
        log("WARNING: could not check whether week %s is final (%s)" % (week, e))
    out = {}
    for w in weeks:
        if w == int(week):
            out[w] = current_stats
            continue
        try:
            out[w] = S.sleeper_stats(season, w, "regular")
        except Exception as e:  # noqa: BLE001
            log("WARNING: stats for week %s unavailable (%s); playoff SOS leaves that week out" % (w, e))
    log("playoff SOS baseline: %d final weeks" % len(out))
    return out


# ------------------------------------------------------------------ main
def main():
    force = os.environ.get("FORCE", "").strip().lower() in ("1", "true", "yes")
    now = dt.datetime.now(dt.timezone.utc)
    if os.environ.get("FH_NOW"):
        now = dt.datetime.fromisoformat(os.environ["FH_NOW"].replace("Z", "+00:00"))
        if now.tzinfo is None:
            now = now.replace(tzinfo=dt.timezone.utc)
    now_pt = now.astimezone(PT)
    reports_last = latest_commit(REPORT_FILES)
    rankings_last = latest_commit(RANK_FILES)
    reports_ok, why = should_run(now_pt, force, reports_last)
    rankings_ok, why_rank = should_run(now_pt, force, rankings_last)
    emit_output("reports", reports_ok)
    emit_output("rankings", rankings_ok)
    log("Now %s UTC = %s PT (%s)." % (
        now.strftime("%Y-%m-%d %H:%M"), now_pt.strftime("%a %Y-%m-%d %H:%M %Z"),
        "forced" if force else "gated"))
    log("Reports? %s: %s" % ("YES" if reports_ok else "NO", why))
    log("Power/luck? %s: %s" % ("YES" if rankings_ok else "NO", why_rank))
    if not reports_ok:
        return 0
    try:  # fail closed: no password (or the wrong one) -> write nothing
        K = seal.Key()
    except seal.SealError as e:
        log("ERROR: %s" % e)
        return 1
    out_dir = os.environ.get("FH_OUT_DIR") or ROOT
    cache_dir = os.environ.get("FH_CACHE_DIR") or os.path.join(ROOT, ".cache")
    os.makedirs(out_dir, exist_ok=True)

    # --- Sleeper core (everything depends on this)
    try:
        state = S.sleeper_state()
        week, season, stype = int(state["week"]), str(state.get("season") or state.get("league_season")), state.get("season_type", "regular")
        log("Sleeper state: season %s week %s (%s)" % (season, week, stype))
        if stype != "regular":
            log("Not in the regular season; nothing to update.")
            return 0
        sched = S.sleeper_schedule(season)
        projs = S.sleeper_projections(season, week, stype)
        stats = S.sleeper_stats(season, week, stype)
        players = S.sleeper_players(cache_dir)
    except Exception as e:  # noqa: BLE001
        log("ERROR: Sleeper core data unavailable, leaving the site unchanged: %s" % e)
        return 1
    proj_asof = iso(dt.datetime.now(dt.timezone.utc) if not os.environ.get("FH_NOW") else now)
    games = {}
    for g in sched:
        if g.get("week") != week:
            continue
        day = dt.date.fromisoformat(g["date"]).strftime("%a")
        games[g["home"]] = (g, "vs", g["away"], day)
        games[g["away"]] = (g, "@", g["home"], day)
    ctx = dict(week=week, players=players, proj={x["player_id"]: x for x in projs if x.get("player_id")},
               stats={x["player_id"]: x["stats"] for x in stats if x.get("player_id") and x.get("stats")}, games=games)
    log("projections %d, stats %d, games this week %d" % (len(ctx["proj"]), len(ctx["stats"]), len(games) // 2))
    try:
        week_stats = final_week_stats(season, week, sched, stats)
    except Exception as e:  # noqa: BLE001
        log("WARNING: playoff SOS baseline failed (%s); that column stays a dash" % e)
        week_stats = {}

    # --- props (Fieldwork)
    overrides = None
    try:
        overrides = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "overrides.json")))
    except Exception:  # noqa: BLE001
        pass
    ovr_players = (overrides or {}).get("players", {}) if str((overrides or {}).get("week")) == str(week) else {}
    props = None
    props_asof = None
    try:
        fw = S.fetch_fieldwork(season, week)
        props = build.Props(fw, ovr_players)
        props_asof = fw.get("lastSuccessAt") or fw.get("collected")
        log("Fieldwork props: %d players (lines collected %s)" % (len(fw["players"]), props_asof))
        if props.kicker_markets:
            log("WARNING: Fieldwork has kicker markets (%s); the kicker table uses PrizePicks over/unders instead" % ", ".join(props.kicker_markets))
    except Exception as e:  # noqa: BLE001
        log("WARNING: Fieldwork props unavailable, keeping the previous props for this week: %s" % e)

    # --- kicker over/unders (PrizePicks). Separate from Fieldwork, which has no kicker markets.
    kicker_props = None
    kicker_props_asof = None
    try:
        kicker_rows = S.fetch_kicker_props()
        kicker_props = build.KickerProps(kicker_rows)
        kicker_props_asof = proj_asof
        n_fg = sum(1 for r in kicker_rows if r.get("fg") is not None)
        n_kp = sum(1 for r in kicker_rows if r.get("kp") is not None)
        n_both = sum(1 for r in kicker_rows if r.get("fg") is not None and r.get("kp") is not None)
        log("kicker O/U: %d players, %d FG lines, %d kicking-point lines, %d with both" % (len(kicker_rows), n_fg, n_kp, n_both))
        if not kicker_rows:
            log("WARNING: PrizePicks has no two-way kicker lines; kicker prop cells stay dashes")
    except Exception as e:  # noqa: BLE001
        log("WARNING: kicker over/unders unavailable, keeping the previous kicker lines for this week: %s" % e)

    # --- FantasyPros ranks
    fp = None
    fp_asof = None
    try:
        pages = S.fetch_fp(week)
        if pages:
            fp = build.FPRanks(pages)
            fp_asof = proj_asof
            log("FantasyPros pages: %s" % ", ".join("%s=%d" % (k, len(v)) for k, v in pages.items()))
            if len(pages) < len(S.FP_PAGES):
                log("WARNING: some FantasyPros pages missing; those ranks keep previous values")
        else:
            log("WARNING: no FantasyPros pages available, keeping the previous ranks for this week")
    except Exception as e:  # noqa: BLE001
        log("WARNING: FantasyPros unavailable: %s" % e)

    # --- Yahoo Sports consensus ranks (FantasyPros partner API, five Yahoo analysts)
    yahoo = None
    yahoo_asof = None
    yahoo_experts = None
    try:
        pages, yahoo_experts = S.fetch_yahoo(season, week)
        if pages:
            yahoo = build.YahooRanks(pages)
            yahoo_asof = proj_asof
            log("Yahoo consensus pages: %s (%s/%s analysts)" % (
                ", ".join("%s=%d" % (k, len(v)) for k, v in pages.items()),
                yahoo_experts if yahoo_experts is not None else "?", S.YAHOO_N_EXPERTS))
            if len(pages) < len(S.YAHOO_PAGES):
                log("WARNING: some Yahoo consensus pages missing; those ranks keep previous values")
        else:
            log("WARNING: no Yahoo consensus pages available, keeping the previous ranks for this week")
    except Exception as e:  # noqa: BLE001
        log("WARNING: Yahoo consensus unavailable: %s" % e)

    # --- game lines (ESPN) for the Defense table
    lines = None
    lines_asof = None
    try:
        lines = S.fetch_game_lines(season, week)
        lines_asof = proj_asof if lines else None
        log("ESPN game lines: %d teams with a total and spread" % len(lines))
        if not lines:
            log("WARNING: ESPN has no posted lines for this week yet; defense line columns show dashes")
    except Exception as e:  # noqa: BLE001
        log("WARNING: ESPN game lines unavailable, keeping the previous lines for this week: %s" % e)

    # --- venues and kickoff weather (actual stadium, including neutral sites)
    venues = None
    try:
        venues = S.fetch_venues(season, week)
        log("ESPN venues: %d teams" % len(venues))
    except Exception as e:  # noqa: BLE001
        log("WARNING: ESPN venues unavailable, weather keeps previous values: %s" % e)
    wx_result = None
    if venues is not None:
        try:
            wx_result = weather.build_weather_map(venues, now, cache_dir=cache_dir)
        except Exception as e:  # noqa: BLE001
            log("WARNING: weather failed (%s); outdoor cells keep previous values" % e)
            wx_result = None
    ctx["wx"] = wx_result.by_team if wx_result is not None else None
    ctx["kicker_props"] = kicker_props
    fresh_weather_asof = wx_result.asof if wx_result is not None else None

    # Season-long inputs for the Best / Oopsilons keeper table. Counts only; names stay out of the log.
    keeper_shared = None
    try:
        keeper_shared = keepers.load_shared(season)
        log("keeper inputs: season stats %d, projections %d, ros pages %s" % (
            len(keeper_shared["stats"]), len(keeper_shared["proj"]),
            ", ".join(sorted(keeper_shared["ros"])) or "none"))
    except Exception as e:  # noqa: BLE001
        log("WARNING: keeper inputs unavailable (%s); Best and Oopsilons keep the previous keeper table" % e)

    changed, failed = [], []
    for key, (fn, lid, flex_page) in LEAGUES.items():
        path = os.path.join(out_dir, fn)
        prev = read_data(path if os.path.exists(path) else os.path.join(ROOT, fn), key, K)
        pm = (prev or {}).get("META") or {}
        same_week = bool(prev) and str(pm.get("week")) == str(week)
        prev_rows = {}
        prev_lines = {}
        if same_week:
            for g in GROUPS:
                if g == "KEEPERS":  # no weekly prop cells; "team" there is the fantasy owner
                    continue
                for r in prev.get(g, []):
                    prev_rows[(r["name"], r["team"])] = r
            for r in prev.get("DEFENSE", []):  # last known line per team, used only if ESPN is down
                if r.get("total") is not None and r.get("opptot") is not None:
                    prev_lines[build.team_norm(r["team"])] = dict(total=r["total"], spread=r["spread"], opp_total=r["opptot"], team_total=r["total"] - r["opptot"])
        psrc = pm.get("sources", {}) if same_week else {}
        try:
            bundle = S.sleeper_league_bundle(lid, week)
            ctx["lines"] = lines if lines is not None else prev_lines
            d = build.build_league(ctx, bundle, USER_ID, props, fp, flex_page, prev_rows,
                                    (prev or {}).get("DEFENSE") if same_week else None,
                                    (prev or {}).get("KICKERS") if same_week else None,
                                    (prev or {}).get("QBS") if same_week else None,
                                    (prev or {}).get("TES") if same_week else None,
                                    yahoo)
        except Exception as e:  # noqa: BLE001
            log("ERROR: league %s failed (%s); keeping its previous data" % (key, e))
            failed.append(key)
            continue
        keeper_meta = None
        if keepers.enabled(key):
            prev_k = (prev or {}).get("KEEPERS") if same_week else None
            prev_km = pm.get("keepers") if same_week else None
            try:
                if keeper_shared is None:
                    raise RuntimeError("shared inputs unavailable")
                pack = keepers.build(bundle, keeper_shared, players)
                d["KEEPERS"] = pack["rows"]
                keeper_meta = pack["meta"]
            except Exception as e:  # noqa: BLE001
                log("WARNING: keepers for %s failed (%s); keeping the previous table" % (key, e))
                d["KEEPERS"] = list(prev_k or [])
                keeper_meta = prev_km
            log("        keepers: %d ranked, %d ineligible" % (
                len(d.get("KEEPERS") or []), len((keeper_meta or {}).get("ineligible") or [])))
        m = d.pop("meta")
        scoring = m["scoring"]

        def score_fn(st, pos, scoring=scoring):
            return build.score_stats(scoring, st, pos)

        def pos_of(pid):
            return (players.get(str(pid)) or {}).get("position") or ""

        sos_note = "Playoff SOS was not available for this run, so that column is a dash."
        try:
            allowed, league_avg = build.points_allowed(sched, week_stats, pos_of, score_fn, list(week_stats))
            build.apply_sos([d["STARTERS"], d["BENCH"], d["WAIVER"], d.get("DEFENSE") or [], d.get("KICKERS") or [],
                             d.get("QBS") or [], d.get("TES") or []],
                            allowed, league_avg, sched)
            sos_note = build.SOS_NOTE
        except Exception as e:  # noqa: BLE001
            log("WARNING: playoff SOS failed for %s (%s)" % (key, e))
        try:
            page = keepers.ros_page(scoring)
            block = ((keeper_shared or {}).get("ros") or {}).get(page) if page and keeper_shared else None
            ros = keepers.RosIndex((block or {}).get("players")) if block else None

            def lookup(name, team, pos, ros=ros):
                return ros.lookup(name, team, pos) if ros else None

            proj_by = keepers._index_rows((keeper_shared or {}).get("proj")) if keeper_shared else {}
            values, src = build.roster_values(bundle["rosters"], players, lookup, proj_by, score_fn)
            trades = build.trade_targets(bundle["rosters"], bundle["users"], USER_ID, values,
                                         bundle["league"].get("roster_positions") or [],
                                         bundle["league"].get("total_rosters") or len(bundle["rosters"]), src)
        except Exception as e:  # noqa: BLE001
            log("WARNING: trade targets failed for %s (%s)" % (key, e))
            trades = dict(team="", user="", source="", positions=[], note="Trade targets were not available for this run.")
        try:
            waivers = build.waiver_snapshot(bundle["league"], bundle["rosters"], bundle["users"], USER_ID)
        except Exception as e:  # noqa: BLE001
            log("WARNING: waiver standings failed for %s (%s)" % (key, e))
            waivers = None
        log("        trades: %d thin positions; waivers: %s" % (
            len((trades or {}).get("positions") or []), (waivers or {}).get("mode") or "missing"))
        ros_asof = None
        if keepers.enabled(key):
            block = (keeper_shared or {}).get("ros", {}).get((keeper_meta or {}).get("ros_page")) if keeper_shared else None
            ros_asof = (block or {}).get("updated") if block else (psrc.get("ros_asof") if same_week else None)
        sources = dict(
            proj_asof=proj_asof,
            props_asof=props_asof if props is not None else psrc.get("props_asof"),
            fp_asof=fp_asof if fp is not None else psrc.get("fp_asof"),
            yahoo_asof=yahoo_asof if yahoo is not None else psrc.get("yahoo_asof"),
            yahoo_experts=yahoo_experts if yahoo is not None else psrc.get("yahoo_experts"),
            lines_asof=lines_asof if lines is not None else (psrc.get("lines_asof") if prev_lines else None),
            weather_asof=fresh_weather_asof if fresh_weather_asof else (psrc.get("weather_asof") if same_week else None),
            kicker_props_asof=kicker_props_asof if kicker_props is not None else (psrc.get("kicker_props_asof") if same_week else None),
            ros_asof=ros_asof)
        notes = build.notes_for(d["STARTERS"] + d["BENCH"] + d["WAIVER"] + d.get("KICKERS", []) + d.get("DEFENSE", []) + d.get("QBS", []) + d.get("TES", []), overrides, week)
        if keepers.extra_note(key):
            notes = list(notes) + [keepers.extra_note(key)]
        if sos_note:
            notes = list(notes) + [sos_note]
        META = dict(
            key=key, week=week, season=season, season_type=stype, league_id=m["league_id"], name=m["name"],
            title="%s Week %d: roster, kickers, waiver QBs, waiver TEs, waiver flex options and prop tiebreakers" % (m["name"], week),
            lineup=m.get("lineup"),
            quick=build.quick_read(d),
            wcap=build.waiver_caption(d["WAIVER"]),
            setup=build.setup_text(m, week),
            notes=notes,
            scoring=m["scoring"], fp_page=flex_page, sources=sources,
            asof=build.asof_text(sources), generated=iso(now if os.environ.get("FH_NOW") else dt.datetime.now(dt.timezone.utc)))
        if keeper_meta is not None:
            META["keepers"] = keeper_meta
        META["trades"] = trades
        if waivers is not None:
            META["waivers"] = waivers
        d["META"] = META
        if canon(d) == canon(prev) and not force:
            log("%-7s no substantive change; leaving file as is" % key)
            continue
        if canon(d) == canon(prev):
            log("%-7s unchanged data, rewriting timestamps (forced)" % key)
        else:
            log("%-7s data changed -> %s" % (key, fn))
        write_data(path, key, d, K)
        changed.append(key)
        rows = []
        for g in GROUPS:
            rows.extend(d.get(g) or [])
        unranked = [r for r in rows if r.get("fp") == build.DASH and r.get("status") in ("Healthy", "Questionable") and r.get("pos") in ("RB", "WR", "TE", "QB", "K", "DEF")]
        if unranked:
            log("        no FantasyPros rank for %d player(s) (names not logged: Actions logs are public)" % len(unranked))
        unranked_y = [r for r in rows if r.get("yh") == build.DASH and r.get("status") in ("Healthy", "Questionable") and r.get("pos") in ("RB", "WR", "TE", "QB", "K", "DEF")]
        if unranked_y:
            log("        no Yahoo rank for %d player(s) (names not logged: Actions logs are public)" % len(unranked_y))
        ks = d.get("KICKERS") or []
        log("        kickers: %d (%d rostered)" % (len(ks), sum(1 for r in ks if r.get("slot") != "WAIVER")))
        qrows = d.get("QBS") or []
        log("        quarterbacks: %d (%d rostered)" % (len(qrows), sum(1 for r in qrows if r.get("slot") != "WAIVER")))
        trows = d.get("TES") or []
        log("        tight ends: %d (%d rostered)" % (len(trows), sum(1 for r in trows if r.get("slot") != "WAIVER")))
        noprops = [r for r in d["STARTERS"] + d["BENCH"] + d["WAIVER"] if r["pos"] in ("RB", "WR", "TE") and r["status"] not in build.SKIP_PROPS and r["pp"] is None]
        if noprops:
            log("        no prop-implied pts (missing lines) for %d player(s)" % len(noprops))
    log("Done. Changed: %s. Failed: %s." % (", ".join(changed) or "none", ", ".join(failed) or "none"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
