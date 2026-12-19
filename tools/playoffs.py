"""Public playoff snapshots: head-to-head playoff history and team playoff SOS.

Writes <key>-playoff-data.js (window.PLAYOFFS[key]). Stdlib only. Does not read
the weekly-report password and does not change the power-rankings odds model.

History walks previous_league_id and keeps winners-bracket games only. Managers
are matched by Sleeper user id; names are the current team names.

Playoff SOS reuses the weekly-report definition: Weeks 15-17 opponent fantasy
points allowed to that position, divided by the league average. Above 1.00 is
easier. The team number averages the current starters.

Usage: python tools/playoffs.py [--league best|zbt|oops|spacex|all]
"""
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build  # noqa: E402
import leagues as LG  # noqa: E402
import playoff_features as PF  # noqa: E402
import sources as S  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.environ.get("FH_CACHE_DIR") or os.path.join(ROOT, ".cache")
PLAYOFF_WEEKS = build.PLAYOFF_WEEKS
SOS_POS = build.SOS_POS


def get(path):
    return S.get_json(S.SLEEPER + path)


def team_name(user, roster_id):
    user = user or {}
    return ((user.get("metadata") or {}).get("team_name") or user.get("display_name")
            or "Team %s" % roster_id).strip()


def current_teams(rosters, users):
    by_user = {u.get("user_id"): u for u in users or [] if u.get("user_id")}
    teams = []
    for r in rosters or []:
        uid = r.get("owner_id")
        if not uid:
            continue
        teams.append(dict(
            rid=r["roster_id"],
            uid=str(uid),
            name=team_name(by_user.get(uid), r["roster_id"]),
            starters=[p for p in (r.get("starters") or []) if p and p != "0"],
            players=[p for p in (r.get("players") or []) if p and p != "0"],
        ))
    teams.sort(key=lambda t: t["name"].lower())
    return teams


def previous_chain(league):
    """Completed earlier seasons, newest first. Stops at a missing or broken link."""
    out, seen = [], set()
    lid = str((league or {}).get("previous_league_id") or "")
    hops = 0
    while lid and lid != "0" and lid not in seen and hops < 12:
        seen.add(lid)
        hops += 1
        prev = get("/v1/league/%s" % lid)
        if not isinstance(prev, dict) or not prev.get("league_id"):
            break
        out.append(prev)
        lid = str(prev.get("previous_league_id") or "")
    return out


def round_label(game):
    place = game.get("p")
    if place == 1:
        return "Championship"
    if place == 3:
        return "3rd place"
    if place == 5:
        return "5th place"
    rnd = game.get("r")
    if rnd:
        return "Round %s" % rnd
    return "Playoff"


def matchup_points(matchups, rid_a, rid_b):
    by_id = {}
    for m in matchups or []:
        mid = m.get("matchup_id")
        if mid is None:
            continue
        by_id.setdefault(mid, []).append(m)
    for pair in by_id.values():
        ids = {m.get("roster_id") for m in pair}
        if rid_a in ids and rid_b in ids and len(pair) == 2:
            pts = {}
            for m in pair:
                raw = m.get("custom_points")
                if raw is None:
                    raw = m.get("points")
                pts[m["roster_id"]] = float(raw or 0)
            return pts[rid_a], pts[rid_b]
    return None


def season_playoff_games(league, current_uids):
    """Winners-bracket games from one earlier season, keyed by current user ids."""
    lid = league["league_id"]
    pstart = int((league.get("settings") or {}).get("playoff_week_start") or 15)
    bracket = get("/v1/league/%s/winners_bracket" % lid) or []
    rosters = get("/v1/league/%s/rosters" % lid) or []
    rid_uid = {r["roster_id"]: str(r.get("owner_id") or "") for r in rosters}
    weeks = {}
    games = []
    for g in bracket:
        t1, t2 = g.get("t1"), g.get("t2")
        if not t1 or not t2:
            continue
        uid1, uid2 = rid_uid.get(t1), rid_uid.get(t2)
        if not uid1 or not uid2:
            continue
        if uid1 not in current_uids or uid2 not in current_uids:
            continue
        rnd = int(g.get("r") or 1)
        week = pstart + rnd - 1
        if week not in weeks:
            weeks[week] = get("/v1/league/%s/matchups/%s" % (lid, week)) or []
        scored = matchup_points(weeks[week], t1, t2)
        if not scored:
            continue
        p1, p2 = scored
        if p1 == 0 and p2 == 0:
            continue
        games.append(dict(
            season=str(league.get("season") or ""),
            week=week,
            round=round_label(g),
            uid_a=uid1,
            uid_b=uid2,
            pts_a=round(p1, 2),
            pts_b=round(p2, 2),
        ))
    return games


def pair_history(teams, games):
    """Pair records among current managers. Empty when nobody still in the league has met."""
    by_uid = {t["uid"]: t for t in teams}
    pairs = {}
    for g in games:
        a, b = g["uid_a"], g["uid_b"]
        if a not in by_uid or b not in by_uid or a == b:
            continue
        left, right = (a, b) if a < b else (b, a)
        slot = pairs.setdefault((left, right), dict(uid_a=left, uid_b=right, wins_a=0, wins_b=0, ties=0, games=[]))
        if left == a:
            pa, pb = g["pts_a"], g["pts_b"]
        else:
            pa, pb = g["pts_b"], g["pts_a"]
        if pa > pb:
            slot["wins_a"] += 1
            winner = left
        elif pb > pa:
            slot["wins_b"] += 1
            winner = right
        else:
            slot["ties"] += 1
            winner = None
        slot["games"].append(dict(
            season=g["season"], week=g["week"], round=g["round"],
            pts_a=pa, pts_b=pb, winner=winner,
        ))
    rows = []
    for slot in pairs.values():
        slot["games"].sort(key=lambda x: (x["season"], x["week"], x["round"]))
        slot["name_a"] = by_uid[slot["uid_a"]]["name"]
        slot["name_b"] = by_uid[slot["uid_b"]]["name"]
        slot["rid_a"] = by_uid[slot["uid_a"]]["rid"]
        slot["rid_b"] = by_uid[slot["uid_b"]]["rid"]
        rows.append(slot)
    rows.sort(key=lambda x: (-(x["wins_a"] + x["wins_b"] + x["ties"]), x["name_a"].lower(), x["name_b"].lower()))
    return rows


def season_standings(league):
    """Regular-season order, best first. Seeds come from wins, then points for."""
    lid = league["league_id"]
    pstart = int((league.get("settings") or {}).get("playoff_week_start") or 15)
    rosters = get("/v1/league/%s/rosters" % lid) or []
    rec = {r["roster_id"]: [0.0, 0.0] for r in rosters}
    for week in range(1, pstart):
        rows = get("/v1/league/%s/matchups/%s" % (lid, week)) or []
        by = {}
        for m in rows:
            if m.get("matchup_id") is None:
                continue
            by.setdefault(m["matchup_id"], []).append(m)
        for pair in by.values():
            if len(pair) != 2:
                continue
            a, b = pair
            pa = float(a.get("custom_points") if a.get("custom_points") is not None else (a.get("points") or 0))
            pb = float(b.get("custom_points") if b.get("custom_points") is not None else (b.get("points") or 0))
            rec[a["roster_id"]][1] += pa
            rec[b["roster_id"]][1] += pb
            if pa > pb:
                rec[a["roster_id"]][0] += 1
            elif pb > pa:
                rec[b["roster_id"]][0] += 1
            else:
                rec[a["roster_id"]][0] += 0.5
                rec[b["roster_id"]][0] += 0.5
    order = sorted(rec, key=lambda r: (-rec[r][0], -rec[r][1], r))
    return {r: i + 1 for i, r in enumerate(order)}


def manager_label(uid, season_name, current_by_uid):
    """Current team name when that manager is still in the league."""
    cur = current_by_uid.get(uid)
    if cur:
        return cur["name"], True
    return season_name or "Former manager", False


def season_finish(league, current_by_uid):
    """Champion, runner-up, 3rd place, seeds, and winners-bracket results for one season."""
    lid = league["league_id"]
    users = {u.get("user_id"): u for u in (get("/v1/league/%s/users" % lid) or []) if u.get("user_id")}
    rosters = get("/v1/league/%s/rosters" % lid) or []
    rid_uid = {r["roster_id"]: str(r.get("owner_id") or "") for r in rosters}
    rid_name = {}
    for r in rosters:
        user = users.get(r.get("owner_id")) or {}
        rid_name[r["roster_id"]] = team_name(user, r["roster_id"])
    seeds = season_standings(league)
    bracket = get("/v1/league/%s/winners_bracket" % lid) or []
    pstart = int((league.get("settings") or {}).get("playoff_week_start") or 15)

    def side(rid):
        uid = rid_uid.get(rid) or ""
        name, current = manager_label(uid, rid_name.get(rid), current_by_uid)
        return dict(uid=uid, name=name, current=current, seed=seeds.get(rid), rid=rid)

    def placed(place):
        game = next((g for g in bracket if g.get("p") == place and g.get("w") and g.get("l")), None)
        if not game:
            return None, None
        return side(game["w"]), side(game["l"])

    champ, runner = placed(1)
    third, _fourth = placed(3)
    games = []
    for g in bracket:
        if not g.get("w") or not g.get("l"):
            continue
        winner, loser = side(g["w"]), side(g["l"])
        upset = bool(winner.get("seed") and loser.get("seed") and winner["seed"] > loser["seed"])
        games.append(dict(
            round=round_label(g),
            week=pstart + int(g.get("r") or 1) - 1,
            winner=winner,
            loser=loser,
            upset=upset,
        ))
    return dict(
        season=str(league.get("season") or ""),
        champion=champ,
        runner_up=runner,
        third=third,
        games=games,
    )


def manager_records(finishes, current_teams):
    """Playoff record for each current manager, matched by Sleeper user id."""
    rows = {t["uid"]: dict(uid=t["uid"], name=t["name"], wins=0, losses=0, titles=0, finals=0, seasons=0) for t in current_teams}
    for season in finishes:
        seen = set()
        for g in season.get("games") or []:
            for role, other in (("winner", "loser"), ("loser", "winner")):
                uid = (g.get(role) or {}).get("uid")
                if uid not in rows:
                    continue
                if role == "winner":
                    rows[uid]["wins"] += 1
                else:
                    rows[uid]["losses"] += 1
                seen.add(uid)
        champ = (season.get("champion") or {}).get("uid")
        runner = (season.get("runner_up") or {}).get("uid")
        if champ in rows:
            rows[champ]["titles"] += 1
        if champ in rows:
            rows[champ]["finals"] += 1
        if runner in rows:
            rows[runner]["finals"] += 1
        for uid in seen:
            rows[uid]["seasons"] += 1
    out = list(rows.values())
    out.sort(key=lambda x: (-x["titles"], -x["wins"], x["losses"], x["name"].lower()))
    return out


def past_note(finishes):
    if not finishes:
        return "This league is in its first season, so there is no past champion or seed history yet."
    return "Champion, runner-up, and 3rd place from each earlier season. Names are the current team names when that manager is still in the league. Seeds are the regular-season order that year."


def history_note(seasons, pairs):
    if not seasons:
        return "This league is in its first season, so there is no playoff history yet."
    covered = seasons[0] if len(seasons) == 1 else "%s\u2013%s" % (seasons[-1], seasons[0])
    if not pairs:
        return "None of the current teams met in the %s playoffs." % covered
    return ("Playoff games between current teams from %s, including the championship "
            "and the 3rd-place and 5th-place games. Names are the current team names." % covered)


def player_pos(pid, players):
    info = (players or {}).get(str(pid)) or {}
    pos = info.get("position") or ""
    if pos in SOS_POS:
        return pos
    if pid and str(pid).isalpha() and len(str(pid)) <= 3:
        return "DEF"
    return pos


def player_team(pid, players):
    info = (players or {}).get(str(pid)) or {}
    team = info.get("team") or ""
    if not team and pid and str(pid).isalpha() and len(str(pid)) <= 3:
        team = str(pid)
    return build.team_norm(team)


def week_index(team, pos, week, schedule, allowed, league):
    if not team or pos not in SOS_POS or not league or not league.get(pos):
        return None
    other = (build.week_matchups(schedule).get(week) or {}).get(build.team_norm(team))
    if not other:
        return None
    cell = (allowed.get(other) or {}).get(pos)
    if cell is None:
        return None
    return cell / league[pos]


def starter_rows(team, players):
    rows = []
    for pid in team.get("starters") or []:
        pos = player_pos(pid, players)
        nfl = player_team(pid, players)
        if pos not in SOS_POS or not nfl:
            continue
        rows.append(dict(pid=str(pid), pos=pos, team=nfl))
    return rows


def team_outlook(team, players, schedule, allowed, league, weeks=PLAYOFF_WEEKS):
    used = "starters"
    rows = starter_rows(team, players)
    if not rows:
        used = "roster"
        fake = dict(team, starters=team.get("players") or [])
        rows = starter_rows(fake, players)
    weekly = {}
    for w in weeks:
        vals = []
        for r in rows:
            v = week_index(r["team"], r["pos"], w, schedule, allowed, league)
            if v is not None:
                vals.append(v)
        weekly[str(w)] = round(sum(vals) / len(vals), 2) if vals else None
    overall_vals = []
    for r in rows:
        v = build.playoff_index(r["team"], r["pos"], schedule, allowed, league, weeks)
        if v is not None:
            overall_vals.append(v)
    return dict(
        rid=team["rid"],
        name=team["name"],
        used=used,
        n=len(rows),
        weeks=weekly,
        overall=round(sum(overall_vals) / len(overall_vals), 2) if overall_vals else None,
    )


def final_week_stats(season, week, sched):
    weeks = [w for w in range(1, int(week)) if build.schedule_complete(sched, w)]
    try:
        if int(week) >= 1 and S.week_final(season, week):
            weeks.append(int(week))
    except Exception as e:  # noqa: BLE001
        S.log("WARNING: could not check whether week %s is final (%s)" % (week, e))
    out = {}
    for w in weeks:
        try:
            out[w] = S.sleeper_stats(season, w, "regular")
        except Exception as e:  # noqa: BLE001
            S.log("WARNING: stats for week %s unavailable (%s); playoff SOS leaves that week out" % (w, e))
    return out


def league_allowed(scoring, players, schedule, week_stats):
    def pos_of(pid):
        return player_pos(pid, players)

    def score_fn(stats, pos):
        return build.score_stats(scoring, stats, pos)

    return build.points_allowed(schedule, week_stats, pos_of, score_fn, list(week_stats))


def build_league(lg, shared):
    L = get("/v1/league/%s" % lg["id"])
    rosters = get("/v1/league/%s/rosters" % lg["id"])
    users = get("/v1/league/%s/users" % lg["id"])
    teams = current_teams(rosters, users)
    current_uids = {t["uid"] for t in teams}
    current_by_uid = {t["uid"]: t for t in teams}
    seasons, games, skipped, finishes = [], [], [], []
    previous = previous_chain(L)
    for prev in previous:
        season = str(prev.get("season") or "")
        try:
            got = season_playoff_games(prev, current_uids)
            finishes.append(season_finish(prev, current_by_uid))
        except Exception as e:  # noqa: BLE001
            S.log("WARNING: playoff history for %s %s failed (%s)" % (lg["key"], season, e))
            skipped.append(season)
            continue
        if season:
            seasons.append(season)
        games.extend(got)
    pairs = pair_history(teams, games)
    finishes = [f for f in finishes if f.get("champion")]
    allowed, league_avg = league_allowed(L.get("scoring_settings") or {}, shared["players"],
                                         shared["schedule"], shared["week_stats"])
    outlook = [team_outlook(t, shared["players"], shared["schedule"], allowed, league_avg) for t in teams]
    outlook.sort(key=lambda x: (-(x["overall"] if x["overall"] is not None else -1), x["name"].lower()))
    used = "starters" if all(t["used"] == "starters" for t in outlook) else "starters, or the roster when no starters are set"
    now = datetime.datetime.now(datetime.timezone.utc)
    history = dict(
        seasons=seasons,
        skipped=skipped,
        teams=[dict(rid=t["rid"], name=t["name"]) for t in teams],
        pairs=pairs,
        empty=not pairs,
        note=history_note(seasons, pairs),
    )
    outlook_block = dict(
        weeks=list(PLAYOFF_WEEKS),
        used=used,
        baseline_weeks=sorted(shared["week_stats"]),
        note=("Each number rates a team's current starters by the NFL opponents they face "
              "in Weeks 15-17. Above 1.00 is easier than average, 1.00 is average, and "
              "below 1.00 is harder. The comparison uses completed weeks only."),
        teams=outlook,
    )
    data = dict(
        key=lg["key"],
        title=lg["name"],
        league=L.get("name") or lg["name"],
        season=str(L.get("season") or shared["season"]),
        asof=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        history=history,
        past=dict(
            seasons=finishes,
            managers=manager_records(finishes, teams),
            empty=not finishes,
            note=past_note(finishes),
        ),
        outlook=outlook_block,
    )
    try:
        data.update(PF.build_features(lg, L, teams, shared, history, outlook_block, previous))
    except Exception as e:  # noqa: BLE001
        S.log("WARNING: playoff features for %s failed (%s)" % (lg["key"], e))
    return data


def write_snapshot(data, out_dir):
    path = os.path.join(out_dir, "%s-playoff-data.js" % data["key"])
    with open(path, "w") as f:
        f.write("/* Static snapshot generated by tools/playoffs.py. The daily update and the rankings workflow both rewrite it. */\n")
        f.write("window.PLAYOFFS=window.PLAYOFFS||{};\nwindow.PLAYOFFS[%s]=" % json.dumps(data["key"]))
        f.write(json.dumps(data, separators=(",", ":"), ensure_ascii=False) + ";\n")
    S.log("wrote %s (%d history pairs, %d teams)" % (
        path, len(data["history"]["pairs"]), len(data["outlook"]["teams"])))
    return path


def shared_inputs():
    state = S.sleeper_state()
    season, week = str(state.get("season") or state.get("league_season")), int(state["week"])
    schedule = S.sleeper_schedule(season)
    week_stats = final_week_stats(season, week, schedule)
    players = S.sleeper_players(CACHE)
    S.log("playoff SOS baseline: %d final weeks" % len(week_stats))
    return dict(season=season, week=week, schedule=schedule, week_stats=week_stats, players=players)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    picked = LG.pick(argv)
    out_dir = os.environ.get("FH_OUT_DIR") or ROOT
    os.makedirs(out_dir, exist_ok=True)
    shared = shared_inputs()
    failed = []
    for lg in picked:
        try:
            write_snapshot(build_league(lg, shared), out_dir)
        except Exception as e:  # noqa: BLE001
            S.log("ERROR: playoff snapshot for %s failed (%s)" % (lg["key"], e))
            failed.append(lg["key"])
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
