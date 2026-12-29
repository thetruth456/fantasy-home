"""Data sources for the update pipeline: Sleeper, Fieldwork (props), FantasyPros (ranks) and Yahoo Sports consensus. Stdlib only."""
import json, os, re, time, unicodedata, urllib.request, urllib.error

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0.0.0 Safari/537.36")
SLEEPER = "https://api.sleeper.app"


def log(*a):
    msg = " ".join(str(x) for x in a)
    # surface problems as annotations on the GitHub Actions run summary page
    if os.environ.get("GITHUB_ACTIONS") == "true" and msg.startswith(("WARNING", "ERROR")):
        print("::%s::%s" % ("warning" if msg.startswith("WARNING") else "error", msg.replace("\n", " ")), flush=True)
    else:
        print(msg, flush=True)


def http_get(url, tries=3, timeout=60):
    """GET with a browser User-Agent and simple retry/backoff. Returns text; raises on failure."""
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001 - log and retry
            last = e
            log("  fetch failed (%d/%d) %s: %s" % (i + 1, tries, url[:100], e))
            time.sleep(2 * (i + 1))
    raise RuntimeError("giving up on %s: %s" % (url, last))


def get_json(url, **kw):
    return json.loads(http_get(url, **kw))


# ---------------------------------------------------------------- Sleeper
def sleeper_state():
    s = get_json(SLEEPER + "/v1/state/nfl")
    if not isinstance(s, dict) or "week" not in s:
        raise RuntimeError("unexpected Sleeper state: %r" % (s,))
    return s


def sleeper_schedule(season):
    d = get_json("%s/schedule/nfl/regular/%s" % (SLEEPER, season))
    if not isinstance(d, list) or len(d) < 100:
        raise RuntimeError("schedule looks empty")
    return d


def sleeper_scores(season, week):
    """Live game states for one NFL week (status, quarter_num, time_remaining in metadata). [] if unavailable."""
    try:
        d = get_json("%s/scores/nfl/regular/%s/%s" % (SLEEPER, season, week))
    except Exception:
        return []
    return d if isinstance(d, list) else []


def week_final(season, week):
    """True once every NFL game of that regular-season week is final in Sleeper's scores feed
    (Sleeper's league last_scored_leg only moves the next morning)."""
    g = sleeper_scores(season, week)
    return bool(g) and all(x.get("status") == "complete" or (x.get("metadata") or {}).get("is_over") for x in g)


def week_started(season, week):
    """True once any NFL game of that week has kicked off or finished.

    Pregame rows and a missing scores feed do not count. /state/nfl is not
    consulted: that week number can move on Monday night, before Thursday's
    first game.
    """
    g = sleeper_scores(season, week)
    if not g:
        return False
    for x in g:
        md = x.get("metadata") or {}
        status = x.get("status")
        if status == "complete" or md.get("is_over"):
            return True
        if status in ("in_progress", "in_game") or md.get("is_in_progress"):
            return True
        if status not in (None, "", "pre_game", "scheduled"):
            return True
    return False


def _week_games(schedule, week):
    w = int(week)
    return [g for g in schedule or [] if int(g.get("week") or 0) == w]


def _score_over(scores, home, away):
    if not home or not away:
        return False
    for x in scores or []:
        md = x.get("metadata") or {}
        if md.get("home_team") == home and md.get("away_team") == away:
            return x.get("status") == "complete" or bool(md.get("is_over"))
    return False


def game_over(g, scores=None):
    """One NFL game is over when the schedule says complete, or the scores feed does."""
    if g.get("status") == "complete":
        return True
    return _score_over(scores, g.get("home"), g.get("away"))


def week_games_final(schedule, week, scores=None):
    """True when every NFL game that week is over. Does not read /state/nfl.

    Schedule rows are the list of games. A row still marked open counts once the
    scores feed says that game is over. With no schedule rows, a non-empty scores
    list that is entirely final is enough.
    """
    gs = _week_games(schedule, week)
    if gs:
        return all(game_over(g, scores) for g in gs)
    return bool(scores) and all(
        x.get("status") == "complete" or (x.get("metadata") or {}).get("is_over") for x in scores)


def team_game_over(team, week, schedule, scores=None):
    """True when this NFL team's game that week is over.

    A team that plays some other week but not this one is on a bye, which is over.
    An unknown abbreviation is not a bye: a mismatched code must not close a lineup
    or a week that has not been played. A missing team is not over either.
    """
    if not team:
        return False
    gs = [g for g in _week_games(schedule, week) if team in (g.get("home"), g.get("away"))]
    if gs:
        return all(game_over(g, scores) for g in gs)
    if not _week_games(schedule, week):
        return False
    return any(team in (g.get("home"), g.get("away")) for g in schedule or [])


def team_lookup(stats, players):
    """pid -> NFL team. Week stats win; the players dump fills anyone who has not played."""
    by = {}
    for e in stats or []:
        pid = e.get("player_id")
        if pid and e.get("team"):
            by[str(pid)] = e["team"]
    players = players or {}

    def team_of(pid):
        pid = str(pid)
        if pid in by:
            return by[pid]
        return (players.get(pid) or {}).get("team") or ""

    return team_of


def starters_done(starters, team_of, week, schedule, scores=None):
    """True when every real starter's NFL game that week is over. Empty slots do not count."""
    saw = False
    for pid in starters or []:
        if pid is None or str(pid) in ("", "0"):
            continue
        saw = True
        if not team_game_over(team_of(pid), week, schedule, scores):
            return False
    return saw


def _matchup_pairs(matchups):
    by = {}
    for m in matchups or []:
        if m.get("matchup_id") is None or m.get("roster_id") is None:
            continue
        by.setdefault(m["matchup_id"], []).append(m)
    return [v for v in by.values() if len(v) == 2]


def finished_matchups(matchups, team_of, week, schedule, scores=None):
    """Roster pairs whose starters have all finished. The rest of the week can still be open."""
    if not _week_games(schedule, week):
        return []
    out = []
    for pair in _matchup_pairs(matchups):
        if all(starters_done(m.get("starters"), team_of, week, schedule, scores) for m in pair):
            out.append((pair[0]["roster_id"], pair[1]["roster_id"]))
    return out


def week_starters_final(matchups, team_of, week, schedule, scores=None):
    """True when every lineup in every head-to-head that week is done."""
    pairs = _matchup_pairs(matchups)
    if not pairs or not _week_games(schedule, week):
        return False
    return all(starters_done(m.get("starters"), team_of, week, schedule, scores) for pair in pairs for m in pair)


def week_decided(schedule, week, scores=None, matchups=None, team_of=None):
    """A fantasy week is decided when every NFL game is over, or every starter is.

    /state/nfl is not consulted. Pass matchups and team_of to use the starter rule;
    without them only the games themselves can close the week.
    """
    if week_games_final(schedule, week, scores):
        return True
    if matchups is not None and team_of is not None:
        return week_starters_final(matchups, team_of, week, schedule, scores)
    return False


def completed_leg(season, last_scored, reg_end, matchup_fn, players=None, schedule=None):
    """How many regular-season weeks are done.

    Starts at the league's last_scored_leg. Counts each following week that is
    already decided, and stops at the first week that is not. Does not read
    /state/nfl: that week number stays put until Tuesday and then jumps ahead
    of last_scored_leg, so either reading leaves a finished week out.
    Returns (last, schedule).
    """
    sched = schedule if schedule is not None else sleeper_schedule(season)
    last = int(last_scored or 0)
    reg_end = int(reg_end)
    while last < reg_end:
        w = last + 1
        if week_games_final(sched, w, None):
            last = w
            log("week %d: every game final, counting it as completed" % last)
            continue
        scores = sleeper_scores(season, w)
        if week_games_final(sched, w, scores):
            last = w
            log("week %d: every game final, counting it as completed" % last)
            continue
        try:
            stats = sleeper_stats(season, w, "regular")
        except Exception:  # noqa: BLE001
            stats = []
        try:
            matchups = matchup_fn(w) if matchup_fn else []
        except Exception:  # noqa: BLE001
            matchups = []
        if week_decided(sched, w, scores, matchups, team_lookup(stats, players)):
            last = w
            log("week %d: every starter is done, counting it as completed" % last)
            continue
        break
    return last, sched


PROJ_POS = "&".join("position%5B%5D=" + p for p in ["QB", "RB", "WR", "TE", "K", "DEF"])


def sleeper_projections(season, week, season_type):
    d = get_json("%s/projections/nfl/%s/%s?season_type=%s&%s" % (SLEEPER, season, week, season_type, PROJ_POS), timeout=120)
    if not isinstance(d, list) or len(d) < 500:
        raise RuntimeError("projections look empty (%s rows)" % (len(d) if isinstance(d, list) else d))
    return d


def sleeper_stats(season, week, season_type):
    d = get_json("%s/stats/nfl/%s/%s?season_type=%s" % (SLEEPER, season, week, season_type), timeout=120)
    return d if isinstance(d, list) else []


def sleeper_season_stats(season):
    """One season-to-date stat line per player (week is null; gp is games played so far)."""
    d = get_json("%s/stats/nfl/%s?season_type=regular" % (SLEEPER, season), timeout=120)
    if not isinstance(d, list) or len(d) < 1000:
        raise RuntimeError("season stats look empty (%s)" % (len(d) if isinstance(d, list) else d))
    return d


def sleeper_season_projections(season):
    """Full-season stat projections, including ADP. Scored later with each league's settings."""
    d = get_json("%s/projections/nfl/%s?season_type=regular&%s&order_by=adp_half_ppr" % (SLEEPER, season, PROJ_POS), timeout=120)
    if not isinstance(d, list) or len(d) < 500:
        raise RuntimeError("season projections look empty (%s)" % (len(d) if isinstance(d, list) else d))
    return d


def sleeper_players(cache_dir, max_age_h=24):
    """The big players dump. Sleeper asks for at most one call a day, so keep a cache file."""
    os.makedirs(cache_dir, exist_ok=True)
    path = os.path.join(cache_dir, "players.json")
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < max_age_h * 3600:
        try:
            d = json.load(open(path))
            if len(d) > 5000:
                log("  players dump: using cache (%d players)" % len(d))
                return d
        except Exception:  # noqa: BLE001
            pass
    try:
        d = get_json(SLEEPER + "/v1/players/nfl", timeout=180)
        if not isinstance(d, dict) or len(d) < 5000:
            raise RuntimeError("players dump looks empty")
        json.dump(d, open(path, "w"))
        log("  players dump: fetched (%d players)" % len(d))
        return d
    except Exception as e:  # noqa: BLE001
        if os.path.exists(path):
            log("  players dump fetch failed (%s); using stale cache" % e)
            return json.load(open(path))
        raise


def sleeper_league_bundle(league_id, week):
    L = get_json("%s/v1/league/%s" % (SLEEPER, league_id))
    R = get_json("%s/v1/league/%s/rosters" % (SLEEPER, league_id))
    U = get_json("%s/v1/league/%s/users" % (SLEEPER, league_id))
    try:
        M = get_json("%s/v1/league/%s/matchups/%s" % (SLEEPER, league_id, week))
    except Exception as e:  # noqa: BLE001
        log("  matchups unavailable for %s: %s" % (league_id, e))
        M = []
    if not isinstance(L, dict) or not L.get("scoring_settings") or not isinstance(R, list) or not R:
        raise RuntimeError("league %s data looks empty" % league_id)
    return dict(league=L, rosters=R, users=U if isinstance(U, list) else [], matchups=M if isinstance(M, list) else [])


# ---------------------------------------------------------------- Fieldwork props
def fetch_fieldwork(season, week):
    html = http_get("https://fieldworklines.com/nfl/%s/week-%s" % (season, week), timeout=90)
    chunks = re.findall(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', html)
    flight = "".join(json.loads(c) for c in chunks)
    dec = json.JSONDecoder()
    out = {}
    for k, n in [("players", "players"), ("cellPool", "cell"), ("quotePool", "quote")]:
        i = flight.find('"%s":[' % k)
        if i < 0:
            raise RuntimeError("Fieldwork page has no %s" % k)
        out[n] = dec.raw_decode(flight[i + len(k) + 3:])[0]
    m = re.search(r'"lastSuccessAt":"\$?D?([^"]+)"', flight)
    out["lastSuccessAt"] = m.group(1) if m else None
    m = re.search(r'collected: <time dateTime="([^"]+)"', html)
    out["collected"] = m.group(1) if m else None
    if len(out["players"]) < 50 or len(out["cell"]) < 100 or len(out["quote"]) < 100:
        raise RuntimeError("Fieldwork data looks empty (%d players)" % len(out["players"]))
    return out


# ---------------------------------------------------------------- FantasyPros ranks
FP_PAGES = {"half-point-ppr-flex": 100, "ppr-flex": 100, "qb": 20, "k": 15, "dst": 15,
            "half-point-ppr-te": 40, "ppr-te": 40}


def _ecr(html):
    i = html.index("var ecrData = ")
    return json.JSONDecoder().raw_decode(html[i + len("var ecrData = "):])[0]


def fetch_fp(week):
    """Return {page: players} for each ranking page. Pages whose week differs from `week` are rejected."""
    out = {}
    for page, minimum in FP_PAGES.items():
        try:
            html = http_get("https://www.fantasypros.com/nfl/rankings/%s.php" % page, timeout=90)
            d = _ecr(html)
            players = d.get("players") or []
            if len(players) < minimum:
                raise RuntimeError("only %d players" % len(players))
            if str(d.get("week")) != str(week):
                raise RuntimeError("FantasyPros is on week %s, not %s" % (d.get("week"), week))
            out[page] = players
        except Exception as e:  # noqa: BLE001
            log("  FantasyPros %s unavailable: %s" % (page, e))
    return out


def fetch_fp_ros(page, season):
    """One FantasyPros rest-of-season ranking. Rejects a draft ranking or a different season.

    Returns {players, scoring, updated, year, page}. Week is 0 on these pages and is not checked.
    """
    html = http_get("https://www.fantasypros.com/nfl/rankings/%s.php" % page, timeout=90)
    d = _ecr(html)
    kind = "%s %s" % (d.get("type") or "", d.get("ranking_type_name") or "")
    if "ROS" not in kind.upper():
        raise RuntimeError("not a rest-of-season ranking (%s)" % kind.strip())
    year = d.get("year")
    if year is not None and str(year) != str(season):
        raise RuntimeError("FantasyPros ROS year is %s, not %s" % (year, season))
    players = d.get("players") or []
    if len(players) < 50:
        raise RuntimeError("only %d players" % len(players))
    scoring = str(d.get("scoring") or "").upper()
    if "half" in page and "HALF" not in scoring:
        raise RuntimeError("expected half-PPR, got %s" % (d.get("scoring"),))
    if "half" not in page and "PPR" in scoring and "HALF" in scoring:
        raise RuntimeError("expected PPR, got %s" % (d.get("scoring"),))
    if "half" not in page and "ppr" in page and "PPR" not in scoring:
        raise RuntimeError("expected PPR, got %s" % (d.get("scoring"),))
    return {"players": players, "scoring": d.get("scoring"), "updated": d.get("last_updated"), "year": year, "page": page}


# ---------------------------------------------------------------- Yahoo Sports consensus (FantasyPros partner API)
# Yahoo's own weekly ranking articles use this consensus of the five Yahoo Sports Fantasy analysts.
# Early in the week the partner API often has ranks from only some of those five. Accept the
# available consensus once at least YAHOO_MIN_EXPERTS have published: three is a majority of
# the five, so one or two late analysts cannot stand in for the Yahoo Sports ranking.
YAHOO_FILTERS = "9:317:747:7604:7666"
YAHOO_EXPERTS = frozenset({"9", "317", "747", "7604", "7666"})
YAHOO_N_EXPERTS = 5
YAHOO_MIN_EXPERTS = 3
YAHOO_MIN = {"FLX": 80, "TE": 25, "QB": 15, "K": 10, "DST": 10}
# Internal page keys match FantasyPros so the same lookup rules apply.
YAHOO_PAGES = (
    ("FLX", "HALF", "half-point-ppr-flex"),
    ("FLX", "PPR", "ppr-flex"),
    ("TE", "HALF", "half-point-ppr-te"),
    ("TE", "PPR", "ppr-te"),
    ("QB", "HALF", "qb"),
    ("K", "HALF", "k"),
    ("DST", "HALF", "dst"),
)


def yahoo_url(season, week, position, scoring):
    return ("https://partners.fantasypros.com/api/v1/consensus-rankings.php"
            "?sport=NFL&year=%s&week=%s&position=%s&scoring=%s&filters=%s"
            % (season, week, position, scoring, YAHOO_FILTERS))


def parse_yahoo(d, week, season, position, scoring, minimum):
    """Players from one Yahoo Sports consensus payload.

    Raises if the payload is the wrong week, year, scoring, or analyst set.
    Accepts the available consensus when at least YAHOO_MIN_EXPERTS of the five
    Yahoo Sports analysts have published; a thinner count is rejected.
    """
    if not isinstance(d, dict):
        raise RuntimeError("Yahoo consensus payload is not an object")
    if str(d.get("week")) != str(week):
        raise RuntimeError("Yahoo consensus is on week %s, not %s" % (d.get("week"), week))
    year = d.get("year")
    if year is not None and str(year) != str(season):
        raise RuntimeError("Yahoo consensus year is %s, not %s" % (year, season))
    got_pos = str(d.get("position_id") or "").upper()
    if got_pos and got_pos != str(position).upper():
        raise RuntimeError("Yahoo consensus position is %s, not %s" % (got_pos, position))
    got_scoring = str(d.get("scoring") or "").upper()
    if position in ("FLX", "TE") and got_scoring and got_scoring != str(scoring).upper():
        raise RuntimeError("Yahoo consensus scoring is %s, not %s" % (got_scoring, scoring))
    filters = {x.strip() for x in str(d.get("filters") or "").replace(":", ",").split(",") if x.strip()}
    experts = d.get("total_experts")
    if filters and filters != YAHOO_EXPERTS:
        raise RuntimeError("Yahoo consensus filters are %s, not the five Yahoo Sports analysts" % (d.get("filters"),))
    if experts is not None:
        try:
            n_experts = int(experts)
        except (TypeError, ValueError):
            raise RuntimeError("Yahoo consensus expert count is %s" % experts)
        if n_experts < YAHOO_MIN_EXPERTS:
            raise RuntimeError("Yahoo consensus has %s experts, need at least %s of the five Yahoo Sports analysts"
                               % (experts, YAHOO_MIN_EXPERTS))
        if n_experts > YAHOO_N_EXPERTS:
            raise RuntimeError("Yahoo consensus has %s experts, more than the five Yahoo Sports analysts" % experts)
    if not filters and experts is None:
        raise RuntimeError("Yahoo consensus did not name the Yahoo Sports analysts")
    players = d.get("players") or []
    if len(players) < minimum:
        raise RuntimeError("only %d players" % len(players))
    return players


def yahoo_expert_count(d):
    """How many Yahoo Sports analysts contributed to this payload. Missing count means all five."""
    experts = (d or {}).get("total_experts")
    if experts is None:
        return YAHOO_N_EXPERTS
    return int(experts)


def fetch_yahoo(season, week):
    """Return ({page: players}, expert_count) for Yahoo Sports weekly consensus ranks.

    Best League uses HALF; ZBT, Oopsilons, and SpaceX use PPR. QB, K, and DST
    ranks do not change with reception scoring. Pages that fail are omitted.
    expert_count is the fewest analysts on any accepted page, or None when none were accepted.
    """
    out = {}
    counts = []
    for position, scoring, page in YAHOO_PAGES:
        try:
            d = get_json(yahoo_url(season, week, position, scoring), timeout=90)
            out[page] = parse_yahoo(d, week, season, position, scoring, YAHOO_MIN[position])
            counts.append(yahoo_expert_count(d))
        except Exception as e:  # noqa: BLE001
            log("  Yahoo consensus %s %s unavailable: %s" % (position, scoring, e))
    return out, (min(counts) if counts else None)


# ---------------------------------------------------------------- game lines (ESPN public scoreboard, DraftKings odds)
ESPN_ALIAS = {"WAS": "WSH", "JAC": "JAX"}


def fetch_game_lines(season, week):
    """Return {team: {total, spread, team_total, opp_total}} for games that have not finished, keyed by ESPN abbreviation
    (WAS and JAC mapped to WSH and JAX). spread is that team's own line (negative = favorite). Games without a posted
    line, or already final, are left out. Raises if ESPN is unreachable or is showing a different week."""
    d = get_json("https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?week=%s&seasontype=2&dates=%s" % (week, season), timeout=45)
    wk = (d.get("week") or {}).get("number")
    if wk is not None and str(wk) != str(week):
        raise RuntimeError("ESPN scoreboard is on week %s, not %s" % (wk, week))
    events = d.get("events") or []
    if not events:
        raise RuntimeError("ESPN scoreboard has no games")
    out = {}
    for e in events:
        c = (e.get("competitions") or [{}])[0]
        if ((e.get("status") or {}).get("type") or {}).get("completed"):
            continue
        odds = (c.get("odds") or [None])[0]
        if not odds:
            continue
        total = odds.get("overUnder")
        teams = {t["homeAway"]: ESPN_ALIAS.get(t["team"]["abbreviation"], t["team"]["abbreviation"]) for t in c.get("competitors", [])}
        if not isinstance(total, (int, float)) or set(teams) != {"home", "away"}:
            continue
        # margin and favorite: the favorite flags and details text ("KC -1.5") agree; spread is the home team's line
        m = re.match(r"\s*([A-Z]{2,4})\s+(-?\d+(?:\.\d+)?)", odds.get("details") or "")
        fav = None
        if (odds.get("homeTeamOdds") or {}).get("favorite"):
            fav = teams["home"]
        elif (odds.get("awayTeamOdds") or {}).get("favorite"):
            fav = teams["away"]
        if odds.get("details") in ("EVEN", "PK", "Pick", "PICK"):
            margin, fav = 0.0, None
        elif m and isinstance(odds.get("spread"), (int, float)) and abs(abs(odds["spread"]) - abs(float(m.group(2)))) < 1e-6:
            margin = abs(float(m.group(2)))
            fav = ESPN_ALIAS.get(m.group(1), m.group(1))
        elif fav and isinstance(odds.get("spread"), (int, float)):
            margin = abs(odds["spread"])
        else:
            continue
        if not (20 <= total <= 80) or margin > 30 or (margin and fav not in teams.values()):
            log("  ESPN line looks wrong for %s @ %s (total %s, margin %s); skipped" % (teams["away"], teams["home"], total, margin))
            continue
        for side, other in (("home", "away"), ("away", "home")):
            t, o = teams[side], teams[other]
            own = 0.0 if not margin else (-margin if t == fav else margin)
            out[t] = dict(total=float(total), spread=own, team_total=total / 2 - own / 2, opp_total=total / 2 + own / 2)
    return out


def _scoreboard(season, week):
    d = get_json("https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?week=%s&seasontype=2&dates=%s" % (week, season), timeout=45)
    wk = (d.get("week") or {}).get("number")
    if wk is not None and str(wk) != str(week):
        raise RuntimeError("ESPN scoreboard is on week %s, not %s" % (wk, week))
    return d


def venues_from_scoreboard(d, week):
    """{team: venue} from an ESPN scoreboard payload. Both clubs share that game's actual venue.
    Completed games stay in the map so a played kickoff can still be described. Raises if the week
    does not match or there are no games."""
    wk = (d.get("week") or {}).get("number")
    if wk is not None and str(wk) != str(week):
        raise RuntimeError("ESPN scoreboard is on week %s, not %s" % (wk, week))
    events = d.get("events") or []
    if not events:
        raise RuntimeError("ESPN scoreboard has no games")
    out = {}
    for e in events:
        c = (e.get("competitions") or [{}])[0]
        st = ((e.get("status") or {}).get("type") or {})
        state = st.get("state") or ("post" if st.get("completed") else "pre")
        v = c.get("venue") or {}
        addr = v.get("address") or {}
        kick = c.get("startDate") or e.get("date")
        info = dict(
            venue_id=str(v.get("id") or ""),
            venue=v.get("fullName") or "",
            city=addr.get("city") or "",
            region=addr.get("state") or "",
            country=addr.get("country") or "",
            indoor=bool(v.get("indoor")),
            neutral=bool(c.get("neutralSite")),
            kickoff=kick,
            state=state)
        for t in c.get("competitors") or []:
            ab = ((t.get("team") or {}).get("abbreviation")) or ""
            if not ab:
                continue
            out[ESPN_ALIAS.get(ab, ab)] = info
    return out


def fetch_venues(season, week):
    """Actual stadium and kickoff for every team that plays this week. Raises if ESPN is unreachable or on another week."""
    return venues_from_scoreboard(_scoreboard(season, week), week)


# ---------------------------------------------------------------- kicker over/unders (PrizePicks two-way lines)
# Fieldwork's week page has no kicker markets. PrizePicks posts a standard over/under for
# field goals made and for kicking points (3 per field goal + 1 per extra point). Demon/goblin
# alternates and over-only prices are not an over/under and are left out.
KICKER_OU = {"FG Made": "fg", "Kicking Points": "kp"}


def parse_kicker_props(d):
    """Rows {name, team, fg, kp} from a PrizePicks projections payload. Raises if the payload is not that feed."""
    if not isinstance(d, dict) or not isinstance(d.get("data"), list):
        raise RuntimeError("PrizePicks payload has no projections")
    byid = {}
    for x in d.get("included") or []:
        if isinstance(x, dict):
            byid[(x.get("type"), x.get("id"))] = x
    best = {}  # (player id, stat) -> (updated, line, name, team)
    for p in d["data"]:
        if not isinstance(p, dict):
            continue
        a = p.get("attributes") or {}
        if a.get("odds_type") != "standard" or a.get("allowed_wager_types") != "under_or_over":
            continue
        if a.get("status") not in (None, "pre_game"):
            continue
        rel = p.get("relationships") or {}
        st = ((rel.get("stat_type") or {}).get("data")) or {}
        stat = (byid.get((st.get("type"), st.get("id"))) or {}).get("attributes") or {}
        kind = KICKER_OU.get(stat.get("name") or a.get("stat_type"))
        if not kind:
            continue
        pl = ((rel.get("new_player") or {}).get("data")) or {}
        player = (byid.get((pl.get("type"), pl.get("id"))) or {}).get("attributes") or {}
        if player.get("position") not in (None, "", "K"):
            continue
        name, team = player.get("name") or player.get("display_name"), player.get("team")
        line = a.get("line_score")
        if not name or not isinstance(line, (int, float)) or isinstance(line, bool):
            continue
        pid = pl.get("id") or name
        key = (pid, kind)
        updated = a.get("updated_at") or ""
        prev = best.get(key)
        if prev is None or updated > prev[0]:
            best[key] = (updated, float(line), name, team or "")
    acc = {}
    for (pid, kind), (_u, line, name, team) in best.items():
        row = acc.setdefault(pid, {"name": name, "team": team, "fg": None, "kp": None})
        row[kind] = line
        row["name"], row["team"] = name, team
    return list(acc.values())


def fetch_kicker_props():
    """Current NFL kicker over/unders. Raises if PrizePicks is unreachable or the payload is unusable."""
    d = get_json("https://partner-api.prizepicks.com/projections?league_id=9&per_page=1000", timeout=90)
    return parse_kicker_props(d)


def norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[.']", "", s)
    s = re.sub(r"\b(jr|sr|ii|iii|iv)\b", "", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()
