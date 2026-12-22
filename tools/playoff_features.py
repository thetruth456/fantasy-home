"""Current-round previews, playoff stars, and bench blunders.

Used by tools/playoffs.py. Player points come from Sleeper matchups.
Championship win/loss stakes reuse tools/power.py's existing bracket simulation.
"""
import json
import math
import os

import build
import leagues as LG
import podcast as PC
import power as PWR
import sources as S

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FLEX_SLOTS = set(PWR.FLEX)


def player_name(pid, players):
    pid = str(pid)
    info = (players or {}).get(pid) or {}
    name = (info.get("full_name") or "").strip()
    if not name:
        name = ((info.get("first_name") or "") + " " + (info.get("last_name") or "")).strip()
    if not name and pid.isalpha() and len(pid) <= 3:
        name = pid + " DEF"
    return name or pid


def player_pos(pid, players):
    info = (players or {}).get(str(pid)) or {}
    pos = info.get("position") or ""
    if pos:
        return pos
    if pid and str(pid).isalpha() and len(str(pid)) <= 3:
        return "DEF"
    return ""


def slots_of(league):
    return [x for x in (league.get("roster_positions") or []) if x not in ("BN", "IR", "TAXI")]


def scored_points(match):
    raw = match.get("custom_points")
    if raw is None:
        raw = match.get("points")
    try:
        return float(raw or 0)
    except (TypeError, ValueError):
        return 0.0


def load_power_snapshot(key, out_dir=None):
    folders = []
    if out_dir:
        folders.append(out_dir)
    folders.append(os.environ.get("FH_OUT_DIR") or ROOT)
    folders.append(ROOT)
    seen = set()
    for folder in folders:
        if folder in seen:
            continue
        seen.add(folder)
        path = os.path.join(folder, "%s-power-data.js" % key)
        if not os.path.exists(path):
            continue
        text = open(path).read()
        mark = "window.POWER[%s]=" % json.dumps(key)
        i = text.find(mark)
        if i < 0:
            continue
        raw = text[i + len(mark):].strip()
        if raw.endswith(";"):
            raw = raw[:-1]
        return json.loads(raw)
    return None


def title_map(power_snap):
    out = {}
    for t in (power_snap or {}).get("teams") or []:
        if t.get("rid") is None:
            continue
        out[int(t["rid"])] = None if t.get("title") is None else float(t["title"])
    return out


def name_map(teams):
    return {t["rid"]: t["name"] for t in teams}


def pair_lookup(pairs):
    out = {}
    for p in pairs or []:
        out[(p["rid_a"], p["rid_b"])] = p
        out[(p["rid_b"], p["rid_a"])] = p
    return out


def h2h_for(pair, rid_a, rid_b):
    if not pair:
        return dict(played=0, wins_a=0, wins_b=0, ties=0, games=[], note="These two teams have not met in the playoffs on record.")
    if pair["rid_a"] == rid_a:
        wins_a, wins_b = pair["wins_a"], pair["wins_b"]
        games = pair.get("games") or []
    else:
        wins_a, wins_b = pair["wins_b"], pair["wins_a"]
        games = []
        for g in pair.get("games") or []:
            games.append(dict(g, pts_a=g["pts_b"], pts_b=g["pts_a"]))
    n = wins_a + wins_b + pair.get("ties", 0)
    if n == 0:
        note = "These two teams have not met in the playoffs on record."
    else:
        note = "Playoff meetings: %d-%d" % (wins_a, wins_b)
        if pair.get("ties"):
            note += "-%d" % pair["ties"]
        note += "."
    return dict(played=n, wins_a=wins_a, wins_b=wins_b, ties=pair.get("ties", 0), games=games, note=note)


def outlook_for(outlook_teams, rid, week):
    for t in outlook_teams or []:
        if t.get("rid") == rid:
            weeks = t.get("weeks") or {}
            val = weeks.get(str(week))
            return dict(week=week, value=val, overall=t.get("overall"))
    return dict(week=week, value=None, overall=None)


def starter_preview(match, players, proj_by_id, scoring, live):
    rows = []
    pts = match.get("players_points") or {}
    for pid in match.get("starters") or []:
        if not pid or pid == "0":
            continue
        pid = str(pid)
        pos = player_pos(pid, players)
        proj = None
        entry = proj_by_id.get(pid)
        if entry:
            proj = round(build.score_stats(scoring, entry.get("stats") or {}, pos or entry.get("player", {}).get("position") or ""), 2)
        got = pts.get(pid)
        try:
            got = None if got is None else round(float(got), 2)
        except (TypeError, ValueError):
            got = None
        rank = proj if proj is not None else (got if got is not None else -1)
        rows.append(dict(pid=pid, name=player_name(pid, players), pos=pos, proj=proj, pts=got, rank=rank))
    rows.sort(key=lambda r: (-(r["rank"] if r["rank"] is not None else -1), r["name"]))
    top = rows[:3]
    for r in top:
        r.pop("rank", None)
    return dict(live=bool(live), starters=top, all_n=len(rows))


def current_round_number(week, pstart, end):
    if week < pstart:
        return None
    if week > end:
        return end - pstart + 1
    return week - pstart + 1


def playoff_field(raw, teams_by_rid):
    field = set()
    for g in raw or []:
        for key in ("t1", "t2", "w", "l"):
            v = g.get(key)
            if v not in (None, ""):
                try:
                    field.add(int(v))
                except (TypeError, ValueError):
                    pass
    return [teams_by_rid[r] for r in field if r in teams_by_rid]


def round_games(raw, rnd):
    games = [g for g in raw or [] if int(g.get("r") or 0) == int(rnd)]
    games.sort(key=lambda g: (0 if not g.get("p") or g.get("p") == 1 else 1, g.get("m") or 0))
    return games


def side_id(game, n, decided):
    src = game.get("t%d_from" % n) or {}
    if "w" in src:
        return decided.get(src["w"])
    if "l" in src:
        winner = decided.get(src["l"])
        if winner is None:
            return None
        prev_sides = None
        return None if prev_sides else None
    v = game.get("t%d" % n)
    if v in (None, ""):
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def known_sides(game, decided, raw_by_m):
    sides = []
    for n in (1, 2):
        src = game.get("t%d_from" % n) or {}
        if "w" in src:
            if src["w"] not in decided:
                return None
            sides.append(decided[src["w"]])
        elif "l" in src:
            prev = raw_by_m.get(src["l"])
            winner = decided.get(src["l"])
            if not prev or winner is None:
                return None
            a = known_sides(prev, decided, raw_by_m)
            if not a:
                t1, t2 = prev.get("t1"), prev.get("t2")
                if t1 in (None, "") or t2 in (None, ""):
                    return None
                a = (int(t1), int(t2))
            sides.append(a[0] if winner == a[1] else a[1])
        elif game.get("t%d" % n) not in (None, ""):
            sides.append(int(game["t%d" % n]))
        else:
            return None
    return sides[0], sides[1]


def matchup_points_map(matchups):
    pts = {}
    for m in matchups or []:
        rid = m.get("roster_id")
        if rid is None:
            continue
        try:
            pts[int(rid)] = scored_points(m)
        except (TypeError, ValueError):
            continue
    return pts


def winner_from_scores(sides, pts):
    """Higher final score wins. A tie or a missing score stays undecided."""
    if not sides or not pts:
        return None
    a, b = sides
    if a not in pts or b not in pts:
        return None
    if pts[a] > pts[b]:
        return a
    if pts[b] > pts[a]:
        return b
    return None


def decided_winners(raw, matchups_by_week, pstart, week_is_final):
    """Winners-bracket results, preferring Sleeper's recorded winner.

    When Sleeper has not filled `w` yet, a finished NFL week can still name the
    winner from that week's final scores. Later-round sides, including placement
    games fed by losers, then resolve from those results.
    """
    decided = {}
    raw_by_m = {g["m"]: g for g in raw or []}
    games = sorted(raw or [], key=lambda g: (int(g.get("r") or 0), int(g.get("m") or 0)))
    for g in games:
        recorded = None
        if g.get("w") not in (None, ""):
            try:
                recorded = int(g["w"])
            except (TypeError, ValueError):
                recorded = None
        if recorded is not None:
            decided[g["m"]] = recorded
            continue
        week = int(pstart) + int(g.get("r") or 1) - 1
        if not week_is_final(week):
            continue
        sides = known_sides(g, decided, raw_by_m)
        winner = winner_from_scores(sides, matchup_points_map((matchups_by_week or {}).get(week)))
        if winner is not None:
            decided[g["m"]] = winner
    return decided


def week_flag(fn, season, week, default=False):
    try:
        return bool(fn(season, week))
    except Exception:  # noqa: BLE001
        return default


def compute_title_stakes(lg, L, teams, shared, power_snap, raw, pstart, end, week):
    """Win/loss championship odds from the existing power simulation."""
    if not power_snap or not raw:
        return None
    PWR.set_cal(lg["key"])
    season = str(L.get("season") or shared["season"])
    slots = slots_of(L)
    scoring = L.get("scoring_settings") or {}

    def fpts(stats):
        return sum(scoring[k] * v for k, v in (stats or {}).items()
                   if k in scoring and scoring[k] and isinstance(v, (int, float)) and not isinstance(v, bool))

    P = shared["players"]
    rosters = S.get_json(S.SLEEPER + "/v1/league/%s/rosters" % lg["id"])
    users = {u["user_id"]: u for u in (S.get_json(S.SLEEPER + "/v1/league/%s/users" % lg["id"]) or [])}
    team = {}
    for r in rosters or []:
        u = users.get(r.get("owner_id")) or {}
        team[r["roster_id"]] = dict(
            rid=r["roster_id"],
            name=((u.get("metadata") or {}).get("team_name") or u.get("display_name") or "Team %s" % r["roster_id"]).strip(),
            players=sorted(set((r.get("players") or []) + (r.get("reserve") or []))),
        )
    rids = sorted(team)
    snap_teams = {int(t["rid"]): t for t in power_snap.get("teams") or []}
    order = sorted(rids, key=lambda r: (
        -((snap_teams.get(r) or {}).get("w", 0) + 0.5 * (snap_teams.get(r) or {}).get("t", 0)),
        -((snap_teams.get(r) or {}).get("pf", 0)),
        r,
    ))
    nplay = int((L.get("settings") or {}).get("playoff_teams") or power_snap.get("nplay") or 6)
    BR, _nbye = PWR.bracket(lg["id"], order, nplay)
    seeds = order[:nplay]
    played = int(power_snap.get("last") or (pstart - 1))
    sd = float(power_snap.get("sd") or 20)
    sims = int(power_snap.get("sims") or 10000)
    lg_ppg = 0.0
    ppgs = [float(t.get("ppg") or 0) for t in power_snap.get("teams") or [] if t.get("ppg") is not None]
    if ppgs:
        lg_ppg = sum(ppgs) / len(ppgs)
    live_week = week if pstart <= week <= end else None
    LT = PC.long_term(lg["key"])
    look = PWR.postseason_outlook(season, lg["key"], max(played, (live_week or pstart) - 1),
                                  live_week or min(week, end), pstart, end, slots, fpts, team, rids, P,
                                  shared["schedule"], LT, sd, lg_ppg, live_week)
    TK = PWR.tau_k(played, sd) if sd > 0 else (PWR.TAU0 if PWR.TAU0 > 0 else 0.0)
    decided = PWR.decided_bracket_games(
        raw,
        {w: S.get_json(S.SLEEPER + "/v1/league/%s/matchups/%s" % (lg["id"], w)) or [] for w in range(pstart, end + 1)},
        pstart, shared["schedule"], season, P, (live_week - 1) if live_week else end, current_week=live_week,
    )
    path_ids = {x["m"] for x in PWR.title_path(raw)}
    rnd = current_round_number(week, pstart, end)
    games = []
    raw_by_m = {g["m"]: g for g in raw}
    for g in round_games(raw, rnd or 1):
        sides = PWR.match_sides(g, decided) or known_sides(g, decided, raw_by_m)
        row = dict(m=g["m"], title_path=g["m"] in path_ids, decided=g["m"] in decided)
        if not sides:
            games.append(row)
            continue
        a, b = sides
        row.update(a=a, b=b)
        if g["m"] in path_ids and g["m"] not in decided:
            d_a = dict(decided)
            d_a[g["m"]] = a
            d_b = dict(decided)
            d_b[g["m"]] = b
            seed = 1800 + int(week) * 10 + int(g["m"])
            ra = PWR.bracket_rates_known(BR, raw, seeds, look["mu"], pstart, sims, seed, look["inj"], look["k"], look["sd"], TK,
                                         live=look["live"], decided=d_a)
            rb = PWR.bracket_rates_known(BR, raw, seeds, look["mu"], pstart, sims, seed + 1, look["inj"], look["k"], look["sd"], TK,
                                         live=look["live"], decided=d_b)
            lost_a = set()
            lost_b = set()
            for mid, winner in d_a.items():
                game = next((x for x in PWR.title_path(raw) if x["m"] == mid), None)
                sides_now = PWR.match_sides(game, d_a) if game else None
                if sides_now:
                    lost_a.add(sides_now[0] if winner == sides_now[1] else sides_now[1])
            for mid, winner in d_b.items():
                game = next((x for x in PWR.title_path(raw) if x["m"] == mid), None)
                sides_now = PWR.match_sides(game, d_b) if game else None
                if sides_now:
                    lost_b.add(sides_now[0] if winner == sides_now[1] else sides_now[1])
            alive_a = {r for r in seeds if r not in lost_a}
            alive_b = {r for r in seeds if r not in lost_b}
            ta = PWR.fill_title(rids, ra["title"], alive_a)
            tb = PWR.fill_title(rids, rb["title"], alive_b)
            row["if_a_wins"] = {str(a): ta.get(a, 0.0), str(b): ta.get(b, 0.0)}
            row["if_b_wins"] = {str(a): tb.get(a, 0.0), str(b): tb.get(b, 0.0)}
        games.append(row)
    return dict(
        week=week,
        round=rnd,
        sims=sims,
        note=("Championship odds if that team is assigned the win or the loss, from the same "
              "simulation as the championship percentages. Other remaining games stay as the model draws them."),
        games=games,
    )


def build_preview(lg, L, teams, shared, history_pairs, outlook_teams, power_snap, stakes):
    pstart = int((L.get("settings") or {}).get("playoff_week_start") or 15)
    week_now = int(shared["week"])
    raw = S.get_json(S.SLEEPER + "/v1/league/%s/winners_bracket" % lg["id"]) or []
    end = pstart + max((int(g.get("r") or 1) for g in raw), default=1) - 1
    teams_by_rid = {t["rid"]: t for t in teams}
    names = name_map(teams)
    titles = title_map(power_snap)
    scoring = L.get("scoring_settings") or {}
    players = shared["players"]
    rnd = current_round_number(week_now, pstart, end)
    started = week_now >= pstart and bool(raw)
    champ = next((g for g in raw if g.get("p") == 1 and g.get("w")), None)
    preview = dict(
        started=started,
        week=week_now if started else None,
        round=rnd,
        pstart=pstart,
        end=end,
        live=False,
        complete=bool(champ),
        games=[],
        byes=[],
        unset=[],
        note="",
        odds_note="Championship odds are the same percentages as Power Rankings.",
    )
    if not raw:
        preview["note"] = "The playoff bracket is not posted yet, so this round has no matchups to preview."
        return preview
    if week_now < pstart:
        preview["note"] = "The playoffs have not started. Round 1 begins in Week %d." % pstart
        preview["round"] = 1
        return preview
    if champ:
        winner = int(champ["w"])
        preview["note"] = "The championship is decided. %s won the title." % names.get(winner, "The winner")
        preview["complete"] = True
    play_week = min(max(week_now, pstart), end)
    season = str(L.get("season") or shared["season"])
    week_done = week_flag(S.week_final, season, play_week)
    week_open = week_flag(S.week_started, season, play_week)
    preview["live"] = week_open and not week_done and not champ
    preview["week"] = play_week
    matchups_by_week = {}
    for w in range(pstart, play_week + 1):
        matchups_by_week[w] = S.get_json(S.SLEEPER + "/v1/league/%s/matchups/%s" % (lg["id"], w)) or []
    matchups = matchups_by_week.get(play_week) or []
    by_rid = {m.get("roster_id"): m for m in matchups}
    proj_by_id = {}
    try:
        for e in S.sleeper_projections(season, play_week, "regular"):
            if e.get("player_id"):
                proj_by_id[str(e["player_id"])] = e
    except Exception as e:  # noqa: BLE001
        S.log("WARNING: playoff preview projections unavailable (%s)" % e)
    final_cache = {}

    def week_is_final(week):
        if week not in final_cache:
            final_cache[week] = week_flag(S.week_final, season, week)
        return final_cache[week]

    decided = decided_winners(raw, matchups_by_week, pstart, week_is_final)
    raw_by_m = {g["m"]: g for g in raw}
    stake_by_m = {g["m"]: g for g in (stakes or {}).get("games") or []}
    pairs = pair_lookup(history_pairs)
    playing = set()
    for g in round_games(raw, rnd):
        sides = known_sides(g, decided, raw_by_m)
        label = "Championship" if g.get("p") == 1 else ("3rd place" if g.get("p") == 3 else ("5th place" if g.get("p") == 5 else "Round %s" % rnd))
        if not sides:
            preview["unset"].append(dict(m=g["m"], round=label, note="This matchup is not set yet."))
            continue
        a, b = sides
        playing.update((a, b))
        ma, mb = by_rid.get(a) or {}, by_rid.get(b) or {}
        stake = stake_by_m.get(g["m"]) or {}
        winner = decided.get(g["m"])
        game = dict(
            m=g["m"],
            round=label,
            week=play_week,
            live=preview["live"] and winner is None,
            decided=winner is not None,
            winner=winner,
            title_path=not g.get("p") or g.get("p") == 1,
            a=dict(
                rid=a, name=names.get(a, "Team %s" % a),
                pts=round(scored_points(ma), 2) if ma else None,
                title=titles.get(a),
                outlook=outlook_for(outlook_teams, a, play_week),
                starters=starter_preview(ma, players, proj_by_id, scoring, preview["live"]),
            ),
            b=dict(
                rid=b, name=names.get(b, "Team %s" % b),
                pts=round(scored_points(mb), 2) if mb else None,
                title=titles.get(b),
                outlook=outlook_for(outlook_teams, b, play_week),
                starters=starter_preview(mb, players, proj_by_id, scoring, preview["live"]),
            ),
            h2h=h2h_for(pairs.get((a, b)), a, b),
        )
        if stake.get("if_a_wins") and stake.get("if_b_wins"):
            game["stake"] = dict(
                a_win=stake["if_a_wins"].get(str(a)),
                a_loss=stake["if_b_wins"].get(str(a)),
                b_win=stake["if_b_wins"].get(str(b)),
                b_loss=stake["if_a_wins"].get(str(b)),
                note=(stakes or {}).get("note"),
            )
        elif game["title_path"] and not game["decided"]:
            game["stake"] = dict(note="Win and loss championship odds are not in this snapshot.")
        elif not game["title_path"]:
            game["stake"] = dict(note="This placement game does not change championship odds.")
        preview["games"].append(game)
    field = playoff_field(raw, teams_by_rid)
    # Round 1 byes: playoff teams not in a current-round game.
    if rnd == 1:
        for t in field:
            if t["rid"] not in playing:
                preview["byes"].append(dict(
                    rid=t["rid"], name=t["name"], title=titles.get(t["rid"]),
                    outlook=outlook_for(outlook_teams, t["rid"], play_week),
                ))
        preview["byes"].sort(key=lambda x: (-(x["title"] or 0), x["name"].lower()))
    if not preview["games"] and not preview["unset"] and not preview["note"]:
        preview["note"] = "No playoff games are posted for this round yet."
    elif preview["live"] and not preview["note"]:
        preview["note"] = "Week %d is under way. Scores are points so far." % play_week
    elif not preview["note"]:
        preview["note"] = "Playoff round %s, Week %d." % (rnd, play_week)
    return preview


def season_player_games(league, players, current_by_uid, include_week=None):
    """Starter scores from winners-bracket games. Missing player points are reported, not guessed."""
    lid = league["league_id"]
    pstart = int((league.get("settings") or {}).get("playoff_week_start") or 15)
    raw = S.get_json(S.SLEEPER + "/v1/league/%s/winners_bracket" % lid) or []
    rosters = S.get_json(S.SLEEPER + "/v1/league/%s/rosters" % lid) or []
    users = {u.get("user_id"): u for u in (S.get_json(S.SLEEPER + "/v1/league/%s/users" % lid) or []) if u.get("user_id")}
    rid_uid = {r["roster_id"]: str(r.get("owner_id") or "") for r in rosters}
    rid_name = {}
    for r in rosters:
        user = users.get(r.get("owner_id")) or {}
        rid_name[r["roster_id"]] = ((user.get("metadata") or {}).get("team_name") or user.get("display_name")
                                    or "Team %s" % r["roster_id"]).strip()
    weeks = {}
    rows, missing = [], []
    season = str(league.get("season") or "")
    for g in raw:
        t1, t2 = g.get("t1"), g.get("t2")
        if not t1 or not t2:
            continue
        if include_week is not None and (pstart + int(g.get("r") or 1) - 1) != include_week:
            continue
        if g.get("w") in (None, "") and include_week is None:
            continue
        week = pstart + int(g.get("r") or 1) - 1
        if week not in weeks:
            weeks[week] = S.get_json(S.SLEEPER + "/v1/league/%s/matchups/%s" % (lid, week)) or []
        by_rid = {m.get("roster_id"): m for m in weeks[week]}
        rnd = "Championship" if g.get("p") == 1 else ("3rd place" if g.get("p") == 3 else ("5th place" if g.get("p") == 5 else "Round %s" % (g.get("r") or 1)))
        for rid in (t1, t2):
            m = by_rid.get(rid) or {}
            pp = m.get("players_points")
            starters = [str(p) for p in (m.get("starters") or []) if p and p != "0"]
            if not pp or not starters:
                missing.append(dict(season=season, week=week, rid=rid))
                continue
            uid = rid_uid.get(rid) or ""
            cur = current_by_uid.get(uid)
            team = cur["name"] if cur else (rid_name.get(rid) or "Team %s" % rid)
            for pid in starters:
                if pid not in pp and str(pid) not in pp:
                    continue
                try:
                    pts = float(pp.get(pid, pp.get(str(pid))) or 0)
                except (TypeError, ValueError):
                    continue
                rows.append(dict(
                    season=season, week=week, round=rnd, pid=str(pid),
                    name=player_name(pid, players), pos=player_pos(pid, players),
                    pts=round(pts, 2), team=team, uid=uid, rid=rid,
                    champ_game=g.get("p") == 1,
                ))
    return rows, missing


def title_runs(league, players, current_by_uid):
    lid = league["league_id"]
    raw = S.get_json(S.SLEEPER + "/v1/league/%s/winners_bracket" % lid) or []
    champ_game = next((g for g in raw if g.get("p") == 1 and g.get("w")), None)
    if not champ_game:
        return None, []
    champ_rid = int(champ_game["w"])
    pstart = int((league.get("settings") or {}).get("playoff_week_start") or 15)
    path = []
    need = [champ_game["m"]]
    by = {g["m"]: g for g in raw}
    seen = set()
    while need:
        mid = need.pop()
        if mid in seen or mid not in by:
            continue
        seen.add(mid)
        g = by[mid]
        path.append(g)
        for n in (1, 2):
            src = g.get("t%d_from" % n) or {}
            if "w" in src:
                need.append(src["w"])
    rosters = S.get_json(S.SLEEPER + "/v1/league/%s/rosters" % lid) or []
    users = {u.get("user_id"): u for u in (S.get_json(S.SLEEPER + "/v1/league/%s/users" % lid) or []) if u.get("user_id")}
    rid_uid = {r["roster_id"]: str(r.get("owner_id") or "") for r in rosters}
    uid = rid_uid.get(champ_rid) or ""
    cur = current_by_uid.get(uid)
    team = cur["name"] if cur else "Champion"
    totals = {}
    missing = []
    season = str(league.get("season") or "")
    weeks = {}
    games_played = 0
    for g in path:
        if g.get("w") in (None, "") or int(g["w"]) != champ_rid:
            continue
        week = pstart + int(g.get("r") or 1) - 1
        if week not in weeks:
            weeks[week] = S.get_json(S.SLEEPER + "/v1/league/%s/matchups/%s" % (lid, week)) or []
        m = next((x for x in weeks[week] if x.get("roster_id") == champ_rid), None) or {}
        pp = m.get("players_points") or {}
        starters = [str(p) for p in (m.get("starters") or []) if p and p != "0"]
        if not pp or not starters:
            missing.append(dict(season=season, week=week))
            continue
        games_played += 1
        for pid in starters:
            try:
                pts = float(pp.get(pid, pp.get(str(pid))) or 0)
            except (TypeError, ValueError):
                continue
            slot = totals.setdefault(pid, dict(pid=pid, name=player_name(pid, players), pos=player_pos(pid, players), pts=0.0, games=0))
            slot["pts"] += pts
            slot["games"] += 1
    leaders = sorted(totals.values(), key=lambda x: (-x["pts"], x["name"]))[:5]
    for row in leaders:
        row["pts"] = round(row["pts"], 2)
    return dict(season=season, team=team, games=games_played, leaders=leaders, missing=bool(missing)), missing


def build_stars(L, shared, current_by_uid, previous):
    players = shared["players"]
    all_rows, missing = [], []
    runs = []
    seasons_used = []
    for league in previous:
        season = str(league.get("season") or "")
        try:
            rows, miss = season_player_games(league, players, current_by_uid)
            run, run_miss = title_runs(league, players, current_by_uid)
        except Exception as e:  # noqa: BLE001
            S.log("WARNING: playoff stars for %s failed (%s)" % (season, e))
            missing.append(dict(season=season, week=None, reason="season could not be loaded"))
            continue
        seasons_used.append(season)
        all_rows.extend(rows)
        missing.extend(miss)
        missing.extend(run_miss)
        if run:
            runs.append(run)
    # This year's completed playoff weeks only.
    season_now = str(L.get("season") or shared["season"])
    pstart = int((L.get("settings") or {}).get("playoff_week_start") or 15)
    week_now = int(shared["week"])
    for w in range(pstart, min(week_now, pstart + 3)):
        try:
            done = S.week_final(season_now, w)
        except Exception:  # noqa: BLE001
            done = False
        if not done:
            continue
        rows, miss = season_player_games(L, players, current_by_uid, include_week=w)
        all_rows.extend(rows)
        missing.extend(miss)
    top = sorted(all_rows, key=lambda r: (-r["pts"], r["season"], r["week"], r["name"]))[:12]
    missing_seasons = sorted({m["season"] for m in missing if m.get("season")})
    if not previous and not top:
        note = "This league is in its first season, so there are no past playoff player scores yet."
    elif missing_seasons:
        note = ("Biggest starter scores in completed playoff games, from Sleeper player points. "
                "Player-level points were missing for some games in %s, and those games are left out."
                % ", ".join(missing_seasons))
    elif not top:
        note = "Sleeper did not provide player-level points for these playoff games, so no player scores are listed."
    else:
        span = seasons_used[0] if len(seasons_used) == 1 else ("%s–%s" % (seasons_used[-1], seasons_used[0]) if seasons_used else "")
        note = "Biggest starter scores in completed playoff games"
        if span:
            note += " from %s" % span
        note += ", using Sleeper player points. Names are the current team names when that manager is still in the league."
    return dict(
        games=top,
        title_runs=runs,
        missing_seasons=missing_seasons,
        empty=not top and not runs,
        note=note,
    )


def one_gap(slots, match, players):
    def pos_of(pid):
        return player_pos(pid, players)
    got = PC.bench_gap(slots, PWR.lineup, [match], pos_of)
    rid = match.get("roster_id")
    return got.get(rid) or dict(left=0.0, opt=0.0, actual=0.0, gap=0.0)


def build_blunders(L, teams, shared, previous, current_by_uid):
    players = shared["players"]
    names = name_map(teams)
    past = []
    missing = []
    current_rows = []
    season_now = str(L.get("season") or shared["season"])
    pstart = int((L.get("settings") or {}).get("playoff_week_start") or 15)
    week_now = int(shared["week"])

    def consider_season(league, completed_only, label_live=False):
        lid = league["league_id"]
        slots = slots_of(league)
        p0 = int((league.get("settings") or {}).get("playoff_week_start") or 15)
        raw = S.get_json(S.SLEEPER + "/v1/league/%s/winners_bracket" % lid) or []
        rosters = S.get_json(S.SLEEPER + "/v1/league/%s/rosters" % lid) or []
        users = {u.get("user_id"): u for u in (S.get_json(S.SLEEPER + "/v1/league/%s/users" % lid) or []) if u.get("user_id")}
        rid_uid = {r["roster_id"]: str(r.get("owner_id") or "") for r in rosters}
        rid_name = {}
        for r in rosters:
            user = users.get(r.get("owner_id")) or {}
            rid_name[r["roster_id"]] = ((user.get("metadata") or {}).get("team_name") or user.get("display_name")
                                        or "Team %s" % r["roster_id"]).strip()
        season = str(league.get("season") or "")
        weeks = {}
        matchups_by_week = {}
        final_cache = {}
        started_cache = {}

        def week_is_final(week):
            if week not in final_cache:
                final_cache[week] = week_flag(S.week_final, season, week)
            return final_cache[week]

        def week_has_started(week):
            if week not in started_cache:
                started_cache[week] = week_flag(S.week_started, season, week)
            return started_cache[week]

        for g in raw:
            week = p0 + int(g.get("r") or 1) - 1
            if week not in matchups_by_week:
                matchups_by_week[week] = S.get_json(S.SLEEPER + "/v1/league/%s/matchups/%s" % (lid, week)) or []
        decided_map = decided_winners(raw, matchups_by_week, p0, week_is_final)
        out_past, out_cur, miss = [], [], []
        for g in raw:
            t1, t2 = g.get("t1"), g.get("t2")
            if not t1 or not t2:
                continue
            week = p0 + int(g.get("r") or 1) - 1
            if week not in weeks:
                weeks[week] = matchups_by_week.get(week) or []
            by_rid = {m.get("roster_id"): m for m in weeks[week]}
            ma, mb = by_rid.get(t1), by_rid.get(t2)
            if not ma or not mb:
                continue
            rnd = "Championship" if g.get("p") == 1 else ("3rd place" if g.get("p") == 3 else ("5th place" if g.get("p") == 5 else "Round %s" % (g.get("r") or 1)))
            recorded = g.get("w") not in (None, "")
            decided = recorded or g.get("m") in decided_map
            live = label_live and week_has_started(week) and not week_is_final(week) and not decided
            if completed_only and not decided:
                # still record current bench points below
                pass
            for rid, opp, mine, theirs in ((t1, t2, ma, mb), (t2, t1, mb, ma)):
                if not (mine.get("players_points") and mine.get("starters") is not None):
                    miss.append(dict(season=season, week=week))
                    continue
                gap = one_gap(slots, mine, players)
                uid = rid_uid.get(rid) or ""
                cur = current_by_uid.get(uid)
                team = cur["name"] if cur else (rid_name.get(rid) or names.get(rid) or "Team %s" % rid)
                opp_uid = rid_uid.get(opp) or ""
                opp_cur = current_by_uid.get(opp_uid)
                opp_name = opp_cur["name"] if opp_cur else (rid_name.get(opp) or "Team %s" % opp)
                actual = scored_points(mine)
                opp_pts = scored_points(theirs)
                row = dict(
                    season=season, week=week, round=rnd, team=team, opp=opp_name,
                    actual=round(actual, 2), opp_pts=round(opp_pts, 2),
                    opt=round(gap["opt"], 2), left=round(gap["left"], 2), gap=round(gap["gap"], 2),
                    live=live,
                )
                if live or not decided:
                    out_cur.append(row)
                else:
                    lost = actual < opp_pts
                    flipped = lost and gap["opt"] > opp_pts
                    row["flipped"] = flipped
                    if flipped:
                        out_past.append(row)
                    if season == season_now:
                        out_cur.append(row)
        return out_past, out_cur, miss

    for league in previous:
        try:
            got_past, _got_cur, miss = consider_season(league, True, False)
        except Exception as e:  # noqa: BLE001
            S.log("WARNING: playoff bench blunders for %s failed (%s)" % (league.get("season"), e))
            missing.append(dict(season=str(league.get("season") or ""), week=None))
            continue
        past.extend(got_past)
        missing.extend(miss)

    playoffs_started = week_now >= pstart
    this_year_played = False
    if playoffs_started:
        try:
            _p, cur_rows, miss = consider_season(L, False, True)
            current_rows.extend(cur_rows)
            missing.extend(miss)
            this_year_played = bool(cur_rows)
            past.extend([r for r in _p])
        except Exception as e:  # noqa: BLE001
            S.log("WARNING: this year's playoff bench rows failed (%s)" % e)
    if not playoffs_started or not this_year_played:
        # Just-finished week, labeled clearly.
        last_week = pstart - 1 if not playoffs_started else max(pstart, week_now - 1)
        try:
            rows = S.get_json(S.SLEEPER + "/v1/league/%s/matchups/%s" % (L["league_id"], last_week)) or []
            slots = slots_of(L)
            by_mid = {}
            for m in rows:
                if m.get("matchup_id") is None:
                    continue
                by_mid.setdefault(m["matchup_id"], []).append(m)
            for pair in by_mid.values():
                if len(pair) != 2:
                    continue
                for mine, theirs in ((pair[0], pair[1]), (pair[1], pair[0])):
                    if not mine.get("players_points"):
                        missing.append(dict(season=season_now, week=last_week))
                        continue
                    gap = one_gap(slots, mine, players)
                    rid = mine.get("roster_id")
                    opp = theirs.get("roster_id")
                    current_rows.append(dict(
                        season=season_now, week=last_week,
                        round="Regular season" if last_week < pstart else "Playoffs",
                        team=names.get(rid, "Team %s" % rid),
                        opp=names.get(opp, "Team %s" % opp),
                        actual=round(scored_points(mine), 2),
                        opp_pts=round(scored_points(theirs), 2),
                        opt=round(gap["opt"], 2), left=round(gap["left"], 2), gap=round(gap["gap"], 2),
                        live=False,
                        fallback=True,
                    ))
        except Exception as e:  # noqa: BLE001
            S.log("WARNING: fallback bench week failed (%s)" % e)

    past.sort(key=lambda r: (-r["gap"], r["season"], r["week"]))
    current_rows.sort(key=lambda r: (-r["gap"], r["team"].lower()))
    missing_seasons = sorted({m["season"] for m in missing if m.get("season")})
    if playoffs_started and this_year_played:
        live_weeks = sorted({r["week"] for r in current_rows if r.get("live")})
        note_cur = "Points left on the bench in %s playoff games" % season_now
        if live_weeks:
            note_cur += ", Week %d still in progress" % live_weeks[-1]
        note_cur += ". Best lineup uses this league's slots and flex rules."
    elif current_rows:
        wk = current_rows[0]["week"]
        note_cur = ("This year's playoffs have not produced finished games yet, so the bench table is the just-finished Week %d games. "
                    "Best lineup uses this league's slots and flex rules." % wk)
    else:
        note_cur = "No bench lineup data is available for the latest week."
    if not previous:
        note_past = "This league is in its first season, so there are no past playoff bench blunders yet."
    elif missing_seasons:
        note_past = ("Playoff games a team would have won with its best legal lineup. "
                     "Player-level points were missing for some games in %s, and those games are left out."
                     % ", ".join(missing_seasons))
    else:
        note_past = ("Playoff games a team lost, but would have won with its best legal lineup that week. "
                     "The opponent's actual score is the bar. Slots and flex rules are that season's league settings.")
    return dict(
        past=past[:20],
        current=current_rows,
        missing_seasons=missing_seasons,
        note_past=note_past,
        note_current=note_cur,
        playoffs_started=playoffs_started,
    )


def build_features(lg, L, teams, shared, history, outlook, previous):
    current_by_uid = {t["uid"]: t for t in teams}
    power_snap = load_power_snapshot(lg["key"])
    pstart = int((L.get("settings") or {}).get("playoff_week_start") or 15)
    raw = S.get_json(S.SLEEPER + "/v1/league/%s/winners_bracket" % lg["id"]) or []
    end = pstart + max((int(g.get("r") or 1) for g in raw), default=1) - 1
    stakes = None
    week_now = int(shared["week"])
    if power_snap and raw and week_now >= pstart:
        try:
            stakes = compute_title_stakes(lg, L, teams, shared, power_snap, raw, pstart, end, min(week_now, end))
        except Exception as e:  # noqa: BLE001
            S.log("WARNING: playoff title stakes for %s failed (%s)" % (lg["key"], e))
            stakes = None
    preview = build_preview(lg, L, teams, shared, history.get("pairs") or [], outlook.get("teams") or [], power_snap, stakes)
    stars = build_stars(L, shared, current_by_uid, previous)
    blunders = build_blunders(L, teams, shared, previous, current_by_uid)
    odds = []
    titles = title_map(power_snap)
    for t in teams:
        if titles.get(t["rid"]):
            odds.append(dict(rid=t["rid"], name=t["name"], title=titles.get(t["rid"])))
    odds.sort(key=lambda x: (-(x["title"] or 0), x["name"].lower()))
    return dict(preview=preview, stars=stars, blunders=blunders, odds=odds, stakes=stakes)
