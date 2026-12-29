#!/usr/bin/env python3
"""Offline tests for kickers, weather, rendering, and the privacy boundary.

Uses a synthetic password and fake names only. Does not read FH_REPORT_PASSWORD,
does not decrypt production reports, and does not write the repo's lock or data files.
"""
import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402
import gameday  # noqa: E402
import keepers  # noqa: E402
import leagues  # noqa: E402
import seal  # noqa: E402
import sources  # noqa: E402
import update  # noqa: E402
import weather  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
NOW = dt.datetime(2026, 11, 8, 18, 0, tzinfo=dt.timezone.utc)


def _tracked():
    out = []
    for pat in ("*-report.js", "*-power-data.js", "*-podcast-data.js", "*-playoff-data.js"):
        out += sorted(ROOT.glob(pat))
    for rel in ("tools/lock.json", "tools/power_cal.json", "tools/overrides.json", "tools/leagues.py"):
        out.append(ROOT / rel)
    return out


BEFORE = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in _tracked()}


def tearDownModule():
    bad = [str(p.relative_to(ROOT)) for p, h in BEFORE.items() if hashlib.sha256(p.read_bytes()).hexdigest() != h]
    if bad:
        raise SystemExit("privacy: test run changed %s" % ", ".join(bad))


SAMPLE = dict(fgm_20_29=0.31, fgm_30_39=0.46, fgm_40_49=0.41, fgm_50p=0.41, fgm=1.59,
              fgmiss_30_39=0.04, fgmiss_40_49=0.04, fgmiss_50p=0.12, xpm=2.71, xpmiss=0.13)
BEST = dict(fgm_0_19=1.5, fgm_20_29=1.5, fgm_30_39=1.5, fgm_40_49=2.0, fgm_50p=2.5, xpm=0.5)
ZBT = dict(fgm_0_19=3, fgm_20_29=3, fgm_30_39=3, fgm_40_49=4, fgm_50_59=5, fgm_60p=6, fgmiss=-1, xpm=1)
OOPS = dict(ZBT, xpmiss=-1)


def _hours(rows):
    times = sorted(rows)
    def col(k):
        return [rows[t].get(k) for t in times]
    return {"hourly": {"time": times, "temperature_2m": col("temp"), "wind_speed_10m": col("wind"),
                       "weather_code": col("code"), "precipitation_probability": col("pop"), "precipitation": col("precip")}}


def _payload(rows, as_list=False):
    item = _hours(rows)
    return json.dumps([item] if as_list else item)


class Scoring(unittest.TestCase):
    def test_best_matches_bucket_overlap_and_ignores_bare_total(self):
        # 0.31*1.5 + 0.46*1.5 + 0.41*2 + 0.41*2.5 + 2.71*0.5; misses and fgm total are not in Best's settings
        self.assertAlmostEqual(build.score_kicker(BEST, SAMPLE), 4.355)

    def test_zbt_scores_50_plus_at_the_50_59_rate_and_counts_misses(self):
        # 60+ rate is 6; it must not be applied to the combined 50+ bucket
        got = build.score_kicker(ZBT, SAMPLE)
        self.assertAlmostEqual(got, 8.51)
        self.assertNotAlmostEqual(got, 8.51 + 0.41)  # would be the 60+ premium on 0.41 makes

    def test_oops_applies_extra_point_misses(self):
        self.assertAlmostEqual(build.score_kicker(OOPS, SAMPLE), 8.38)

    def test_split_actuals_are_not_double_counted(self):
        stats = dict(fgm_50_59=1, fgm_50p=1, xpm=1)
        self.assertAlmostEqual(build.score_kicker(BEST, stats), 2.5 + 0.5)
        self.assertAlmostEqual(build.score_kicker(ZBT, stats), 5 + 1)

    def test_bare_fgm_is_not_turned_into_distance_points(self):
        self.assertEqual(build.score_kicker(BEST, dict(fgm=4, fgm_lng=47, xpm=3)), 1.5)
        self.assertEqual(build.score_kicker(dict(fgm=3, xpm=1), dict(fgm=2, xpm=1)), 7)

    def test_miss_buckets_are_not_double_counted(self):
        stats = dict(fgmiss_40_49=1, fgmiss_50_59=1, fgmiss_50p=1)
        self.assertAlmostEqual(build.score_kicker(ZBT, stats), -2)  # two misses, not three

    def test_both_lines_use_identity_and_ignore_misses(self):
        stats = dict(fgm_20_29=0.4, fgm_40_49=0.6, fgm_50p=0.5, xpm=4, fgmiss_40_49=9, xpmiss=9)
        # scale is 1. XP = 8 - 3*1.5 = 3.5. ZBT: 0.4*3 + 0.6*4 + 0.5*5 + 3.5 = 9.6. Misses are not deducted.
        self.assertAlmostEqual(build.kicker_implied(ZBT, stats, 1.5, 8), 9.6)
        # the same make also listed as fgm_50_59 must not be added on top of fgm_50p
        self.assertAlmostEqual(build.kicker_implied(ZBT, dict(stats, fgm_50_59=0.5), 1.5, 8), 9.6)
        self.assertIsNone(build.kicker_implied(ZBT, stats, 2.5, 6))  # XP = 6 - 7.5 < 0

    def test_one_line_scales_sleeper_shape(self):
        stats = dict(fgm_20_29=1.0, fgm_40_49=1.0, xpm=2.0, fgmiss=4)
        # FG 1.0 on a 2.0 Sleeper mix -> half. XP scales with it: 1.0. ZBT 0.5*3 + 0.5*4 + 1 = 4.5
        self.assertAlmostEqual(build.kicker_implied(ZBT, stats, 1.0, None), 4.5)
        # KP 8 on Sleeper 3*(1+1)+2 = 8, factor 1, so the unscaled line. Double the line -> factor 2.
        self.assertAlmostEqual(build.kicker_implied(ZBT, stats, None, 8), 3 + 4 + 2)
        self.assertAlmostEqual(build.kicker_implied(ZBT, stats, None, 16), 2 * (3 + 4 + 2))
        self.assertIsNone(build.kicker_implied(ZBT, {}, 1.5, None))
        self.assertIsNone(build.kicker_implied(ZBT, {}, None, None))

    def test_prizepicks_parser_keeps_two_way_lines_only(self):
        def proj(stat, line, odds="standard", wager="under_or_over", name="Nick Sample", team="MIN", pos="K", updated="2026-11-07T00:00:00Z"):
            return {
                "attributes": {"odds_type": odds, "allowed_wager_types": wager, "status": "pre_game",
                               "line_score": line, "stat_type": stat, "updated_at": updated},
                "relationships": {
                    "stat_type": {"data": {"type": "stat_type", "id": stat}},
                    "new_player": {"data": {"type": "new_player", "id": name}},
                },
            }
        payload = {
            "data": [
                proj("FG Made", 1.5, updated="2026-11-07T01:00:00Z"),
                proj("FG Made", 2.5, odds="demon"),
                proj("FG Made", 4.5, wager="over"),
                proj("Kicking Points", 7.5),
                proj("Receiving Yards", 70.5, name="Riley Sample", pos="WR"),
                proj("FG Made", 1.5, name="Other Sample", team="GB"),
            ],
            "included": [
                {"type": "stat_type", "id": "FG Made", "attributes": {"name": "FG Made"}},
                {"type": "stat_type", "id": "Kicking Points", "attributes": {"name": "Kicking Points"}},
                {"type": "stat_type", "id": "Receiving Yards", "attributes": {"name": "Receiving Yards"}},
                {"type": "new_player", "id": "Nick Sample", "attributes": {"name": "Nick Sample", "team": "MIN", "position": "K"}},
                {"type": "new_player", "id": "Riley Sample", "attributes": {"name": "Riley Sample", "team": "GB", "position": "WR"}},
                {"type": "new_player", "id": "Other Sample", "attributes": {"name": "Other Sample", "team": "GB", "position": "K"}},
            ],
        }
        rows = {r["name"]: r for r in sources.parse_kicker_props(payload)}
        self.assertEqual(set(rows), {"Nick Sample", "Other Sample"})
        self.assertEqual(rows["Nick Sample"]["fg"], 1.5)
        self.assertEqual(rows["Nick Sample"]["kp"], 7.5)
        self.assertEqual(rows["Other Sample"]["fg"], 1.5)
        self.assertIsNone(rows["Other Sample"]["kp"])
        book = build.KickerProps(rows.values())
        self.assertEqual(book.lookup("Nick Sample", "MIN")["kp"], 7.5)
        self.assertIsNone(book.lookup("Nobody", "MIN"))

    def test_skill_prop_formula_unchanged(self):
        fw = {"players": [{"name": "Pat Skill", "team": "GB", "position": "RB",
                           "cells": {"player_rush_yds": 0, "player_anytime_td": 1}}],
              "cell": [[80, None, None, None, [0]], [None, None, None, None, [1]]],
              "quote": [["dk", 0, 80, 0, 0, 0], ["draftkings", 0, 0, 0, 0, -120]]}
        pr = build.Props(fw, {})
        self.assertEqual(pr.kicker_markets, [])
        got = pr.get("Pat Skill", "GB")
        self.assertAlmostEqual(got["pp"], 80 * 0.1 + 6 * (120 / 220))
        self.assertEqual(got["rush"], "80")
        self.assertEqual(got["py"], build.DASH)
        self.assertIsNone(got["_pyn"])


FOUR_PT = dict(pass_yd=0.04, pass_td=4.0, pass_int=-2.0, rush_yd=0.1, rush_td=6.0, rec=0.5)
SIX_PT = dict(FOUR_PT, pass_td=6.0, pass_int=-1.0, rec=1.0)


def _fw_book(rows):
    """rows: (name, team, py, pt, rush, ints, atd_odds). None skips that market."""
    players, cell, quote = [], [], []

    def put(cells, market, consensus, line, odds=0, book="dk"):
        quote.append([book, 0, 0 if line is None else line, 0, 0, odds])
        cell.append([consensus, None, None, None, [len(quote) - 1]])
        cells[market] = len(cell) - 1

    for name, team, py, pt, rush, inn, atd in rows:
        cells = {}
        if py is not None:
            put(cells, "player_pass_yds", py, py)
        if pt is not None:
            put(cells, "player_pass_tds", pt, pt)
        if rush is not None:
            put(cells, "player_rush_yds", rush, rush)
        if inn is not None:
            put(cells, "player_pass_interceptions", inn, inn)
        if atd is not None:
            put(cells, "player_anytime_td", None, None, atd, "draftkings")
        players.append({"name": name, "team": team, "position": "QB", "cells": cells})
    return build.Props({"players": players, "cell": cell, "quote": quote}, {})


class Quarterbacks(unittest.TestCase):
    def test_prop_implied_uses_league_passing_rates(self):
        props = _fw_book([("Pat Passer", "GB", 250, 1.5, 20, 0.5, -120)])
        raw = props.get("Pat Passer", "GB")
        ip = 120 / 220
        self.assertEqual(raw["py"], "250")
        self.assertEqual(raw["pt"], "1.5")
        self.assertEqual(raw["ints"], "0.5")
        self.assertEqual(raw["rush"], "20")
        self.assertAlmostEqual(raw["_ip"], ip)
        # The skill baseline still ignores passing lines. A rush line plus anytime TD keeps the old formula.
        self.assertAlmostEqual(raw["pp"], 20 * 0.1 + 6 * ip)
        four = 250 * 0.04 + 1.5 * 4 + 0.5 * -2 + 20 * 0.1 + ip * 6
        six = 250 * 0.04 + 1.5 * 6 + 0.5 * -1 + 20 * 0.1 + ip * 6
        self.assertAlmostEqual(build.qb_prop_implied(FOUR_PT, raw), four)
        self.assertAlmostEqual(build.qb_prop_implied(SIX_PT, raw), six)
        self.assertAlmostEqual(six - four, 3.5)  # 1.5 TDs * 2, and 0.5 ints * 1
        # Half PPR vs full PPR does not change a QB score when no reception line is posted.
        self.assertAlmostEqual(build.qb_prop_implied(dict(FOUR_PT, rec=1.0), raw), four)
        # A posted 0 rate is used. A missing key falls back, and a missing line is not treated as zero.
        self.assertAlmostEqual(build.qb_prop_implied(dict(FOUR_PT, pass_td=0), raw), four - 1.5 * 4)
        self.assertAlmostEqual(build.qb_prop_implied({}, raw), 250 * 0.04 + 1.5 * 4 + 0.5 * -1 + 20 * 0.1 + ip * 6)
        no_int = _fw_book([("Pat Passer", "GB", 250, 1.5, 20, None, -120)]).get("Pat Passer", "GB")
        self.assertAlmostEqual(build.qb_prop_implied(FOUR_PT, no_int), four - 0.5 * -2)
        self.assertIsNone(build.qb_prop_implied(FOUR_PT, _fw_book([("Pat Passer", "GB", None, None, 40, None, -120)]).get("Pat Passer", "GB")))
        self.assertIsNone(build.qb_prop_implied(FOUR_PT, {}))

    def test_lists_every_available_qb_and_keeps_mine_first(self):
        book = _fw_book([
            ("Starter Sample", "MIN", 250, 1.5, 20, 0.5, -120),
            ("Free Sample", "GB", 240, 1.5, 10, 0.5, -110),
            ("Zero Sample", "IND", 180, 1.5, 5, 0.5, -130),
        ])
        proj = [
            _player("qb-me", "Starter Sample", "QB", "MIN", dict(pass_yd=200, pass_td=1)),
            _player("qb-bn", "Bench Sample", "QB", "TEN", dict(pass_yd=50)),
            _player("qb-free", "Free Sample", "QB", "GB", dict(pass_yd=240, pass_td=1)),
            _player("qb-other", "Other Roster", "QB", "KC", dict(pass_yd=400, pass_td=3)),
            _player("qb-out", "Out Sample", "QB", "GB", dict(pass_yd=300, pass_td=2), "Out"),
            _player("qb-dbt", "Doubt Sample", "QB", "DET", dict(pass_yd=280, pass_td=2), "Doubtful"),
            _player("qb-done", "Played Sample", "QB", "BAL", dict(pass_yd=260, pass_td=2)),
            _player("qb-bye", "Bye Sample", "QB", "PIT", dict(pass_yd=240, pass_td=2)),
            _player("qb-zero", "Zero Sample", "QB", "IND", {}),
            _player("qb-empty", "Empty Sample", "QB", "JAX", {}),
            _player("qb-q", "Quest Sample", "QB", "SEA", dict(pass_yd=100), "Questionable"),
        ]
        games = {
            "MIN": ({"status": "pre_game"}, "vs", "BUF", "Mon"),
            "KC": ({"status": "pre_game"}, "vs", "NYJ", "Sun"),
            "GB": ({"status": "pre_game"}, "at", "MIN", "Sun"),
            "DET": ({"status": "pre_game"}, "at", "MIA", "Sun"),
            "BAL": ({"status": "complete"}, "vs", "JAX", "Thu"),
            "IND": ({"status": "pre_game"}, "vs", "DAL", "Sun"),
            "JAX": ({"status": "pre_game"}, "at", "BAL", "Sun"),
            "SEA": ({"status": "pre_game"}, "vs", "ARI", "Sun"),
        }
        for i, yards in enumerate(range(220, 100, -10)):
            team = "T%d" % i
            proj.append(_player("qb-fa-%d" % yards, "Fa%d Sample" % yards, "QB", team, dict(pass_yd=yards)))
            games[team] = ({"status": "pre_game"}, "vs", "AAA", "Sun")
        fp = build.FPRanks({"qb": [{"player_name": "Starter Sample", "rank_ecr": 4, "player_team_id": "MIN"}],
                            "k": [{"player_name": "Starter Sample", "rank_ecr": 4, "player_team_id": "MIN"}]})
        wx = {"MIN": "(dome)", "GB": "40\u00b0F, 8 mph, Clear"}
        d = _league(FOUR_PT, ["qb-me"] + ["0"] * 8, ["qb-me", "qb-bn"], proj, games, wx,
                    extra_roster=["qb-other"], fp=fp, props=book)
        qs = d["QBS"]
        names = [r["name"] for r in qs]
        self.assertEqual(names[:2], ["Starter Sample", "Bench Sample"])
        self.assertEqual(qs[0]["slot"], "QB")
        self.assertEqual(qs[1]["slot"], "BN")
        self.assertEqual(qs[1]["status"], "Bye")
        banned = {"Other Roster", "Out Sample", "Doubt Sample", "Played Sample", "Bye Sample", "Empty Sample"}
        self.assertTrue(banned.isdisjoint(names))
        fa = [r for r in qs if r["slot"] == "WAIVER"]
        self.assertEqual(len(fa), 15)  # 12 projected, Free Sample, Zero Sample (line, no projection), Quest Sample
        self.assertIn("Zero Sample", names)
        self.assertIn("Quest Sample", names)
        self.assertEqual([r["name"] for r in fa[:2]], ["Free Sample", "Zero Sample"])
        free = fa[0]
        ip = 110 / 210
        expect = round(240 * 0.04 + 1.5 * 4 + 0.5 * -2 + 10 * 0.1 + ip * 6, 3)
        self.assertAlmostEqual(free["pp"], expect)
        self.assertEqual(free["py"], "240")
        self.assertEqual(free["pt"], "1.5")
        self.assertEqual(free["ints"], "0.5")
        self.assertEqual(free["wx"], "40\u00b0F, 8 mph, Clear")
        mine = qs[0]
        self.assertEqual(mine["fp"], "QB4")
        self.assertEqual(mine["py"], "250")
        self.assertEqual(mine["wx"], "(dome)")
        self.assertAlmostEqual(mine["pp"], round(build.qb_prop_implied(FOUR_PT, book.get("Starter Sample", "MIN")), 3))
        self.assertTrue(all(not str(k).startswith("_") for r in qs for k in r))
        # The starters table still has no QB prop score. Lineup advice for QBs stays on projection.
        starter = next(r for r in d["STARTERS"] if r["name"] == "Starter Sample")
        self.assertIsNone(starter["pp"])
        self.assertNotIn("py", starter)
        plain = [r for r in fa if r["name"].startswith("Fa")]
        self.assertEqual(len(plain), 12)
        self.assertTrue(all(r["pp"] is None and r["py"] == build.DASH for r in plain))
        self.assertGreater(plain[0]["pn"], plain[-1]["pn"])
        six = _league(SIX_PT, ["qb-me"] + ["0"] * 8, ["qb-me", "qb-bn"], proj, games, wx,
                      extra_roster=["qb-other"], fp=fp, props=book)
        six_pp = next(r for r in six["QBS"] if r["name"] == "Starter Sample")["pp"]
        # 1.5 passing TDs at 6 instead of 4, and 0.5 interceptions at -1 instead of -2.
        self.assertAlmostEqual(six_pp - mine["pp"], 3.5)

    def test_previous_lines_kept_only_when_the_feed_is_down(self):
        proj = [_player("q", "Keep Sample", "QB", "GB", dict(pass_yd=200, pass_td=1))]
        games = {"GB": ({"status": "pre_game"}, "vs", "MIN", "Sun")}
        prev = {("Keep Sample", "GB"): {"fp": "QB9", "wx": "old forecast", "pp": 15.5,
                                         "py": "199", "pt": "1.5", "ints": "0.5", "rush": "12", "atd": "-130", "partial": True}}
        kept = _league(FOUR_PT, ["q"] + ["0"] * 8, ["q"], proj, games, {"GB": None}, prev)
        row = kept["QBS"][0]
        self.assertEqual(row["py"], "199")
        self.assertEqual(row["pt"], "1.5")
        self.assertAlmostEqual(row["pp"], 15.5)
        self.assertEqual(row["wx"], "old forecast")
        self.assertEqual(row["fp"], "QB9")
        fresh = _fw_book([("Keep Sample", "GB", 210, 1.5, 8, 0.5, -140)])
        posted = _league(FOUR_PT, ["q"] + ["0"] * 8, ["q"], proj, games, {"GB": "40\u00b0F, 5 mph, Clear"}, prev, props=fresh)
        self.assertEqual(posted["QBS"][0]["py"], "210")
        self.assertAlmostEqual(posted["QBS"][0]["pp"], round(build.qb_prop_implied(FOUR_PT, fresh.get("Keep Sample", "GB")), 3))
        cleared = _league(FOUR_PT, ["q"] + ["0"] * 8, ["q"], proj, games, {"GB": "40\u00b0F, 5 mph, Clear"}, prev,
                          props=build.Props({"players": [], "cell": [], "quote": []}, {}))
        self.assertEqual(cleared["QBS"][0]["py"], build.DASH)
        self.assertIsNone(cleared["QBS"][0]["pp"])

    def test_quick_read_names_a_clear_upgrade(self):
        low = _player("q1", "Low Sample", "QB", "MIN", dict(pass_yd=100))
        high = _player("q2", "High Sample", "QB", "GB", dict(pass_yd=400, pass_td=2))
        games = {"MIN": ({"status": "pre_game"}, "vs", "BUF", "Sun"),
                 "GB": ({"status": "pre_game"}, "at", "MIN", "Sun")}
        book = _fw_book([
            ("Low Sample", "MIN", 100, 0.5, 5, 0.5, 150),
            ("High Sample", "GB", 280, 2.5, 20, 0.5, -150),
        ])
        d = _league(FOUR_PT, ["q1"] + ["0"] * 8, ["q1"], [low, high], games, {}, props=book)
        bullet = [b for b in build.quick_read(d) if "quarterback" in b.lower()]
        self.assertTrue(bullet and "High Sample" in bullet[0] and "Low Sample" in bullet[0])
        bye = _league(FOUR_PT, ["0"] * 9, ["q1"], [low, high], games, {}, props=book)
        # Low Sample is on the bench, not the starter, so there is no starter to compare.
        self.assertFalse(any("quarterback" in b.lower() for b in build.quick_read(bye)))
        bench_bye = _player("q1", "Low Sample", "QB", "PIT", dict(pass_yd=100))
        started = _league(FOUR_PT, ["q1"] + ["0"] * 8, ["q1"], [bench_bye, high], {"GB": games["GB"]}, {}, props=book)
        bye_line = [b for b in build.quick_read(started) if "on bye" in b]
        self.assertTrue(bye_line and "High Sample" in bye_line[0])

    def test_prop_implied_uses_each_leagues_ppr(self):
        # Same lines for every league. Props.get stays on the Full PPR baseline; the report re-scores it.
        fw = {"players": [{"name": "Pat Skill", "team": "GB", "position": "WR",
                           "cells": {"player_rush_yds": 0, "player_reception_yds": 1,
                                     "player_receptions": 2, "player_anytime_td": 3}}],
              "cell": [[20, None, None, None, [0]], [80, None, None, None, [1]],
                       [6, None, None, None, [2]], [None, None, None, None, [3]]],
              "quote": [["dk", 0, 20, 0, 0, 0], ["dk", 0, 80, 0, 0, 0],
                        ["dk", 0, 6, 0, 0, 0], ["draftkings", 0, 0, 0, 0, -120]]}
        props = build.Props(fw, {})
        raw = props.get("Pat Skill", "GB")
        ip = 120 / 220
        self.assertAlmostEqual(raw["pp"], 20 * 0.1 + 80 * 0.1 + 6 + 6 * ip)
        self.assertAlmostEqual(raw["_ip"], ip)
        half = dict(rec=0.5, rec_yd=0.1, rush_yd=0.1, rec_td=6, rush_td=6)  # Best League shape
        full = dict(rec=1.0, rec_yd=0.1, rush_yd=0.1, rec_td=6, rush_td=6)

        def scored(scoring, pos="WR", book=props):
            pid, info, entry = _player("p1", "Pat Skill", pos, "GB")
            rp = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF"]
            starters = ["0", "0", "0", "p1", "0", "0", "0", "0", "0"]
            bundle = dict(
                league=dict(name="Synthetic", league_id="L", season="2026", total_rosters=12,
                            roster_positions=rp + ["BN"], scoring_settings=scoring, settings=dict(reserve_slots=0)),
                rosters=[dict(owner_id="user", roster_id=1, starters=starters, players=["p1"], reserve=[],
                              settings=dict(wins=1, losses=0, fpts=10, fpts_decimal=0))],
                users=[dict(user_id="user", display_name="Me")], matchups=[])
            ctx = dict(week=9, players={pid: info}, proj={pid: entry}, stats={},
                       games={"GB": ({"status": "pre_game"}, "vs", "MIN", "Sun")}, wx={})
            d = build.build_league(ctx, bundle, "user", book, None, "ppr-flex", {})
            rows = d["STARTERS"] + d["BENCH"] + d["WAIVER"] + d["DEFENSE"] + d["KICKERS"]
            self.assertTrue(all(not str(k).startswith("_") for r in rows for k in r))
            hit = [r for r in d["STARTERS"] if r["name"] == "Pat Skill"]
            self.assertEqual(len(hit), 1)
            return hit[0]

        half_pp = round(20 * 0.1 + 80 * 0.1 + 6 * 0.5 + 6 * ip, 3)
        full_pp = round(20 * 0.1 + 80 * 0.1 + 6 * 1.0 + 6 * ip, 3)
        half_row, full_row = scored(half), scored(full)
        self.assertAlmostEqual(half_row["pp"], half_pp)
        self.assertAlmostEqual(full_row["pp"], full_pp)
        self.assertAlmostEqual(full_row["pp"] - half_row["pp"], 3.0)  # 6 receptions * 0.5
        # Standard pays nothing per catch. A zero rec rate must not fall back to 1.0.
        standard = dict(half, rec=0.0)
        self.assertAlmostEqual(scored(standard)["pp"], round(20 * 0.1 + 80 * 0.1 + 6 * ip, 3))
        # Position reception bonus is added on top of rec, and only for that position.
        premium = dict(half, bonus_rec_te=0.5, bonus_rec_wr=0.25)
        self.assertAlmostEqual(scored(premium, "TE")["pp"], round(20 * 0.1 + 80 * 0.1 + 6 * (0.5 + 0.5) + 6 * ip, 3))
        self.assertAlmostEqual(scored(premium, "WR")["pp"], round(20 * 0.1 + 80 * 0.1 + 6 * (0.5 + 0.25) + 6 * ip, 3))
        self.assertAlmostEqual(build.prop_implied(dict(half, bonus_rec_rb=1.0), raw, "RB"),
                               20 * 0.1 + 80 * 0.1 + 6 * (0.5 + 1.0) + 6 * ip)
        # Anytime TD: receiving rate for WR/TE, rushing rate for RB.
        split = dict(half, rush_td=4, rec_td=9)
        self.assertAlmostEqual(build.prop_implied(split, raw, "RB"), 20 * 0.1 + 80 * 0.1 + 6 * 0.5 + 4 * ip)
        self.assertAlmostEqual(build.prop_implied(split, raw, "WR"), 20 * 0.1 + 80 * 0.1 + 6 * 0.5 + 9 * ip)
        self.assertAlmostEqual(build.prop_implied(split, raw, "TE"), 20 * 0.1 + 80 * 0.1 + 6 * 0.5 + 9 * ip)

        class Kept:
            def get(self, name, team):
                return dict(rush="20", rec="80", recs="6", atd="-120", atdr="", pp=99.0, partial=False,
                            _yn=80, _cn=6, _rn=20)

        self.assertEqual(scored(half, book=Kept())["pp"], 99.0)
        self.assertFalse(any(str(k).startswith("_") for k in scored(half, book=Kept())))


TE_HALF = dict(rec=0.5, rec_yd=0.1, rush_yd=0.1, rec_td=6.0, rush_td=6.0)
TE_FULL = dict(TE_HALF, rec=1.0)


def _fw_te_book(rows):
    """rows: (name, team, rec_yd, recs, rush, atd_odds). None skips that market."""
    players, cell, quote = [], [], []

    def put(cells, market, consensus, line, odds=0, book="dk"):
        quote.append([book, 0, 0 if line is None else line, 0, 0, odds])
        cell.append([consensus, None, None, None, [len(quote) - 1]])
        cells[market] = len(cell) - 1

    for name, team, rec, recs, rush, atd in rows:
        cells = {}
        if rec is not None:
            put(cells, "player_reception_yds", rec, rec)
        if recs is not None:
            put(cells, "player_receptions", recs, recs)
        if rush is not None:
            put(cells, "player_rush_yds", rush, rush)
        if atd is not None:
            put(cells, "player_anytime_td", None, None, atd, "draftkings")
        players.append({"name": name, "team": team, "position": "TE", "cells": cells})
    return build.Props({"players": players, "cell": cell, "quote": quote}, {})


class TightEnds(unittest.TestCase):
    def test_lists_mine_then_the_best_available_and_respects_ppr(self):
        book = _fw_te_book([
            ("Starter Sample", "ARI", 70, 6, None, -120),
            ("Free Sample", "TEN", 40, 4, None, -110),
            ("Zero Sample", "IND", 25, 3, None, 140),
        ])
        proj = [
            _player("te-me", "Starter Sample", "TE", "ARI", dict(rec=6, rec_yd=70, rec_td=0.4)),
            _player("te-bn", "Bench Sample", "TE", "TEN", dict(rec=2, rec_yd=18)),
            _player("te-free", "Free Sample", "TE", "TEN", dict(rec=4, rec_yd=40, rec_td=0.3)),
            _player("te-other", "Other Roster", "TE", "KC", dict(rec=8, rec_yd=90)),
            _player("te-out", "Out Sample", "TE", "GB", dict(rec=7, rec_yd=80), "Out"),
            _player("te-dbt", "Doubt Sample", "TE", "DET", dict(rec=7, rec_yd=75), "Doubtful"),
            _player("te-done", "Played Sample", "TE", "BAL", dict(rec=6, rec_yd=70)),
            _player("te-bye", "Bye Sample", "TE", "PIT", dict(rec=6, rec_yd=65)),
            _player("te-zero", "Zero Sample", "TE", "IND", {}),
            _player("te-empty", "Empty Sample", "TE", "JAX", {}),
            _player("te-q", "Quest Sample", "TE", "SEA", dict(rec=3, rec_yd=28), "Questionable"),
        ]
        games = {
            "ARI": ({"status": "pre_game"}, "vs", "SEA", "Sun"),
            "TEN": ({"status": "pre_game"}, "at", "LV", "Sun"),
            "KC": ({"status": "pre_game"}, "vs", "NYJ", "Sun"),
            "GB": ({"status": "pre_game"}, "at", "MIN", "Sun"),
            "DET": ({"status": "pre_game"}, "at", "MIA", "Sun"),
            "BAL": ({"status": "complete"}, "vs", "JAX", "Thu"),
            "IND": ({"status": "pre_game"}, "vs", "DAL", "Sun"),
            "JAX": ({"status": "pre_game"}, "at", "BAL", "Sun"),
            "SEA": ({"status": "pre_game"}, "vs", "ARI", "Sun"),
        }
        for i, yards in enumerate(range(60, 20, -3)):
            team = "E%d" % i
            proj.append(_player("te-fa-%d" % yards, "Fa%d Sample" % yards, "TE", team, dict(rec=yards / 10, rec_yd=yards)))
            games[team] = ({"status": "pre_game"}, "vs", "AAA", "Sun")
        fp = build.FPRanks({
            "half-point-ppr-te": [
                {"player_name": "Starter Sample", "rank_ecr": 2, "player_team_id": "ARI"},
                {"player_name": "Free Sample", "rank_ecr": 13, "player_team_id": "TEN"},
            ],
            "half-point-ppr-flex": [
                {"player_name": "Starter Sample", "rank_ecr": 28, "player_team_id": "ARI"},
            ],
        })
        wx = {"ARI": "(dome)", "TEN": "40\u00b0F, 8 mph, Clear"}
        d = _league(TE_HALF, ["0", "0", "0", "0", "0", "te-me", "0", "0", "0"], ["te-me", "te-bn"], proj, games, wx,
                    extra_roster=["te-other"], fp=fp, props=book)
        ts = d["TES"]
        names = [r["name"] for r in ts]
        self.assertEqual(names[:2], ["Starter Sample", "Bench Sample"])
        self.assertEqual(ts[0]["slot"], "TE")
        self.assertEqual(ts[1]["slot"], "BN")
        banned = {"Other Roster", "Out Sample", "Doubt Sample", "Played Sample", "Bye Sample", "Empty Sample"}
        self.assertTrue(banned.isdisjoint(names))
        fa = [r for r in ts if r["slot"] == "WAIVER"]
        self.assertEqual(len(fa), 12)
        self.assertIn("Free Sample", names)
        self.assertNotIn("Fa21 Sample", names)  # 14 projected free agents plus Zero and Quest; cap is 12
        self.assertNotIn("Quest Sample", names)
        self.assertNotIn("Zero Sample", names)
        free = next(r for r in fa if r["name"] == "Free Sample")
        self.assertEqual(free["fp"], "TE13")
        self.assertEqual(free["rec"], "40")
        self.assertEqual(free["recs"], "4")
        self.assertEqual(free["wx"], "40\u00b0F, 8 mph, Clear")
        ip = 110 / 210
        self.assertAlmostEqual(free["pp"], round(40 * 0.1 + 4 * 0.5 + 6 * ip, 3))
        mine = ts[0]
        self.assertEqual(mine["fp"], "TE2")
        self.assertEqual(mine["wx"], "(dome)")
        starter = next(r for r in d["STARTERS"] if r["name"] == "Starter Sample")
        self.assertEqual(starter["fp"], "28")  # other tables keep the flex rank
        self.assertTrue(all(not str(k).startswith("_") for r in ts for k in r))
        full = _league(TE_FULL, ["0", "0", "0", "0", "0", "te-me", "0", "0", "0"], ["te-me", "te-bn"], proj, games, wx,
                       extra_roster=["te-other"], fp=fp, props=book)
        full_pp = next(r for r in full["TES"] if r["name"] == "Free Sample")["pp"]
        self.assertAlmostEqual(full_pp - free["pp"], 2.0)  # 4 receptions * 0.5
        flex = _league(TE_HALF, ["0", "0", "0", "0", "0", "0", "te-me", "0", "0"], ["te-me"], proj, games, wx,
                       extra_roster=["te-other"], fp=fp, props=book)
        self.assertEqual(flex["TES"][0]["slot"], "TE")
        self.assertEqual(flex["TES"][0]["name"], "Starter Sample")
        empty = build.build_league(
            dict(week=9, players={}, proj={}, stats={}, games={}, wx={}),
            _bundle_empty(), "user", None, None, "ppr-flex", {})
        self.assertEqual(empty["TES"], [])

    def test_previous_te_rank_kept_only_when_the_page_is_down(self):
        proj = [_player("t", "Keep Sample", "TE", "GB", dict(rec=4, rec_yd=40))]
        games = {"GB": ({"status": "pre_game"}, "vs", "MIN", "Sun")}
        prev = {("Keep Sample", "GB"): {"fp": "TE9", "wx": "old forecast", "pp": 8.5,
                                         "rush": "\u2014", "rec": "39", "recs": "4", "atd": "-130", "atdr": "", "partial": True}}
        kept = _league(TE_HALF, ["0"] * 5 + ["t"] + ["0"] * 3, ["t"], proj, games, {"GB": None}, prev)
        self.assertEqual(kept["TES"][0]["fp"], "TE9")
        self.assertEqual(kept["TES"][0]["wx"], "old forecast")
        fp = build.FPRanks({"half-point-ppr-te": [{"player_name": "Keep Sample", "rank_ecr": 11, "player_team_id": "GB"}]})
        fresh = _league(TE_HALF, ["0"] * 5 + ["t"] + ["0"] * 3, ["t"], proj, games, {"GB": "40\u00b0F, 5 mph, Clear"}, prev, fp=fp)
        self.assertEqual(fresh["TES"][0]["fp"], "TE11")

    def test_quick_read_names_a_clear_upgrade(self):
        low = _player("t1", "Low Sample", "TE", "ARI", dict(rec=2, rec_yd=20))
        high = _player("t2", "High Sample", "TE", "TEN", dict(rec=6, rec_yd=70))
        games = {"ARI": ({"status": "pre_game"}, "vs", "SEA", "Sun"),
                 "TEN": ({"status": "pre_game"}, "at", "LV", "Sun")}
        d = _league(TE_HALF, ["0"] * 5 + ["t1"] + ["0"] * 3, ["t1"], [low, high], games, {})
        bullet = [b for b in build.quick_read(d) if "tight end" in b.lower()]
        self.assertTrue(bullet and "High Sample" in bullet[0] and "Low Sample" in bullet[0])


class YahooRanks(unittest.TestCase):
    def test_parse_rejects_the_wrong_week_scoring_or_analysts(self):
        players = [{"player_name": "P%d" % i, "rank_ecr": i, "player_team_id": "GB"} for i in range(1, 90)]
        good = dict(week="16", year="2026", position_id="FLX", scoring="HALF",
                    filters="9,317,747,7604,7666", total_experts=5, players=players)
        self.assertEqual(len(sources.parse_yahoo(good, 16, "2026", "FLX", "HALF", 80)), 89)
        bad_week = dict(good, week="15")
        with self.assertRaises(RuntimeError):
            sources.parse_yahoo(bad_week, 16, "2026", "FLX", "HALF", 80)
        bad_score = dict(good, scoring="PPR")
        with self.assertRaises(RuntimeError):
            sources.parse_yahoo(bad_score, 16, "2026", "FLX", "HALF", 80)
        bad_filters = dict(good, filters="1,2,3,4,5")
        with self.assertRaises(RuntimeError):
            sources.parse_yahoo(bad_filters, 16, "2026", "FLX", "HALF", 80)
        too_few = dict(good, players=players[:10])
        with self.assertRaises(RuntimeError):
            sources.parse_yahoo(too_few, 16, "2026", "FLX", "HALF", 80)

    def test_parse_accepts_partial_yahoo_expert_count(self):
        # Week 17 2026: the partner API had ranks from 4 of the 5 Yahoo analysts.
        players = [{"player_name": "P%d" % i, "rank_ecr": i, "player_team_id": "GB"} for i in range(1, 90)]
        partial = dict(week="17", year="2026", position_id="FLX", scoring="HALF",
                       filters="9,317,747,7604,7666", total_experts=4, players=players)
        self.assertEqual(len(sources.parse_yahoo(partial, 17, "2026", "FLX", "HALF", 80)), 89)
        self.assertEqual(sources.yahoo_expert_count(partial), 4)
        three = dict(partial, total_experts=3)
        self.assertEqual(len(sources.parse_yahoo(three, 17, "2026", "FLX", "HALF", 80)), 89)
        thin = dict(partial, total_experts=2)
        with self.assertRaises(RuntimeError):
            sources.parse_yahoo(thin, 17, "2026", "FLX", "HALF", 80)
        bad_filters = dict(partial, filters="1,2,3,4,5")
        with self.assertRaises(RuntimeError):
            sources.parse_yahoo(bad_filters, 17, "2026", "FLX", "HALF", 80)
        bad_week = dict(partial, week="16")
        with self.assertRaises(RuntimeError):
            sources.parse_yahoo(bad_week, 17, "2026", "FLX", "HALF", 80)

    def test_lookup_matches_fp_conventions_and_team_aliases(self):
        yahoo = build.YahooRanks({
            "half-point-ppr-flex": [{"player_name": "Riley Sample", "rank_ecr": 11, "player_team_id": "GB"}],
            "ppr-flex": [{"player_name": "Riley Sample", "rank_ecr": 7, "player_team_id": "GB"}],
            "qb": [{"player_name": "Quinn Sample", "rank_ecr": 2, "player_team_id": "KC"}],
            "k": [{"player_name": "Alex Sample", "rank_ecr": 3, "player_team_id": "JAC"}],
            "dst": [{"player_name": "Jacksonville Jaguars", "rank_ecr": 9, "player_team_id": "JAC"}],
            "half-point-ppr-te": [{"player_name": "Harper Sample", "rank_ecr": 4, "player_team_id": "ARI"}],
        })
        wr = dict(name="Riley Sample", pos="WR", team="GB")
        self.assertEqual(yahoo.lookup("half-point-ppr-flex", wr), "11")
        self.assertEqual(yahoo.lookup("ppr-flex", wr), "7")
        self.assertEqual(yahoo.lookup("half-point-ppr-flex", dict(name="Quinn Sample", pos="QB", team="KC")), "QB2")
        self.assertEqual(yahoo.lookup("half-point-ppr-flex", dict(name="Alex Sample", pos="K", team="JAX")), "K3")
        self.assertEqual(yahoo.lookup("half-point-ppr-flex", dict(name="JAX D/ST", pos="DEF", team="JAX")), "DEF9")
        self.assertEqual(yahoo.lookup_pos("half-point-ppr-te", dict(name="Harper Sample", pos="TE", team="ARI"), "TE"), "TE4")
        self.assertEqual(yahoo.lookup("half-point-ppr-flex", dict(name="Nobody Sample", pos="WR", team="GB")), build.DASH)
        self.assertEqual(build.yahoo_scoring("half-point-ppr-flex"), "HALF")
        self.assertEqual(build.yahoo_scoring("ppr-flex"), "PPR")

    def test_rows_carry_yahoo_rank_and_te_table_uses_position_rank(self):
        proj = [
            _player("wr", "Riley Sample", "WR", "GB", dict(rec=5, rec_yd=70)),
            _player("te", "Harper Sample", "TE", "ARI", dict(rec=6, rec_yd=68)),
            _player("k", "Alex Sample", "K", "JAX", dict(xpm=3)),
            _player("d", "JAX", "DEF", "JAX", dict(sack=2)),
        ]
        games = {
            "GB": ({"status": "pre_game"}, "vs", "MIN", "Sun"),
            "ARI": ({"status": "pre_game"}, "vs", "SEA", "Sun"),
            "JAX": ({"status": "pre_game"}, "at", "BAL", "Sun"),
        }
        yahoo = build.YahooRanks({
            "half-point-ppr-flex": [
                {"player_name": "Riley Sample", "rank_ecr": 11, "player_team_id": "GB"},
                {"player_name": "Harper Sample", "rank_ecr": 28, "player_team_id": "ARI"},
            ],
            "half-point-ppr-te": [{"player_name": "Harper Sample", "rank_ecr": 4, "player_team_id": "ARI"}],
            "k": [{"player_name": "Alex Sample", "rank_ecr": 3, "player_team_id": "JAC"}],
            "dst": [{"player_name": "Jacksonville Jaguars", "rank_ecr": 9, "player_team_id": "JAC"}],
        })
        d = _league(TE_HALF, ["wr", "0", "0", "0", "0", "te", "0", "k", "d"], ["wr", "te", "k", "d"],
                    proj, games, {}, yahoo=yahoo)
        starter_wr = next(r for r in d["STARTERS"] if r["name"] == "Riley Sample")
        starter_te = next(r for r in d["STARTERS"] if r["name"] == "Harper Sample")
        self.assertEqual(starter_wr["yh"], "11")
        self.assertEqual(starter_te["yh"], "28")  # starters keep the flex rank
        self.assertEqual(d["TES"][0]["yh"], "TE4")
        self.assertEqual(d["KICKERS"][0]["yh"], "K3")
        self.assertEqual(d["DEFENSE"][0]["yh"], "DEF9")
        missing = _league(TE_HALF, ["wr", "0", "0", "0", "0", "te", "0", "k", "d"], ["wr", "te", "k", "d"],
                          proj, games, {})
        self.assertEqual(missing["STARTERS"][0]["yh"], build.DASH)

    def test_previous_yahoo_rank_kept_only_when_the_feed_is_down(self):
        proj = [_player("t", "Keep Sample", "TE", "GB", dict(rec=4, rec_yd=40))]
        games = {"GB": ({"status": "pre_game"}, "vs", "MIN", "Sun")}
        prev = {("Keep Sample", "GB"): {"fp": "TE9", "yh": "TE8", "wx": "old forecast", "pp": 8.5,
                                         "rush": "\u2014", "rec": "39", "recs": "4", "atd": "-130", "atdr": "", "partial": True}}
        kept = _league(TE_HALF, ["0"] * 5 + ["t"] + ["0"] * 3, ["t"], proj, games, {"GB": None}, prev)
        self.assertEqual(kept["TES"][0]["yh"], "TE8")
        yahoo = build.YahooRanks({"half-point-ppr-te": [{"player_name": "Keep Sample", "rank_ecr": 6, "player_team_id": "GB"}]})
        fresh = _league(TE_HALF, ["0"] * 5 + ["t"] + ["0"] * 3, ["t"], proj, games, {"GB": "40\u00b0F, 5 mph, Clear"}, prev, yahoo=yahoo)
        self.assertEqual(fresh["TES"][0]["yh"], "TE6")


class WeatherFormat(unittest.TestCase):
    def test_roofs_for_every_2026_venue_ignore_espn_indoor_flag(self):
        expect = {
            "3687": "retractable", "3752": "outdoor", "6501": "dome", "3622": "outdoor", "3628": "outdoor",
            "3493": "dome", "3937": "outdoor", "3712": "outdoor", "3727": "dome", "3738": "outdoor",
            "3948": "outdoor", "11938": "outdoor", "3679": "outdoor", "3798": "outdoor", "4738": "outdoor",
            "3806": "outdoor", "3812": "retractable", "3673": "outdoor", "3814": "outdoor", "11931": "outdoor",
            "9119": "outdoor", "5348": "retractable", "3839": "outdoor", "3810": "outdoor", "3719": "outdoor",
            "3874": "outdoor", "3886": "outdoor", "3891": "retractable", "1353": "retractable", "7065": "covered",
            "3933": "outdoor", "1781": "outdoor", "3970": "retractable", "5534": "outdoor", "5239": "dome",
            "2455": "outdoor",
        }
        for vid, roof in expect.items():
            self.assertEqual(weather.locate({"venue_id": vid, "indoor": True}).roof, roof, vid)

    def test_name_fallback_and_unknown_buildings(self):
        self.assertEqual(weather.locate({"venue": "Reliant Stadium", "indoor": False}).roof, "retractable")
        self.assertEqual(weather.locate({"venue": "Santiago Bernabéu", "indoor": True}).roof, "retractable")
        self.assertEqual(weather.locate({"venue_id": "999", "venue": "Mystery Dome", "indoor": True}).roof, "unknown_indoor")
        unk = weather.locate({"venue_id": "999", "venue": "New Ground", "indoor": False})
        self.assertEqual(unk.roof, "outdoor")
        self.assertIsNone(unk.coord)

    def test_markers_do_not_present_outdoor_weather_as_indoor(self):
        obs = {"temp": 48.2, "wind": 10.6, "code": 71, "pop": 80, "precip": 0.08}
        text = weather.format_conditions(obs)
        self.assertEqual(text, "48\u00b0F, 11 mph, Snow 80%, 0.08 in")
        self.assertEqual(weather.decorate(text, "dome", "post", ", Madrid"), "(dome), Madrid")
        self.assertEqual(weather.decorate(text, "unknown_indoor", "pre", ""), "(indoor ?)")
        self.assertEqual(weather.decorate(text, "retractable", "post", ", Madrid"),
                         "48\u00b0F, 11 mph, Snow 80%, 0.08 in (roof ?), Madrid (final)")
        self.assertEqual(weather.decorate(weather.format_conditions({"temp": 72, "wind": 6, "code": 0, "pop": 0, "precip": 0}),
                                          "covered", "in", ""),
                         "72\u00b0F, 6 mph, Clear (covered) (kickoff)")
        self.assertIsNone(weather.format_conditions({"temp": None, "wind": 5, "code": 0}))
        self.assertEqual(weather.format_conditions({"temp": 70.8, "wind": 5, "code": 3, "pop": 20, "precip": 0}),
                         "71\u00b0F, 5 mph, Overcast")

    def test_neutral_site_uses_that_stadium_not_the_home_dome(self):
        calls = []

        venues = {
            "DAL": dict(venue_id="2455", venue="Wembley Stadium", city="London", country="England",
                        indoor=False, neutral=True, kickoff="2026-11-08T14:30:00Z", state="pre"),
            "MIN": dict(venue_id="5239", venue="U.S. Bank Stadium", city="Minneapolis", country="USA",
                        indoor=True, neutral=False, kickoff="2026-11-10T01:15:00Z", state="pre"),
            "ATL": dict(venue_id="1353", venue="Santiago Bernabéu", city="Madrid", country="Spain",
                        indoor=True, neutral=True, kickoff="2026-11-08T14:30:00Z", state="pre"),
            "GB": dict(venue_id="3798", venue="Lambeau Field", city="Green Bay", country="USA",
                       indoor=False, neutral=False, kickoff="2026-11-08T18:00:00Z", state="pre"),
        }
        def getter3(url):
            calls.append(url)
            n = url.split("latitude=")[1].split("&")[0].count(",") + 1
            row = {"temp": 57, "wind": 9, "code": 61, "pop": 40, "precip": 0.01}
            cold = {"temp": 31, "wind": 14, "code": 71, "pop": 70, "precip": 0.2}
            hours = {"2026-11-08T14:00": row, "2026-11-08T18:00": cold}
            items = [_hours(hours) for _ in range(n)]
            return json.dumps(items[0] if n == 1 else items)

        res = weather.build_weather_map(venues, NOW, getter=getter3, geocode=lambda v: None)
        self.assertEqual(res.by_team["MIN"], "(dome)")
        self.assertNotIn("\u00b0F", res.by_team["MIN"])
        self.assertIn("London", res.by_team["DAL"])
        self.assertNotIn("(dome)", res.by_team["DAL"])
        self.assertNotIn("(roof ?)", res.by_team["DAL"])
        self.assertIn("Madrid", res.by_team["ATL"])
        self.assertIn("(roof ?)", res.by_team["ATL"])
        self.assertNotIn("Green Bay", res.by_team["GB"])
        self.assertIn("\u00b0F", res.by_team["GB"])
        blob = " ".join(calls)
        self.assertIn("%.4f" % weather.locate({"venue_id": "2455"}).coord[0], blob)  # Wembley
        self.assertNotIn("%.4f" % weather.locate({"venue_id": "3687"}).coord[0], blob)  # AT&T, not the neutral site
        self.assertNotIn("%.4f" % weather.locate({"venue_id": "5239"}).coord[0], blob)  # dome, no outdoor fetch

    def test_horizon_bye_fallback_and_cache(self):
        calls = {"n": 0}

        def getter(url):
            calls["n"] += 1
            return _payload({"2026-11-08T18:00": {"temp": 50, "wind": 8, "code": 1, "pop": 0, "precip": 0}})

        late = {"GB": dict(venue_id="3798", venue="Lambeau Field", city="Green Bay", country="USA",
                           indoor=False, neutral=False, kickoff="2026-12-31T18:00:00Z", state="pre")}
        old = {"BAL": dict(venue_id="3814", venue="M&T Bank Stadium", city="Baltimore", country="USA",
                           indoor=False, neutral=False, kickoff="2026-10-01T01:00:00Z", state="post")}
        cache = tempfile.mkdtemp()
        try:
            self.assertEqual(weather.build_weather_map(late, NOW, cache_dir=cache, getter=getter).by_team["GB"], "no forecast")
            self.assertEqual(weather.build_weather_map(old, NOW, cache_dir=cache, getter=getter).by_team["BAL"], "no obs")
            home = {"GB": dict(venue_id="3798", venue="Lambeau Field", city="Green Bay", country="USA",
                               indoor=False, neutral=False, kickoff="2026-11-08T18:05:00Z", state="pre")}
            first = weather.build_weather_map(home, NOW, cache_dir=cache, getter=getter, ttl_sec=3600)
            n = calls["n"]
            second = weather.build_weather_map(home, NOW, cache_dir=cache, getter=getter, ttl_sec=3600)
            self.assertEqual(calls["n"], n)  # fresh cache, no second fetch
            self.assertEqual(first.by_team["GB"], second.by_team["GB"])
            self.assertTrue(first.asof)
            def boom(url):
                raise RuntimeError("down")
            stale = weather.build_weather_map(home, NOW + dt.timedelta(hours=5), cache_dir=cache, getter=boom, ttl_sec=1)
            self.assertIn("\u00b0F", stale.by_team["GB"])
            self.assertEqual(stale.asof, first.asof)
        finally:
            shutil.rmtree(cache)

        failed = weather.build_weather_map(
            {"GB": dict(venue_id="3798", venue="Lambeau Field", country="USA", indoor=False, neutral=False,
                        kickoff="2026-11-08T18:00:00Z", state="pre"),
             "MIN": dict(venue_id="5239", venue="U.S. Bank Stadium", country="USA", indoor=True, neutral=False,
                         kickoff="2026-11-10T01:15:00Z", state="pre")},
            NOW, getter=lambda url: (_ for _ in ()).throw(RuntimeError("down")))
        self.assertIsNone(failed.by_team["GB"])
        self.assertEqual(failed.by_team["MIN"], "(dome)")
        self.assertIsNone(failed.asof)


class Venues(unittest.TestCase):
    def test_neutral_and_alias_and_completed(self):
        d = {"week": {"number": 9}, "events": [
            {"date": "2026-11-08T00:00Z", "status": {"type": {"state": "pre", "completed": False}},
             "competitions": [{"neutralSite": True, "startDate": "2026-11-08T14:30Z",
                               "venue": {"id": "1353", "fullName": "Santiago Bernabéu", "indoor": True,
                                         "address": {"city": "Madrid", "country": "Spain"}},
                               "competitors": [{"homeAway": "home", "team": {"abbreviation": "ATL"}},
                                               {"homeAway": "away", "team": {"abbreviation": "CIN"}}]}]},
            {"date": "2026-11-08T18:00Z", "status": {"type": {"state": "pre"}},
             "competitions": [{"neutralSite": False,
                               "venue": {"id": "3719", "fullName": "Northwest Stadium", "indoor": False,
                                         "address": {"city": "Landover", "state": "MD", "country": "USA"}},
                               "competitors": [{"homeAway": "home", "team": {"abbreviation": "WAS"}},
                                               {"homeAway": "away", "team": {"abbreviation": "LAR"}}]}]},
            {"date": "2026-11-06T01:15Z", "status": {"type": {"state": "post", "completed": True}},
             "competitions": [{"neutralSite": False, "startDate": "2026-11-06T01:15Z",
                               "venue": {"id": "3814", "fullName": "M&T Bank Stadium", "indoor": False,
                                         "address": {"city": "Baltimore", "state": "MD", "country": "USA"}},
                               "competitors": [{"homeAway": "home", "team": {"abbreviation": "BAL"}},
                                               {"homeAway": "away", "team": {"abbreviation": "JAC"}}]}]},
        ]}
        v = sources.venues_from_scoreboard(d, 9)
        self.assertEqual(v["ATL"]["venue_id"], "1353")
        self.assertEqual(v["CIN"]["city"], "Madrid")
        self.assertTrue(v["ATL"]["neutral"] and v["CIN"]["neutral"])
        self.assertEqual(v["ATL"]["kickoff"], "2026-11-08T14:30Z")
        self.assertNotIn("WAS", v)
        self.assertEqual(v["WSH"]["venue_id"], "3719")
        self.assertEqual(v["LAR"]["venue_id"], "3719")  # not SoFi
        self.assertEqual(v["JAX"]["state"], "post")
        self.assertEqual(v["BAL"]["kickoff"], "2026-11-06T01:15Z")
        with self.assertRaises(RuntimeError):
            sources.venues_from_scoreboard({"week": {"number": 8}, "events": [{}]}, 9)
        with self.assertRaises(RuntimeError):
            sources.venues_from_scoreboard({"week": {"number": 9}, "events": []}, 9)


def _player(pid, name, pos, team, stats=None, inj=None):
    return pid, dict(full_name=name, position=pos, team=team, injury_status=inj), dict(
        player_id=pid, team=team, stats=stats or {}, player=dict(position=pos, injury_status=inj))


def _league(scoring, starters, players, proj, games, wx, prev=None, extra_roster=None, fp=None, kicker_props=None, props=None, yahoo=None):
    rp = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF"]
    me_players = list(players)
    rost = [dict(owner_id="user", roster_id=1, starters=starters, players=me_players, reserve=[],
                 settings=dict(wins=4, losses=4, fpts=100, fpts_decimal=0))]
    if extra_roster:
        rost.append(dict(owner_id="other", roster_id=2, starters=["0"] * len(rp), players=list(extra_roster), reserve=[],
                         settings=dict(wins=4, losses=4, fpts=90, fpts_decimal=0)))
    else:
        rost.append(dict(owner_id="other", roster_id=2, starters=["0"] * len(rp), players=["zz"], reserve=[],
                         settings=dict(wins=4, losses=4, fpts=90, fpts_decimal=0)))
    bundle = dict(
        league=dict(name="Synthetic", league_id="L", season="2026", total_rosters=12, roster_positions=rp + ["BN"] * 6,
                    scoring_settings=scoring, settings=dict(reserve_slots=1)),
        rosters=rost,
        users=[dict(user_id="user", display_name="Me"), dict(user_id="other", display_name="Them")],
        matchups=[dict(roster_id=1, matchup_id=1), dict(roster_id=2, matchup_id=1)])
    ctx = dict(week=9, players={pid: info for pid, info, _e in proj}, proj={pid: e for pid, _i, e in proj},
               stats={}, games=games, wx=wx, kicker_props=kicker_props)
    if fp is None:
        fp = build.FPRanks({"k": [{"player_name": "Starter Sample", "rank_ecr": 4, "player_team_id": "MIN"}]})
    return build.build_league(ctx, bundle, "user", props, fp, "half-point-ppr-flex", prev or {}, yahoo=yahoo)


class Kickers(unittest.TestCase):
    def _world(self):
        proj = []
        games = {}
        # starter and bench
        proj.append(_player("k-me", "Starter Sample", "K", "MIN", dict(xpm=3)))
        proj.append(_player("k-bn", "Bench Sample", "K", "TEN", dict(xpm=1)))
        games["MIN"] = ({"status": "pre_game"}, "vs", "BUF", "Mon")
        # excluded
        proj.append(_player("k-other", "Other Roster", "K", "KC", dict(xpm=100)))
        proj.append(_player("k-out", "Out Sample", "K", "GB", dict(xpm=99), "Out"))
        proj.append(_player("k-dbt", "Doubt Sample", "K", "DET", dict(xpm=98), "Doubtful"))
        proj.append(_player("k-done", "Played Sample", "K", "BAL", dict(xpm=97)))
        proj.append(_player("k-bye", "Bye Sample", "K", "PIT", dict(xpm=96)))
        games["KC"] = ({"status": "pre_game"}, "vs", "NYJ", "Sun")
        games["GB"] = ({"status": "pre_game"}, "at", "MIN", "Sun")
        games["DET"] = ({"status": "pre_game"}, "at", "MIA", "Sun")
        games["BAL"] = ({"status": "complete"}, "vs", "JAX", "Thu")
        # 12 available, xpm 20..9
        for i, xp in enumerate(range(20, 8, -1)):
            team = "T%d" % i
            proj.append(_player("k-fa-%d" % xp, "Fa%d Sample" % xp, "K", team, dict(xpm=xp)))
            games[team] = ({"status": "pre_game"}, "vs", "AAA", "Sun")
        # one available whose Sleeper team code is WAS; weather is stored under WSH
        proj.append(_player("k-was", "Was Sample", "K", "WAS", dict(xpm=15.5)))
        games["WAS"] = ({"status": "pre_game"}, "vs", "LAR", "Sun")
        wx = {"MIN": "(dome)", "WSH": "51\u00b0F, 9 mph, Clear", "T0": "40\u00b0F, 12 mph, Snow"}
        starters = ["0", "0", "0", "0", "0", "0", "0", "k-me", "0"]
        players = ["k-me", "k-bn"]
        d = _league(ZBT, starters, players, proj, games, wx, extra_roster=["k-other"])
        return d

    def test_ten_relevant_kickers_and_no_invented_props(self):
        buf = []
        real = sources.log
        sources.log = lambda *a: buf.append(" ".join(str(x) for x in a))
        try:
            d = self._world()
        finally:
            sources.log = real
        text = "\n".join(buf)
        self.assertNotIn("Starter Sample", text)
        self.assertNotIn("Fa20 Sample", text)
        ks = d["KICKERS"]
        self.assertEqual(len(ks), 10)
        self.assertEqual([r["name"] for r in ks], [
            "Starter Sample", "Bench Sample", "Fa20 Sample", "Fa19 Sample", "Fa18 Sample", "Fa17 Sample",
            "Fa16 Sample", "Was Sample", "Fa15 Sample", "Fa14 Sample"])
        banned = {"Other Roster", "Out Sample", "Doubt Sample", "Played Sample", "Bye Sample", "Fa13 Sample", "Fa9 Sample"}
        self.assertTrue(banned.isdisjoint({r["name"] for r in ks}))
        was = next(r for r in ks if r["name"] == "Was Sample")
        self.assertEqual(was["wx"], "51\u00b0F, 9 mph, Clear")
        self.assertNotIn("(dome)", was["wx"])
        self.assertTrue(all(r["pp"] is None for r in ks))
        self.assertTrue(all(r["fg"] == build.DASH and r["kp"] == build.DASH for r in ks))
        self.assertEqual(ks[0]["fp"], "K4")
        self.assertEqual(ks[2]["fp"], build.DASH)
        self.assertEqual(ks[0]["wx"], "(dome)")
        self.assertEqual(ks[1]["status"], "Bye")
        self.assertEqual(ks[1]["wx"], "Bye")
        self.assertAlmostEqual(ks[0]["pn"], 3.0)  # xpm 3 * ZBT xpm 1
        tiny = _league(ZBT, ["0", "0", "0", "0", "0", "0", "0", "0", "0"], [], [
            _player("a", "Only Sample", "K", "GB", dict(xpm=4)),
        ], {"GB": ({"status": "pre_game"}, "vs", "MIN", "Sun")}, {"GB": "40\u00b0F, 5 mph, Clear"})
        self.assertEqual([r["name"] for r in tiny["KICKERS"]], ["Only Sample"])
        empty = build.build_league(
            dict(week=9, players={}, proj={}, stats={}, games={}, wx={}),
            _bundle_empty(), "user", None, None, "ppr-flex", {})
        self.assertEqual(empty["KICKERS"], [])

    def test_previous_weather_kept_only_when_this_fetch_failed(self):
        proj = [_player("k", "Keep Sample", "K", "GB", dict(xpm=4))]
        games = {"GB": ({"status": "pre_game"}, "vs", "MIN", "Sun")}
        prev = {("Keep Sample", "GB"): {"fp": "K9", "wx": "old forecast"}}
        class Down:
            def lookup(self, page, row):
                return None
        kept = _league(ZBT, ["0"] * 8 + ["k"], ["k"], proj, games, {"GB": None}, prev, fp=Down())
        self.assertEqual(kept["KICKERS"][0]["wx"], "old forecast")
        self.assertEqual(kept["KICKERS"][0]["fp"], "K9")
        fresh = _league(ZBT, ["0"] * 8 + ["k"], ["k"], proj, games, {"GB": "no forecast"}, prev)
        self.assertEqual(fresh["KICKERS"][0]["wx"], "no forecast")
        # a failed kicker feed keeps the previous over/under; a live feed with no line does not
        prev_line = {("Keep Sample", "GB"): {"fp": "K9", "wx": "old forecast", "pp": 6.5, "fg": "1.5", "kp": "7.5"}}
        kept_line = _league(ZBT, ["0"] * 8 + ["k"], ["k"], proj, games, {"GB": "40\u00b0F, 5 mph, Clear"}, prev_line)
        self.assertEqual(kept_line["KICKERS"][0]["fg"], "1.5")
        self.assertAlmostEqual(kept_line["KICKERS"][0]["pp"], 6.5)
        stats = dict(fgm_20_29=1.0, fgm_40_49=1.0, xpm=2.0)
        proj[0][2]["stats"] = stats
        book = build.KickerProps([{"name": "Keep Sample", "team": "GB", "fg": 1.0, "kp": 6.0}])
        posted = _league(ZBT, ["0"] * 8 + ["k"], ["k"], proj, games, {"GB": "40\u00b0F, 5 mph, Clear"}, prev_line,
                         kicker_props=book)
        self.assertEqual(posted["KICKERS"][0]["fg"], "1")
        self.assertEqual(posted["KICKERS"][0]["kp"], "6")
        self.assertAlmostEqual(posted["KICKERS"][0]["pp"], build.kicker_implied(ZBT, stats, 1.0, 6.0))
        cleared = _league(ZBT, ["0"] * 8 + ["k"], ["k"], proj, games, {"GB": "40\u00b0F, 5 mph, Clear"}, prev_line,
                          kicker_props=build.KickerProps([]))
        self.assertEqual(cleared["KICKERS"][0]["fg"], build.DASH)
        self.assertIsNone(cleared["KICKERS"][0]["pp"])

    def test_lineup_rule_and_quick_read(self):
        low = _player("k1", "Low Sample", "K", "MIN", dict(xpm=4))
        high = _player("k2", "High Sample", "K", "GB", dict(xpm=8))
        free = _player("k3", "Free Sample", "K", "IND", dict(xpm=9))
        games = {"MIN": ({"status": "pre_game"}, "vs", "BUF", "Mon"),
                 "GB": ({"status": "pre_game"}, "at", "MIN", "Sun"),
                 "IND": ({"status": "pre_game"}, "vs", "DAL", "Sun")}
        d = _league(ZBT, ["0"] * 7 + ["k1", "0"], ["k1", "k2"], [low, high, free], games,
                    {"MIN": "(dome)", "GB": "40\u00b0F, 8 mph, Clear", "IND": "49\u00b0F, 7 mph, Clear (roof ?)"})
        self.assertFalse(d["meta"]["lineup"]["ok"])
        self.assertTrue(any("High Sample" in s and "Low Sample" in s for s in d["meta"]["lineup"]["swaps"]))
        bullet = [b for b in build.quick_read(d) if "kicker" in b.lower()]
        self.assertTrue(bullet and "No kicker prop was posted" in bullet[0] and "Free Sample" in bullet[0])
        for r in d["STARTERS"] + d["BENCH"]:
            if r["name"] == "Low Sample":
                r["pp"] = 10
            if r["name"] == "High Sample":
                r["pp"] = 8
        chk = build.lineup_check(d["STARTERS"], d["BENCH"], ["QB", "RB1", "RB2", "WR1", "WR2", "TE", "FLEX", "K", "DEF"],
                                  ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF"], ["0"] * 7 + ["k1", "0"])
        self.assertFalse(any("High Sample" in s for s in chk["swaps"]))

    def test_lineup_swap_respects_slot_eligibility(self):
        # SpaceX FF 2026: Antonio Williams (WR, 10.9) cannot replace HOU D/ST (4.5).
        # The legal upgrades are Williams over Breece Hall (9.4) via FLEX, and CLE D/ST (8.5) over HOU.
        def row(slot, name, pos, pn, pp=None, status="Healthy"):
            return dict(slot=slot, name=name, pos=pos, pn=pn, pp=pp, status=status)

        labels = ["QB", "RB1", "RB2", "WR1", "WR2", "TE", "FLEX", "K", "DEF"]
        rp = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF"]
        st = [
            row("QB", "QB Sample", "QB", 20.0),
            row("RB1", "RB One", "RB", 15.0),
            row("RB2", "RB Two", "RB", 12.0),
            row("WR1", "WR One", "WR", 14.0),
            row("WR2", "WR Two", "WR", 11.0),
            row("TE", "TE Sample", "TE", 10.0),
            row("FLEX", "Breece Hall", "RB", 9.4),
            row("K", "K Sample", "K", 8.0),
            row("DEF", "HOU D/ST", "DEF", 4.5),
        ]
        bn = [
            row("BN", "Antonio Williams", "WR", 10.9),
            row("BN", "CLE D/ST", "DEF", 8.5),
        ]
        chk = build.lineup_check(st, bn, labels, rp, ["qb", "rb1", "rb2", "wr1", "wr2", "te", "hall", "k", "hou"])
        self.assertFalse(chk["ok"])
        self.assertIn("start Antonio Williams (10.9) over Breece Hall (9.4)", chk["swaps"])
        self.assertIn("start CLE D/ST (8.5) over HOU D/ST (4.5)", chk["swaps"])
        self.assertFalse(any("Antonio Williams" in s and "HOU" in s for s in chk["swaps"]))
        self.assertEqual(len(chk["swaps"]), 2)


def _bundle_empty():
    rp = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF"]
    return dict(
        league=dict(name="Synthetic", league_id="L", season="2026", total_rosters=12, roster_positions=rp + ["BN"],
                    scoring_settings=ZBT, settings=dict(reserve_slots=0)),
        rosters=[dict(owner_id="user", roster_id=1, starters=["0"] * len(rp), players=[], reserve=[],
                      settings=dict(wins=0, losses=0, fpts=0, fpts_decimal=0))],
        users=[dict(user_id="user", display_name="Me")], matchups=[])


class Text(unittest.TestCase):
    def test_notes_asof_caption_and_canon(self):
        notes = " ".join(build.notes_for([], None, 9))
        self.assertIn("Open-Meteo", notes)
        self.assertIn("(dome)", notes)
        self.assertIn("(roof ?)", notes)
        self.assertIn("PrizePicks", notes)
        self.assertIn("two-way over/under", notes)
        self.assertIn("Quarterbacks", notes)
        self.assertIn("pass_td", notes)
        self.assertIn("pass_int", notes)
        self.assertIn("Tight ends", notes)
        self.assertIn("TE reception premium", notes)
        self.assertNotIn("Fieldwork does not post kicker props", notes)
        self.assertIn("50-59", notes)
        cap = build.waiver_caption([{"pos": "WR"}, {"pos": "RB"}])
        self.assertIn("Weather is the kickoff forecast", cap)
        self.assertIn("weather as of", build.asof_text({"weather_asof": "2026-11-08T18:00:00Z"}))
        self.assertIn("weather not available", build.asof_text({}))
        self.assertIn("Yahoo ranks not available", build.asof_text({}))
        self.assertIn("Yahoo ranks as of", build.asof_text({"yahoo_asof": "2026-11-08T18:00:00Z"}))
        self.assertIn("Yahoo rank", notes)
        self.assertIn("Yahoo Sports", notes)
        self.assertIn("Yahoo (4/5)", notes)
        self.assertIn("at least three", notes)
        d = {"META": {"asof": "a", "generated": "b", "sources": {"weather_asof": "c"}, "week": 9},
             "STARTERS": [], "BENCH": [], "WAIVER": [], "DEFENSE": [], "KICKERS": [{"name": "A", "wx": "(dome)"}]}
        c1 = update.canon(d)
        d["META"]["asof"] = "changed"
        self.assertEqual(update.canon(d), c1)
        d["KICKERS"][0]["wx"] = "Bye"
        self.assertNotEqual(update.canon(d), c1)


class Pages(unittest.TestCase):
    def test_all_four_leagues_main_and_standalone(self):
        pages = {"index.html": ["best", "zbt", "oops", "spacex"], "best-league.html": ["best"],
                 "zbt.html": ["zbt"], "oopsilons.html": ["oops"], "spacex-ff.html": ["spacex"]}
        for fn, keys in pages.items():
            text = (ROOT / fn).read_text()
            for k in keys:
                self.assertIn('id="%s-kickers"' % k, text)
                self.assertIn('id="%s-t-kick"' % k, text)
                self.assertIn('id="%s-qbs"' % k, text)
                self.assertIn('id="%s-t-qb"' % k, text)
                self.assertIn("Waiver QBs", text)
                self.assertIn('id="%s-tes"' % k, text)
                self.assertIn('id="%s-t-te"' % k, text)
                self.assertIn("Waiver TEs", text)
                self.assertLess(text.find('id="%s-kickers"' % k), text.find('id="%s-qbs"' % k))
                self.assertLess(text.find('id="%s-qbs"' % k), text.find('id="%s-tes"' % k))
                self.assertLess(text.find('id="%s-tes"' % k), text.find('id="%s-starters"' % k))
                self.assertIn('id="%s-view-report" hidden' % k, text)
                if k in ("best", "oops"):
                    self.assertIn('id="%s-keepers"' % k, text)
                    self.assertIn('id="%s-t-keep"' % k, text)
                    self.assertLess(text.find('id="%s-waivers"' % k), text.find('id="%s-keepers"' % k))
                    self.assertLess(text.find('id="%s-keepers"' % k), text.find('id="%s-league-setup"' % k))
                else:
                    self.assertNotIn('id="%s-keepers"' % k, text)
                    self.assertNotIn('id="%s-t-keep"' % k, text)
            self.assertIn("(dome)", text)
            self.assertIn("(roof ?)", text)
        idx = (ROOT / "index.html").read_text()
        i = idx.find('id="best-subtabs"')
        chunk = idx[i:i + 400]
        self.assertLess(chunk.find('data-v="power"'), chunk.find('data-v="podcast"'))
        self.assertLess(chunk.find('data-v="podcast"'), chunk.find('data-v="report"'))
        self.assertIn('data-v="power" aria-selected="true"', chunk)
        js = (ROOT / "report-core.js").read_text()
        self.assertIn("KICKERS", js)
        self.assertIn("QBS", js)
        self.assertIn("TES", js)
        self.assertIn("Pass yds line", js)
        self.assertIn("Rec yds line", js)
        self.assertIn("Weather", js)
        self.assertIn("Yahoo rank", js)
        self.assertIn("p.yh", js)
        self.assertIn("d.TES||[]", js)
        self.assertNotIn("odds", js)
        for fn in pages:
            self.assertIn("Yahoo rank", (ROOT / fn).read_text())

    def test_render_script(self):
        r = subprocess.run(["node", str(ROOT / "tools" / "test_render.js")], cwd=str(ROOT), capture_output=True, text=True)
        if r.returncode != 0:
            self.fail(r.stdout + "\n" + r.stderr)


class Privacy(unittest.TestCase):
    def test_production_reports_stay_encrypted(self):
        self.assertEqual(seal.main(["seal.py", "verify"]), 0)
        for fn in seal.FILES:
            text = (ROOT / fn).read_text(encoding="utf-8")
            self.assertTrue(seal.is_sealed(text), fn)
            self.assertNotIn("window.REPORTS", text)

    def test_synthetic_password_round_trip_is_not_the_production_lock(self):
        pw = "synthetic-fixture-only"
        ks = os.urandom(16)
        lock = {"ks": seal._s(ks), "iter": seal.ITER}
        key = seal.Key(pw, lock)
        lock["check"] = key.seal_blob("CHECK", "fh-ok")
        key = seal.Key(pw, lock)
        with self.assertRaises(seal.SealError):
            seal.Key("not-the-password", lock)
        obj = {"META": {"week": 9, "title": "Synthetic"}, "STARTERS": [], "BENCH": [], "WAIVER": [], "DEFENSE": [],
               "KICKERS": [{"name": "WaiverTargetZZZ", "team": "GB", "wx": "(dome)", "pp": None}],
               "KEEPERS": [{"name": "KeeperTargetZZZ", "owner": "North Sample", "value": 1.0}]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "best-league-report.js"
            key.write(str(path), "REPORTS.best", obj)
            raw = path.read_bytes()
            self.assertNotIn(b"WaiverTargetZZZ", raw)
            self.assertNotIn(b"KeeperTargetZZZ", raw)
            self.assertIn(b"window.LOCKED", raw)
            slot, got = key.open_text(path.read_text(encoding="utf-8"))
            self.assertEqual(slot, "REPORTS.best")
            self.assertEqual(got["KICKERS"][0]["wx"], "(dome)")
        self.assertTrue((ROOT / "tools" / "lock.json").exists())


class Keepers(unittest.TestCase):
    def test_cost_rules(self):
        self.assertEqual(keepers.keep_cost(5), (3, "Rd 5"))
        self.assertEqual(keepers.keep_cost(15), (9, "Rd 15"))
        self.assertEqual(keepers.keep_cost(11), (9, "Rd 11"))
        self.assertEqual(keepers.keep_cost(1), (None, "early"))
        self.assertEqual(keepers.keep_cost(2), (None, "early"))
        self.assertEqual(keepers.keep_cost(3), (1, "Rd 3"))
        self.assertEqual(keepers.keep_cost(4), (2, "Rd 4"))
        self.assertEqual(keepers.keep_cost(None), (9, "Waiver"))
        self.assertEqual(keepers.keep_cost(0), (None, None))
        self.assertEqual(keepers.keep_cost("nope"), (None, None))

    def test_third_round_is_a_first_and_a_defense_is_omitted(self):
        players, proj, picks = {}, [], []
        for i in range(20):
            pid = "e%02d" % i
            players[pid] = {"full_name": "Early %02d" % i, "position": "WR", "team": "GB"}
            proj.append({"player_id": pid, "team": "GB", "player": {"position": "WR", "full_name": "Early %02d" % i},
                         "stats": {"gp": 17, "rec_yd": (30 - i) * 17 / 0.1, "adp_half_ppr": i + 1}})
        players["def"] = {"full_name": "GB D/ST", "position": "DEF", "team": "GB"}
        proj.append({"player_id": "def", "team": "GB", "player": {"position": "DEF", "full_name": "GB D/ST"},
                     "stats": {"gp": 1, "sack": 51, "adp_half_ppr": 10}})
        users = [{"user_id": "u1", "metadata": {"team_name": "North Sample"}}]
        rosters = [{"roster_id": 1, "owner_id": "u1", "players": ["e00", "e01", "e02", "def"]}]
        drafts = [{"season": "2026", "rounds": 15, "picks": [
            {"player_id": "e00", "round": 1, "is_keeper": False},
            {"player_id": "e01", "round": 2, "is_keeper": False},
            {"player_id": "e02", "round": 3, "is_keeper": False},
            {"player_id": "def", "round": 15, "is_keeper": False},
        ]}]
        ros = {"players": [
            {"player_name": "Early 00", "player_team_id": "GB", "rank_ecr": 5, "pos_rank": "WR2"},
            {"player_name": "Early 01", "player_team_id": "GB", "rank_ecr": 8, "pos_rank": "WR4"},
            {"player_name": "Early 02", "player_team_id": "GB", "rank_ecr": 12, "pos_rank": "WR6"},
            {"player_name": "GB D/ST", "player_team_id": "GB", "rank_ecr": 1, "pos_rank": "DEF1"},
        ]}
        pack = keepers.build(_bundle([], users, rosters), {"proj": proj, "stats": [], "ros": {keepers.ROS_HALF: ros}},
                             players, drafts=drafts)
        by = {r["name"]: r for r in pack["rows"]}
        self.assertEqual(set(by), {"Early 02"})
        self.assertEqual(by["Early 02"]["cost"], 1)
        self.assertEqual(by["Early 02"]["how"], "Rd 3")
        self.assertAlmostEqual(by["Early 02"]["value"], keepers.round_anchor(1, 12) - 12)
        early = {p["name"]: p["round"] for p in pack["meta"]["early"]}
        self.assertEqual(early, {"Early 00": 1, "Early 01": 2})
        self.assertNotIn("GB D/ST", by)
        self.assertNotIn("GB D/ST", early)
        self.assertEqual(pack["meta"]["ineligible"], [])

    def test_two_year_rule_is_not_a_hardcoded_name(self):
        # Jaxon Smith-Njigba kept only in 2026 is still eligible. A different player kept
        # in both 2025 and 2026 is not. The name does not decide it.
        one = [{"season": "2026", "picks": [{"player_id": "jsn", "round": 5, "is_keeper": True}]}]
        both = [
            {"season": "2026", "picks": [{"player_id": "other", "round": 4, "is_keeper": True}]},
            {"season": "2025", "picks": [{"player_id": "other", "round": 6, "is_keeper": True}]},
        ]
        gap = [
            {"season": "2026", "picks": [{"player_id": "gap", "round": 9, "is_keeper": False}]},
            {"season": "2025", "picks": [{"player_id": "gap", "round": 4, "is_keeper": True}]},
            {"season": "2024", "picks": [{"player_id": "gap", "round": 6, "is_keeper": True}]},
        ]
        self.assertTrue(keepers.eligible(keepers.kept_seasons(one, "jsn"), 2027))
        self.assertFalse(keepers.eligible(keepers.kept_seasons(both, "other"), 2027))
        self.assertTrue(keepers.eligible(keepers.kept_seasons(gap, "gap"), 2027))
        self.assertEqual(keepers.kept_seasons(one, "jsn"), {2026})
        self.assertEqual(keepers.years_left(keepers.kept_seasons(one, "jsn"), 2027), 1)
        self.assertEqual(keepers.years_left(keepers.kept_seasons(both, "other"), 2027), 0)
        self.assertEqual(keepers.years_left(keepers.kept_seasons(gap, "gap"), 2027), 2)

    def test_years_left_uses_only_the_last_two_keeper_seasons(self):
        def drafts(*flags):
            # flags: (season, is_keeper) for player "a"
            return [{"season": season, "picks": [{"player_id": "a", "round": 8, "is_keeper": kept}]}
                    for season, kept in flags]

        def left(rows):
            return keepers.years_left(keepers.kept_seasons(rows, "a"), 2027)

        self.assertEqual(left([]), 2)
        self.assertEqual(left(drafts(("2026", False), ("2025", False))), 2)
        self.assertEqual(left(drafts(("2025", True))), 2)
        self.assertEqual(left(drafts(("2024", True), ("2025", True), ("2026", False))), 2)
        self.assertEqual(left(drafts(("2026", True))), 1)
        self.assertEqual(left(drafts(("2026", True), ("2024", True))), 1)
        self.assertEqual(left(drafts(("2026", True), ("2025", True))), 0)
        self.assertEqual(left(drafts(("2026", True), ("2025", True), ("2024", True))), 0)
        # Sleeper leaves is_keeper null on a normal pick. That is not a keeper year.
        self.assertEqual(keepers.kept_seasons(
            [{"season": "2026", "picks": [{"player_id": "a", "round": 4, "is_keeper": None}]}], "a"), set())
        self.assertEqual(left([{"season": "2026", "picks": [{"player_id": "a", "round": 4, "is_keeper": None}]}]), 2)
        self.assertIsNone(keepers.years_left({2025, 2026}, "season"))
        self.assertTrue(keepers.eligible(set(), 2027))
        self.assertFalse(keepers.eligible({2025, 2026}, 2027))

    def test_ranked_rows_carry_one_or_two_years_left(self):
        players = {
            "fresh": {"full_name": "Fresh Keeper", "position": "WR", "team": "GB"},
            "once": {"full_name": "Once Keeper", "position": "WR", "team": "KC"},
            "reset": {"full_name": "Reset Keeper", "position": "RB", "team": "DET"},
            "twice": {"full_name": "Twice Keeper", "position": "WR", "team": "SEA"},
        }
        proj = []
        for pid, adp in (("fresh", 10), ("once", 12), ("reset", 20), ("twice", 8)):
            proj.append({"player_id": pid, "team": players[pid]["team"],
                         "player": {"position": players[pid]["position"], "full_name": players[pid]["full_name"]},
                         "stats": {"adp_half_ppr": adp}})
        users = [{"user_id": "u1", "metadata": {"team_name": "North Sample"}}]
        rosters = [{"roster_id": 1, "owner_id": "u1", "players": list(players)}]
        drafts = [
            {"season": "2026", "rounds": 15, "picks": [
                {"player_id": "fresh", "round": 10, "is_keeper": False},
                {"player_id": "once", "round": 8, "is_keeper": True},
                {"player_id": "reset", "round": 9, "is_keeper": False},
                {"player_id": "twice", "round": 6, "is_keeper": True},
            ]},
            {"season": "2025", "rounds": 15, "picks": [
                {"player_id": "once", "round": 10, "is_keeper": False},
                {"player_id": "reset", "round": 11, "is_keeper": True},
                {"player_id": "twice", "round": 8, "is_keeper": True},
            ]},
        ]
        pack = keepers.build(_bundle([], users, rosters), {"proj": proj, "stats": [], "ros": {}}, players, drafts=drafts)
        by = {r["name"]: r for r in pack["rows"]}
        self.assertEqual(by["Fresh Keeper"]["years_left"], 2)
        self.assertEqual(by["Once Keeper"]["years_left"], 1)
        self.assertEqual(by["Reset Keeper"]["years_left"], 2)
        self.assertNotIn("Twice Keeper", by)
        self.assertIn("Twice Keeper", {p["name"] for p in pack["meta"]["ineligible"]})
        self.assertTrue(all(r["years_left"] in (1, 2) for r in pack["rows"]))
        self.assertTrue(all("years_left" not in p for p in pack["meta"]["ineligible"]))

    def test_this_years_round_includes_a_keeper_slot(self):
        drafts = [
            {"season": "2026", "picks": [{"player_id": "a", "round": 8, "is_keeper": True}]},
            {"season": "2025", "picks": [{"player_id": "a", "round": 10, "is_keeper": False}]},
        ]
        self.assertEqual(keepers.draft_round(drafts, "a", "2026"), 8)
        self.assertEqual(keepers.keep_cost(8), (6, "Rd 8"))
        self.assertIsNone(keepers.draft_round(drafts, "waiver", "2026"))

    def test_round_value_window_matches_the_draft_prior(self):
        self.assertEqual(keepers.round_anchor(1, 12), 6)
        self.assertEqual(keepers.round_anchor(5, 12), 54)
        self.assertEqual(keepers.round_anchor(9, 12), 102)
        values = list(range(20))
        self.assertEqual(keepers.adp_window(values, 1), [0, 1, 2, 3])
        self.assertEqual(keepers.adp_window(values, 6), [2, 3, 4, 5, 6, 7, 8])
        self.assertAlmostEqual(keepers.round_baseline(values, 12, 1), sum(range(2, 9)) / 7)

    def test_blend_and_scoring(self):
        # gp 7, actual 18, projection 10 -> regressed 14. Rank-implied 14 -> expected 14.
        self.assertAlmostEqual(keepers.blend_expected(18, 7, 10, 14), 14)
        # no rest-of-season point value: the regressed number stands.
        self.assertAlmostEqual(keepers.blend_expected(12, 8, 10, None), (8 * 12 + 7 * 10) / 15)
        self.assertIsNone(keepers.blend_expected(None, None, None, None))
        stats = {"rec": 4, "rec_yd": 40}
        self.assertAlmostEqual(keepers.fantasy_points({"rec": 0.5, "rec_yd": 0.1}, stats, "WR"), 6)
        self.assertAlmostEqual(keepers.fantasy_points({"rec": 1.0, "rec_yd": 0.1}, stats, "WR"), 8)
        # a defense season line is published with gp 1; that must not become 100 points per game
        self.assertAlmostEqual(keepers.projection_ppg({"sack": 1}, {"sack": 51, "gp": 1}, "DEF"), 3)
        self.assertAlmostEqual(keepers.projection_ppg({"rec_yd": 0.1}, {"rec_yd": 170, "gp": 17}, "WR"), 1)
        # Higgins-like: rest-of-season rank 17, kept at a 2nd (middle pick 18) -> about zero.
        # Coleman-like: rank 28, kept at a 7th (middle pick 78) -> a large discount.
        higgins = keepers.adp_discount(17, 2, 12)
        coleman = keepers.adp_discount(28, 7, 12)
        self.assertAlmostEqual(higgins, 1)
        self.assertAlmostEqual(coleman, 50)
        self.assertGreater(coleman, higgins)
        # Sleeper's published ADP (Higgins 39.6, Coleman 145.3) would rank Higgins ahead.
        self.assertLess(keepers.adp_discount(145.3, 7, 12), keepers.adp_discount(39.6, 2, 12))

    def test_history_notes_document_conflicts_without_names(self):
        drafts = [
            {"season": "2026", "rounds": 15, "picks": [
                {"player_id": "pid-a", "round": 12, "is_keeper": True},
                {"player_id": "pid-b", "round": 12, "is_keeper": True},
                {"player_id": "pid-c", "round": 8, "is_keeper": True},
            ]},
            {"season": "2025", "rounds": 15, "picks": [
                {"player_id": "pid-c", "round": 10, "is_keeper": True},
                {"player_id": "pid-a", "round": 14, "is_keeper": False},
            ]},
        ]
        notes = " ".join(keepers.history_notes(drafts, "2026", {"draft_rounds": 3, "max_keepers": 2}))
        self.assertIn("draft_rounds is 3", notes)
        self.assertIn("15 rounds", notes)
        self.assertIn("max_keepers is 2", notes)
        self.assertIn("dropped by 2 in 1 of 1", notes)
        self.assertIn("as late as round 12", notes)
        self.assertIn("round 12", notes)
        for word in ("pid-a", "pid-b", "pid-c"):
            self.assertNotIn(word, notes)

    def test_missing_draft_does_not_invent_waiver_costs(self):
        pack = keepers.build(_bundle(["p1"]), {"proj": [], "stats": [], "ros": {}},
                             {"p1": {"full_name": "Pat Sample", "position": "WR", "team": "GB"}}, drafts=[])
        self.assertEqual(pack["rows"], [])
        self.assertIn("not guessed", " ".join(pack["meta"]["notes"]))
        self.assertEqual(pack["meta"]["ineligible"], [])

    def test_table_ranks_value_and_drops_two_year_keepers(self):
        pack = _keeper_pack()
        rows = pack["rows"]
        by = {r["name"]: r for r in rows}
        self.assertEqual(len(rows), 24)
        self.assertEqual(rows[0]["name"], "Player 010")
        self.assertEqual(rows[0]["cost"], 9)
        self.assertEqual(rows[0]["how"], "Rd 15")
        self.assertAlmostEqual(by["Player 010"]["value"], 101)
        self.assertNotIn("Player 001", by)
        early = {p["name"]: p for p in pack["meta"]["early"]}
        self.assertEqual(early["Player 001"]["round"], 1)
        self.assertEqual(early["Player 001"]["owner"], "South Sample")
        self.assertNotIn("Player 001", {p["name"] for p in pack["meta"]["ineligible"]})
        self.assertEqual(by["Waiver Add"]["cost"], 9)
        self.assertEqual(by["Waiver Add"]["how"], "Waiver")
        self.assertEqual(by["Player 008"]["cost"], 6)
        self.assertEqual(by["Player 008"]["how"], "Rd 8")
        self.assertEqual(by["Player 008"]["years_left"], 1)
        self.assertEqual(by["Player 010"]["years_left"], 2)
        self.assertEqual(by["Waiver Add"]["years_left"], 2)
        self.assertTrue(all(r["years_left"] in (1, 2) for r in rows))
        self.assertNotIn("Jaxon Smith-Njigba", by)
        self.assertNotIn("Casey Keeper", by)
        inn = {p["name"]: p for p in pack["meta"]["ineligible"]}
        self.assertEqual(set(inn), {"Jaxon Smith-Njigba", "Casey Keeper"})
        self.assertIn(2025, inn["Jaxon Smith-Njigba"]["seasons"])
        self.assertIn(2026, inn["Jaxon Smith-Njigba"]["seasons"])
        self.assertEqual(inn["Jaxon Smith-Njigba"]["owner"], "North Sample")
        blob = " ".join(pack["meta"]["notes"])
        self.assertIn("dropped by 2", blob)
        self.assertNotIn("Jaxon", blob)
        self.assertNotIn("Casey", blob)
        self.assertEqual([r["rk"] for r in rows], list(range(1, 25)))
        self.assertTrue(all("you" not in (r["owner"] or "").lower() for r in rows))

    def test_only_best_and_oops_are_keeper_leagues(self):
        self.assertTrue(keepers.enabled("best") and keepers.enabled("oops"))
        self.assertFalse(keepers.enabled("zbt") or keepers.enabled("spacex"))
        self.assertIsNone(keepers.extra_note("zbt"))
        self.assertIsNone(keepers.extra_note("spacex"))
        self.assertIn("previous two seasons", keepers.extra_note("best"))
        self.assertIn("Years left is 2", keepers.extra_note("best"))
        self.assertIn("3rd-round", keepers.extra_note("best"))
        self.assertIn("Defenses are not keepers", keepers.extra_note("best"))
        self.assertIn("Years left", (ROOT / "report-core.js").read_text())
        self.assertIn("Years left is 2", (ROOT / "best-league.html").read_text())
        self.assertIn("Years left is 2", (ROOT / "oopsilons.html").read_text())
        self.assertEqual((ROOT / "index.html").read_text().count("Years left is 2"), 2)
        self.assertNotIn("Years left", (ROOT / "zbt.html").read_text())
        self.assertNotIn("Years left", (ROOT / "spacex-ff.html").read_text())
        self.assertEqual(keepers.ros_page({"rec": 0.5}), "ros-half-point-ppr-overall")
        self.assertEqual(keepers.ros_page({"rec": 1}), "ros-ppr-overall")
        self.assertIsNone(keepers.ros_page({"rec": 0}))
        self.assertIn("KEEPERS", update.GROUPS)
        src = (ROOT / "tools" / "update.py").read_text()
        self.assertIn("keepers.enabled", src)

    def test_reserve_and_taxi_count_as_rostered(self):
        self.assertEqual(keepers.roster_player_ids({"players": ["a"], "reserve": ["b"], "taxi": ["a", "c"]}), ["a", "b", "c"])

    def test_canon_sees_keeper_rows(self):
        d = {"META": {"week": 9}, "STARTERS": [], "BENCH": [], "WAIVER": [], "DEFENSE": [], "KICKERS": []}
        base = update.canon(d)
        d["KEEPERS"] = [{"name": "Synthetic", "value": 1}]
        self.assertNotEqual(update.canon(d), base)
        d["KEEPERS"] = []
        d["META"]["keepers"] = {"for_season": 2027}
        self.assertNotEqual(update.canon(d), base)
        d = {"META": {"week": 9}, "STARTERS": [], "BENCH": [], "WAIVER": [], "DEFENSE": [], "KICKERS": []}
        base = update.canon(d)
        d["QBS"] = [{"name": "Synthetic QB", "pp": 1}]
        self.assertNotEqual(update.canon(d), base)
        self.assertIn("QBS", update.GROUPS)
        d = {"META": {"week": 9}, "STARTERS": [], "BENCH": [], "WAIVER": [], "DEFENSE": [], "KICKERS": []}
        base = update.canon(d)
        d["TES"] = [{"name": "Synthetic TE", "pp": 1}]
        self.assertNotEqual(update.canon(d), base)
        self.assertIn("TES", update.GROUPS)


def _bundle(pids, users=None, rosters=None):
    if rosters is None:
        rosters = [{"roster_id": 1, "owner_id": "u1", "players": list(pids)}]
    if users is None:
        users = [{"user_id": "u1", "metadata": {"team_name": "North Sample"}, "display_name": "north"}]
    return {
        "league": {
            "league_id": "L", "season": "2026", "name": "Synthetic", "total_rosters": 12,
            "scoring_settings": {"rec": 0.5, "rec_yd": 0.1},
            "settings": {"max_keepers": 2, "draft_rounds": 15},
        },
        "rosters": rosters,
        "users": users,
    }


def _keeper_pack():
    """150 synthetic WRs. Interesting ids are rostered; two keepers are ineligible."""
    players, proj, stats, picks = {}, [], [], []
    for i in range(150):
        pid = "p%03d" % i
        ppg = 40 - i * 0.5
        players[pid] = {"full_name": "Player %03d" % i, "position": "WR", "team": "GB"}
        proj.append({"player_id": pid, "team": "GB", "player": {"position": "WR", "full_name": "Player %03d" % i},
                     "stats": {"gp": 17, "rec_yd": ppg * 17 / 0.1, "adp_half_ppr": i + 1}})
    players["waiver"] = {"full_name": "Waiver Add", "position": "WR", "team": "KC"}
    players["jsn"] = {"full_name": "Jaxon Smith-Njigba", "position": "WR", "team": "SEA"}
    players["casey"] = {"full_name": "Casey Keeper", "position": "RB", "team": "DET"}
    proj.append({"player_id": "waiver", "team": "KC", "player": {"position": "WR", "full_name": "Waiver Add"},
                 "stats": {"gp": 17, "rec_yd": 12 * 17 / 0.1}})

    def season_line(pid, perf, team):
        stats.append({"player_id": pid, "team": team, "stats": {"gp": 8, "rec_yd": perf * 8 / 0.1}})

    season_line("p010", 36, "GB")
    season_line("p001", 39, "GB")
    season_line("p008", 30, "GB")
    season_line("waiver", 18, "KC")
    season_line("jsn", 40, "SEA")
    fillers = ["p%03d" % i for i in range(100, 130)]
    north = ["p010", "waiver", "jsn"]
    south = ["p001", "p008", "casey"] + fillers
    users = [
        {"user_id": "u1", "metadata": {"team_name": "North Sample"}, "display_name": "north"},
        {"user_id": "u2", "metadata": {"team_name": "South Sample"}, "display_name": "south"},
    ]
    rosters = [
        {"roster_id": 1, "owner_id": "u1", "players": north},
        {"roster_id": 2, "owner_id": "u2", "players": south, "reserve": [], "taxi": []},
    ]
    picks_2026 = [
        {"player_id": "p010", "round": 15, "is_keeper": False, "roster_id": 1},
        {"player_id": "p001", "round": 1, "is_keeper": False, "roster_id": 9},
        {"player_id": "p008", "round": 8, "is_keeper": True, "roster_id": 2},
        {"player_id": "jsn", "round": 5, "is_keeper": True, "roster_id": 1},
        {"player_id": "casey", "round": 7, "is_keeper": True, "roster_id": 2},
    ]
    picks_2025 = [
        {"player_id": "jsn", "round": 7, "is_keeper": True, "roster_id": 1},
        {"player_id": "casey", "round": 9, "is_keeper": True, "roster_id": 2},
        {"player_id": "p008", "round": 10, "is_keeper": False, "roster_id": 2},
    ]
    drafts = [
        {"season": "2026", "rounds": 15, "picks": picks_2026},
        {"season": "2025", "rounds": 15, "picks": picks_2025},
    ]
    ros = {"players": [
        {"player_name": "Player 010", "player_team_id": "GB", "rank_ecr": 1, "pos_rank": "WR1"},
        {"player_name": "Player 001", "player_team_id": "GB", "rank_ecr": 20, "pos_rank": "WR12"},
        {"player_name": "Player 008", "player_team_id": "GB", "rank_ecr": 5, "pos_rank": "WR4"},
        {"player_name": "Waiver Add", "player_team_id": "KC", "rank_ecr": 2, "pos_rank": "WR2"},
        {"player_name": "Jaxon Smith-Njigba", "player_team_id": "SEA", "rank_ecr": 3, "pos_rank": "WR3"},
    ]}
    shared = {"proj": proj, "stats": stats, "ros": {keepers.ROS_HALF: ros}}
    return keepers.build(_bundle([], users, rosters), shared, players, drafts=drafts)


def write_fixture_page(dest):
    """Standalone synthetic page for a screenshot. Does not load any *-report.js."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "style.css", dest / "style.css")
    shutil.copy(ROOT / "report-core.js", dest / "report-core.js")
    data = json.loads((ROOT / "tools" / "fixtures" / "synthetic_week.json").read_text())
    html = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Synthetic fixture</title>
<link rel="stylesheet" href="style.css">
</head><body class="theme-best">
<div class="wrap">
<p class="cap" style="font-weight:700">Synthetic fixture only. Not a league report. No real roster or waiver list.</p>
<h1 id="best-title"></h1>
<p class="asof" id="best-asof"></p>
<section class="quick"><h2>Quick read (suggestion only)</h2><ul id="best-quick"></ul></section>
<section id="best-flex-tiebreaker"><h2>Flex tiebreaker</h2>
<div class="ctl"><div class="seg" id="best-seg-view"></div><div class="seg" id="best-seg-sort"></div></div>
<div class="scroll" id="best-t-flex"></div></section>
<section id="best-defense"><h2>Defense</h2><div class="scroll" id="best-t-def"></div></section>
<section id="best-kickers"><h2>Kickers</h2>
<p class="cap">Your kickers first, then available kickers, up to 10. FG made and Kicking pts are the two-way over/under. Prop-implied pts scores those lines with the league's kicking settings. Weather is the kickoff forecast at the actual stadium. (dome) is indoor. (roof ?) is outdoor at a retractable roof. (covered) is a canopy.</p>
<div class="scroll" id="best-t-kick"></div></section>
<section id="best-qbs"><h2>Waiver QBs</h2><div class="scroll" id="best-t-qb"></div></section>
<section id="best-tes"><h2>Waiver TEs</h2><div class="scroll" id="best-t-te"></div></section>
<section id="best-starters"><h2>Starters</h2><div class="scroll" id="best-t-starters"></div></section>
<section id="best-bench"><h2>Bench</h2><div class="scroll" id="best-t-bench"></div></section>
<section id="best-waivers"><h2>Waiver flex options</h2><p class="cap" id="best-wcap"></p><div class="scroll" id="best-t-waiver"></div></section>
<section id="best-keepers"><h2 id="best-keep-title">Top keepers</h2>
<ul class="cap method">
<li>Cost is this year's draft round minus 2, including the round a player was already kept in. A 3rd-round pick is a 1st-round keeper, and that is the earliest keep. A player drafted in the 1st or 2nd round cannot be kept. The latest cost is a 9th. A player who was not in this year's draft (waiver or free agency) costs a 9th. A trade does not change the round; the table shows whoever holds him now.</li>
<li>Years left is 2 when he was not a keeper in this year's draft, and 1 when he was kept this year but not the year before. A player kept in both of the previous two seasons has 0 years left, is ineligible, and is left off the ranking. A 1st- or 2nd-round pick is ineligible too, and is not given a 1st-round cost. Both lists, when the drafts have them, are under the table.</li>
<li>Value is how many picks earlier he would be drafted today than the middle of his keep round. Today's slot is his FantasyPros rest-of-season rank (half-PPR here). If that rank is missing, it is his Sleeper ADP. A rank already around the keep round is about zero: he could just be drafted there. Defenses are not keepers. A dash means the draft slot was missing.</li>
</ul>
<div class="scroll" id="best-t-keep"></div>
<ul class="cap keep-foot" id="best-keep-foot" hidden></ul>
</section>
<section id="best-league-setup"><h2>League setup</h2><dl id="best-setup"></dl></section>
<section id="best-data-notes"><h2>Data notes and sources</h2><ul id="best-notes"></ul></section>
<p id="best-week" hidden></p>
</div>
<script src="report-core.js"></script>
<script>
window.REPORTS = %s;
initReport("best");
</script>
</body></html>
""" % json.dumps(data["REPORTS"])
    (dest / "index.html").write_text(html)
    return dest / "index.html"


def _pt(y, m, d, h, mi=0):
    return dt.datetime(y, m, d, h, mi, tzinfo=update.PT)


class ScheduleGate(unittest.TestCase):
    def test_weekday_refreshes_at_any_hour_until_a_fresh_same_day_commit(self):
        # Friday. The old gate refused anything before 9 AM PT; a 3 AM cron never refreshed.
        early = _pt(2026, 11, 20, 3, 17)
        nine = _pt(2026, 11, 20, 9, 0)
        afternoon = _pt(2026, 11, 20, 15, 17)
        self.assertEqual(early.weekday(), 4)
        yesterday = _pt(2026, 11, 19, 3, 17)
        for now in (early, nine, afternoon):
            ok, why = update.should_run(now, False, yesterday)
            self.assertTrue(ok)
            self.assertEqual(why, "last commit is not on this PT date")
            ok, why = update.should_run(now, False, None)
            self.assertTrue(ok)
            self.assertEqual(why, "no commit on this file set yet")
        fresh = early - dt.timedelta(hours=1)
        self.assertFalse(update.should_run(early, False, fresh)[0])
        self.assertFalse(update.should_run(nine, False, nine - dt.timedelta(hours=1))[0])
        ok, why = update.should_run(afternoon, False, afternoon - dt.timedelta(hours=1))
        self.assertFalse(ok)
        self.assertEqual(why, "already refreshed on this PT date within 20 hours")
        self.assertEqual(update.should_run(early, True, fresh)[1], "forced")
        self.assertTrue(update.should_run(afternoon, True, fresh)[0])

    def test_same_day_commit_older_than_20_hours_refreshes_again(self):
        late = _pt(2026, 11, 20, 23, 30)
        just_under = late - dt.timedelta(hours=19, minutes=59)
        exactly = late - update.STALE_AFTER
        self.assertEqual(just_under.date(), late.date())
        self.assertFalse(update.should_run(late, False, just_under)[0])
        ok, why = update.should_run(late, False, exactly)
        self.assertTrue(ok)
        self.assertEqual(why, "last commit is older than 20 hours")
        # A commit from the previous PT date is due even when it is younger than 20 hours.
        recent_yesterday = _pt(2026, 11, 20, 8, 0) - dt.timedelta(hours=10)
        self.assertEqual(recent_yesterday.date(), dt.date(2026, 11, 19))
        ok, why = update.should_run(_pt(2026, 11, 20, 8, 0), False, recent_yesterday)
        self.assertTrue(ok)
        self.assertEqual(why, "last commit is not on this PT date")

    def test_weekend_window_stays_hourly_and_outside_it_uses_staleness(self):
        sat_morning = _pt(2026, 11, 21, 8, 0)
        self.assertTrue(update.should_run(sat_morning, False, None)[0])
        self.assertFalse(update.should_run(sat_morning, False, sat_morning - dt.timedelta(hours=1))[0])
        self.assertTrue(update.should_run(_pt(2026, 11, 21, 9, 0), False, None)[0])
        before_window = _pt(2026, 11, 21, 12, 59)
        self.assertFalse(update.should_run(before_window, False, before_window - dt.timedelta(hours=1))[0])
        ok, why = update.should_run(_pt(2026, 11, 21, 13, 0), False, _pt(2026, 11, 21, 12, 50))
        self.assertTrue(ok)
        self.assertIn("hourly window", why)
        self.assertTrue(update.should_run(_pt(2026, 11, 21, 23, 0), False, _pt(2026, 11, 21, 22, 0))[0])
        self.assertTrue(update.should_run(_pt(2026, 11, 22, 0, 0), False, _pt(2026, 11, 21, 23, 0))[0])
        self.assertTrue(update.should_run(_pt(2026, 11, 22, 10, 59), False, _pt(2026, 11, 22, 10, 0))[0])
        # Sunday 11:00 AM used to be the first hour outside the hourly window.
        # The game-day window now runs through Sunday 11:30 PM.
        ok, why = update.should_run(_pt(2026, 11, 22, 11, 0), False, _pt(2026, 11, 22, 10, 30))
        self.assertTrue(ok)
        self.assertIn("hourly window", why)
        sunday_afternoon = _pt(2026, 11, 22, 15, 0)
        ok, why = update.should_run(sunday_afternoon, False, sunday_afternoon - dt.timedelta(hours=1))
        self.assertTrue(ok)
        self.assertIn("hourly window", why)
        sunday_late = _pt(2026, 11, 22, 23, 31)
        self.assertFalse(update.should_run(sunday_late, False, sunday_late - dt.timedelta(hours=1))[0])
        # Monday before 9 AM used to be a hard skip. It refreshes when yesterday is the last commit.
        # Monday morning is outside the MNF window, so a fresh same-day commit still skips.
        monday_early = _pt(2026, 11, 23, 8, 0)
        ok, why = update.should_run(monday_early, False, _pt(2026, 11, 22, 15, 0))
        self.assertTrue(ok)
        self.assertNotIn("hourly window", why)
        self.assertTrue(update.should_run(_pt(2026, 11, 23, 9, 30), False, None)[0])
        self.assertFalse(update.should_run(_pt(2026, 11, 23, 9, 30), False, _pt(2026, 11, 23, 8, 30))[0])
        monday_evening = _pt(2026, 11, 23, 18, 0)
        ok, why = update.should_run(monday_evening, False, monday_evening - dt.timedelta(hours=1))
        self.assertTrue(ok)
        self.assertIn("hourly window", why)
        self.assertFalse(update.should_run(_pt(2026, 11, 23, 21, 31), False, _pt(2026, 11, 23, 21, 0))[0])

    def test_committed_on_uses_the_pacific_date(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.check_call(["git", "init", "-b", "main"], cwd=d, stdout=subprocess.DEVNULL)

            def commit(name, body, when):
                (Path(d) / name).write_text(body)
                env = os.environ.copy()
                env.update(GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when,
                           GIT_AUTHOR_NAME="Test", GIT_AUTHOR_EMAIL="t@example.com",
                           GIT_COMMITTER_NAME="Test", GIT_COMMITTER_EMAIL="t@example.com")
                subprocess.check_call(["git", "add", name], cwd=d, env=env, stdout=subprocess.DEVNULL)
                subprocess.check_call(
                    ["git", "-c", "user.name=Test", "-c", "user.email=t@example.com", "commit", "-m", "data"],
                    cwd=d, env=env, stdout=subprocess.DEVNULL)

            commit("best-league-report.js", "report\n", "2026-11-20T23:30:00-08:00")
            commit("best-power-data.js", "power\n", "2026-11-21T00:30:00-08:00")
            commit("zbt-report.js", "thu\n", "2026-11-20T07:30:00Z")
            fri_night = _pt(2026, 11, 20, 23, 45)
            sat_morning = _pt(2026, 11, 21, 0, 45)
            thu_night = _pt(2026, 11, 19, 23, 45)
            fri_morning = _pt(2026, 11, 20, 8, 0)
            self.assertTrue(update.committed_on(fri_night, update.REPORT_FILES, root=d))
            self.assertFalse(update.committed_on(sat_morning, update.REPORT_FILES, root=d))
            self.assertFalse(update.committed_on(fri_night, update.RANK_FILES, root=d))
            self.assertTrue(update.committed_on(sat_morning, update.RANK_FILES, root=d))
            self.assertTrue(update.committed_on(thu_night, ["zbt-report.js"], root=d))
            self.assertFalse(update.committed_on(fri_morning, ["zbt-report.js"], root=d))
            self.assertFalse(update.committed_on(fri_night, ["does-not-exist.js"], root=d))
            # latest_commit follows git history, not the maximum committer date.
            # zbt-report.js was committed last, with an earlier committer time than best-league.
            def utc(when):
                return when.astimezone(dt.timezone.utc).replace(microsecond=0)

            self.assertEqual(utc(update.latest_commit(update.REPORT_FILES, root=d)),
                             dt.datetime(2026, 11, 20, 7, 30, tzinfo=dt.timezone.utc))
            self.assertEqual(utc(update.latest_commit(["best-league-report.js"], root=d)),
                             dt.datetime(2026, 11, 21, 7, 30, tzinfo=dt.timezone.utc))
            self.assertEqual(utc(update.latest_commit(update.RANK_FILES, root=d)),
                             dt.datetime(2026, 11, 21, 8, 30, tzinfo=dt.timezone.utc))
            self.assertIsNone(update.latest_commit(["does-not-exist.js"], root=d))
            # best-league's own commit is Friday 11:30 PM PT: same PT date as fri_night, minutes old.
            # Saturday morning that commit is a previous PT date, and still under 20 hours old.
            best_last = update.latest_commit(["best-league-report.js"], root=d)
            self.assertFalse(update.should_run(fri_night, False, best_last)[0])
            due, why = update.should_run(sat_morning, False, best_last)
            self.assertTrue(due)
            self.assertEqual(why, "last commit is not on this PT date")

    def test_skip_writes_outputs_without_a_password(self):
        keys = ("FH_REPORT_PASSWORD", "FORCE", "FH_NOW", "GITHUB_OUTPUT")
        saved = {k: os.environ.get(k) for k in keys}
        fd, path = tempfile.mkstemp()
        os.close(fd)
        orig = update.latest_commit
        # Friday 7:30 AM PT used to be a hard skip. A same-day commit an hour earlier still skips,
        # and the run exits before the password is required.
        update.latest_commit = lambda paths, root=None: dt.datetime(2026, 11, 20, 6, 30, tzinfo=update.PT)
        os.environ.pop("FH_REPORT_PASSWORD", None)
        os.environ["FORCE"] = "false"
        os.environ["FH_NOW"] = "2026-11-20T15:30:00Z"  # Friday 7:30 AM PT
        os.environ["GITHUB_OUTPUT"] = path
        try:
            self.assertEqual(update.main(), 0)
            text = Path(path).read_text()
            self.assertIn("reports=false\n", text)
            self.assertIn("rankings=false\n", text)
        finally:
            update.latest_commit = orig
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            os.remove(path)

    def test_early_morning_is_due_and_still_refuses_to_write_without_a_password(self):
        keys = ("FH_REPORT_PASSWORD", "FORCE", "FH_NOW", "GITHUB_OUTPUT")
        saved = {k: os.environ.get(k) for k in keys}
        fd, path = tempfile.mkstemp()
        os.close(fd)
        orig = update.latest_commit
        update.latest_commit = lambda paths, root=None: dt.datetime(2026, 11, 19, 3, 17, tzinfo=update.PT)
        os.environ.pop("FH_REPORT_PASSWORD", None)
        os.environ["FORCE"] = "false"
        os.environ["FH_NOW"] = "2026-11-20T11:17:00Z"  # Friday 3:17 AM PT
        os.environ["GITHUB_OUTPUT"] = path
        try:
            self.assertEqual(update.main(), 1)
            text = Path(path).read_text()
            self.assertIn("reports=true\n", text)
            self.assertIn("rankings=true\n", text)
        finally:
            update.latest_commit = orig
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            os.remove(path)

    def test_rankings_stay_due_when_only_the_reports_were_committed(self):
        keys = ("FH_REPORT_PASSWORD", "FORCE", "FH_NOW", "GITHUB_OUTPUT")
        saved = {k: os.environ.get(k) for k in keys}
        fd, path = tempfile.mkstemp()
        os.close(fd)
        orig = update.latest_commit

        def only_reports(paths, root=None):
            if "best-league-report.js" in list(paths):
                return dt.datetime(2026, 11, 20, 14, 0, tzinfo=update.PT)
            return dt.datetime(2026, 11, 19, 15, 0, tzinfo=update.PT)

        update.latest_commit = only_reports
        os.environ.pop("FH_REPORT_PASSWORD", None)
        os.environ["FORCE"] = "false"
        os.environ["FH_NOW"] = "2026-11-20T23:00:00Z"  # Friday 3:00 PM PT
        os.environ["GITHUB_OUTPUT"] = path
        try:
            self.assertEqual(update.main(), 0)
            text = Path(path).read_text()
            self.assertIn("reports=false\n", text)
            self.assertIn("rankings=true\n", text)
        finally:
            update.latest_commit = orig
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            os.remove(path)

    def test_gate_does_not_log_the_report_password(self):
        for line in (ROOT / "tools" / "update.py").read_text().splitlines():
            if "log(" in line and "PASSWORD" in line:
                self.fail(line)


class GameDayWindow(unittest.TestCase):
    def test_legacy_window_is_saturday_afternoon_through_sunday_morning(self):
        # Previous hourly window, kept so the extension can be reverted.
        sat_before = _pt(2026, 11, 21, 12, 59)
        sat_start = _pt(2026, 11, 21, 13, 0)
        sun_last = _pt(2026, 11, 22, 10, 59)
        sun_eleven = _pt(2026, 11, 22, 11, 0)
        self.assertEqual(sat_start.weekday(), 5)
        self.assertEqual(sun_eleven.weekday(), 6)
        self.assertFalse(gameday.legacy_weekend_window(sat_before))
        self.assertTrue(gameday.legacy_weekend_window(sat_start))
        self.assertTrue(gameday.legacy_weekend_window(sun_last))
        self.assertFalse(gameday.legacy_weekend_window(sun_eleven))
        thu_night = _pt(2026, 11, 19, 18, 0)
        mon_night = _pt(2026, 11, 23, 18, 0)
        self.assertEqual(thu_night.weekday(), 3)
        self.assertEqual(mon_night.weekday(), 0)
        self.assertFalse(gameday.legacy_weekend_window(thu_night))
        self.assertFalse(gameday.legacy_weekend_window(mon_night))

    def test_window_covers_the_old_one_and_prime_time(self):
        # Old Saturday 1:00 PM through Sunday 10:59 AM stays inside.
        self.assertTrue(gameday.in_gameday_window(_pt(2026, 11, 21, 13, 0)))
        self.assertTrue(gameday.in_gameday_window(_pt(2026, 11, 22, 10, 59)))
        self.assertEqual(update.in_hourly_window(_pt(2026, 11, 21, 23, 0)),
                         gameday.in_gameday_window(_pt(2026, 11, 21, 23, 0)))
        # Saturday before 1:00 PM and Friday stay on the staleness gate.
        self.assertFalse(gameday.in_gameday_window(_pt(2026, 11, 21, 12, 59)))
        self.assertFalse(gameday.in_gameday_window(_pt(2026, 11, 20, 18, 0)))
        # Sunday extends through 11:30 PM for the afternoon slate and SNF.
        self.assertFalse(gameday.legacy_weekend_window(_pt(2026, 11, 22, 15, 0)))
        self.assertTrue(gameday.in_gameday_window(_pt(2026, 11, 22, 11, 0)))
        self.assertTrue(gameday.in_gameday_window(_pt(2026, 11, 22, 17, 20)))
        self.assertTrue(gameday.in_gameday_window(_pt(2026, 11, 22, 21, 30)))
        self.assertTrue(gameday.in_gameday_window(_pt(2026, 11, 22, 23, 30)))
        self.assertFalse(gameday.in_gameday_window(_pt(2026, 11, 22, 23, 31)))
        # Thursday 3:30 PM-9:00 PM. Dec 3 2026 is the Thursday before Dec 6.
        # Previous start, kept in comments for a revert: 5:00 PM.
        thu = _pt(2026, 12, 3, 15, 30)
        self.assertEqual(thu.weekday(), 3)
        self.assertEqual(thu.tzname(), "PST")
        self.assertFalse(gameday.in_gameday_window(_pt(2026, 12, 3, 15, 29)))
        self.assertTrue(gameday.in_gameday_window(thu))
        self.assertTrue(gameday.in_gameday_window(_pt(2026, 12, 3, 17, 0)))
        self.assertTrue(gameday.in_gameday_window(_pt(2026, 12, 3, 21, 0)))
        self.assertFalse(gameday.in_gameday_window(_pt(2026, 12, 3, 21, 1)))
        self.assertFalse(gameday.legacy_night_window(_pt(2026, 12, 3, 16, 59)))
        self.assertTrue(gameday.legacy_night_window(_pt(2026, 12, 3, 17, 0)))
        # Monday 3:30 PM-9:30 PM. Previous start: 5:00 PM.
        mon = _pt(2026, 12, 7, 15, 30)
        self.assertEqual(mon.weekday(), 0)
        self.assertFalse(gameday.in_gameday_window(_pt(2026, 12, 7, 15, 29)))
        self.assertTrue(gameday.in_gameday_window(mon))
        self.assertTrue(gameday.in_gameday_window(_pt(2026, 12, 7, 17, 0)))
        self.assertTrue(gameday.in_gameday_window(_pt(2026, 12, 7, 21, 30)))
        self.assertFalse(gameday.in_gameday_window(_pt(2026, 12, 7, 21, 31)))
        self.assertFalse(gameday.legacy_night_window(_pt(2026, 12, 7, 16, 59)))
        self.assertTrue(gameday.legacy_night_window(_pt(2026, 12, 7, 17, 0)))
        # Wednesday is outside.
        self.assertEqual(_pt(2026, 12, 2, 18, 0).weekday(), 2)
        self.assertFalse(gameday.in_gameday_window(_pt(2026, 12, 2, 18, 0)))

    def test_sunday_dec_6_2026_morning_is_inside(self):
        # Kickoff morning: Sunday Dec 6 2026 ~9:20 AM PT, games at 10 AM, 1:05/1:25, SNF 5:20.
        now = _pt(2026, 12, 6, 9, 20)
        self.assertEqual(now.weekday(), 6)
        self.assertTrue(gameday.in_gameday_window(now))
        for hour, minute in ((10, 0), (13, 5), (13, 25), (17, 20), (21, 30), (23, 30)):
            self.assertTrue(gameday.in_gameday_window(_pt(2026, 12, 6, hour, minute)))
        self.assertFalse(gameday.in_gameday_window(_pt(2026, 12, 6, 23, 31)))

    def test_dst_uses_the_pacific_clock(self):
        day = dt.date(2026, 7, 1)
        while day.weekday() != 3:
            day += dt.timedelta(days=1)
        kick = dt.datetime(day.year, day.month, day.day, 15, 30, tzinfo=gameday.PT)
        self.assertEqual(kick.tzname(), "PDT")
        self.assertTrue(gameday.in_gameday_window(kick))
        self.assertFalse(gameday.in_gameday_window(kick - dt.timedelta(minutes=1)))
        # 3:30 PM PDT is 22:30 UTC the same day. The window follows the PT clock.
        as_utc = kick.astimezone(dt.timezone.utc)
        self.assertEqual(as_utc.hour, 22)
        self.assertTrue(gameday.in_gameday_window(as_utc.astimezone(gameday.PT)))

    def test_should_run_uses_the_extended_window(self):
        thu = _pt(2026, 12, 3, 18, 0)
        recent = thu - dt.timedelta(hours=1)
        ok, why = update.should_run(thu, False, recent)
        self.assertTrue(ok)
        self.assertEqual(why, "inside the game-day hourly window")
        early = _pt(2026, 12, 3, 15, 0)
        self.assertFalse(update.should_run(early, False, early - dt.timedelta(hours=1))[0])
        self.assertTrue(update.should_run(_pt(2026, 12, 3, 16, 0), False, thu - dt.timedelta(hours=1))[0])
        ok, why = update.should_run(early, True, recent)
        self.assertTrue(ok)
        self.assertEqual(why, "forced")

    def test_handoff_and_sleep(self):
        job = dt.datetime(2026, 12, 6, 18, 0, tzinfo=dt.timezone.utc)
        self.assertEqual(gameday.BUDGET_SECONDS, 5 * 3600 + 30 * 60)
        self.assertEqual(gameday.INTERVAL_SECONDS, 3600)
        self.assertLessEqual(gameday.BUDGET_SECONDS, 6 * 3600 - 15 * 60)
        self.assertFalse(gameday.handoff_due(job, job + dt.timedelta(hours=4, minutes=44)))
        self.assertTrue(gameday.handoff_due(job, job + dt.timedelta(hours=4, minutes=45)))
        self.assertTrue(gameday.handoff_due(job, job + dt.timedelta(hours=5, minutes=30)))
        refresh = job + dt.timedelta(minutes=0)
        self.assertEqual(gameday.sleep_seconds(refresh, job + dt.timedelta(minutes=10)), 50 * 60)
        self.assertEqual(gameday.sleep_seconds(refresh, job + dt.timedelta(minutes=10), kickoffs=[]), 50 * 60)
        self.assertEqual(gameday.sleep_seconds(refresh, job + dt.timedelta(minutes=60)), 0)
        self.assertEqual(gameday.sleep_seconds(refresh, job + dt.timedelta(minutes=75)), 0)
        # A refresh that started at 4:00 can sleep until 5:00, which is still under 5:30.
        # At 5:00 there is not enough reserve left to start another refresh.
        started = job + dt.timedelta(hours=4)
        now = job + dt.timedelta(hours=4, minutes=10)
        self.assertFalse(gameday.sleep_crosses_budget(job, started, now))
        self.assertTrue(gameday.handoff_due(job, job + dt.timedelta(hours=5)))
        # A refresh that started at 4:40 would sleep until 5:40, past the 5:30 cap.
        late = job + dt.timedelta(hours=4, minutes=40)
        self.assertTrue(gameday.sleep_crosses_budget(job, late, job + dt.timedelta(hours=4, minutes=50)))

    def test_cli_window_and_cadence(self):
        def run(args, **extra):
            env = os.environ.copy()
            env.pop("FH_REPORT_PASSWORD", None)
            env.update(extra)
            return subprocess.run([sys.executable, str(ROOT / "tools" / "gameday.py"), *args],
                                  cwd=str(ROOT), env=env, capture_output=True, text=True)

        # Sunday Dec 6 2026 9:20 AM PST.
        inside = run(["inside"], FH_NOW="2026-12-06T17:20:00Z")
        self.assertEqual(inside.returncode, 0, inside.stderr)
        self.assertIn("inside", inside.stdout)
        self.assertNotIn("FH_REPORT_PASSWORD", inside.stdout)
        outside = run(["inside"], FH_NOW="2026-12-04T18:00:00Z")  # Friday 10:00 AM PST
        self.assertEqual(outside.returncode, 1, outside.stderr)
        self.assertIn("outside", outside.stdout)
        job = "2026-12-06T18:00:00Z"
        due = run(["handoff-due"], FH_NOW="2026-12-06T22:45:00Z", FH_JOB_START=job)
        self.assertEqual(due.returncode, 0, due.stderr)
        self.assertIn("due", due.stdout)
        not_due = run(["handoff-due"], FH_NOW="2026-12-06T22:00:00Z", FH_JOB_START=job)
        self.assertEqual(not_due.returncode, 1, not_due.stderr)
        slept = run(["sleep-seconds"], FH_NOW="2026-12-06T18:10:00Z", FH_REFRESH_START=job, FH_KICKOFFS="")
        self.assertEqual(slept.returncode, 0, slept.stderr)
        self.assertEqual(slept.stdout.strip(), "3000")
        missing = run(["handoff-due"], FH_NOW="2026-12-06T18:10:00Z")
        self.assertEqual(missing.returncode, 2)
        self.assertIn("FH_JOB_START", missing.stderr)
        self.assertNotIn("FH_REPORT_PASSWORD", missing.stderr)

    def test_loop_files_do_not_print_the_password_or_force_push(self):
        paths = (
            "tools/gameday.py",
            "tools/gameday_cycle.sh",
            "tools/gameday_loop.sh",
            "tools/gameday_gate.sh",
            "tools/gameday_race.sh",
            "tools/gameday_kickstart.sh",
            "tools/gameday_active.sh",
            ".github/workflows/gameday-loop.yml",
            ".github/workflows/update.yml",
        )
        for rel in paths:
            text = (ROOT / rel).read_text()
            self.assertNotIn('echo "$FH_REPORT_PASSWORD"', text, rel)
            self.assertNotIn("echo $FH_REPORT_PASSWORD", text, rel)
            self.assertNotIn("printenv FH_REPORT_PASSWORD", text, rel)
            self.assertNotIn("tools/lock.json", text, rel)
            self.assertNotIn("tools/power_cal.json", text, rel)
            self.assertNotIn("FH_POWER_TAU0", text, rel)
            for line in text.splitlines():
                if line.strip().startswith("#"):
                    continue
                if "git push" in line:
                    self.assertNotIn("--force", line, rel)
                    self.assertNotIn("--force-with-lease", line, rel)
                    self.assertNotRegex(line, r"git push\s+-f\b", rel)
        cycle = (ROOT / "tools" / "gameday_cycle.sh").read_text()
        self.assertIn("git pull --rebase -X theirs", cycle)
        self.assertIn("No data change, nothing to commit.", cycle)
        self.assertIn("python3 tools/seal.py verify", cycle)
        self.assertLess(cycle.find("python3 tools/podcast.py --league all"), cycle.find("python3 tools/power.py --league all"))
        self.assertLess(cycle.find("python3 tools/power.py --league all"), cycle.find("python3 tools/playoffs.py --league all"))
        self.assertIn("export FORCE=false", cycle)
        self.assertNotIn("FH_REPORT_PASSWORD", cycle)
        workflow = (ROOT / ".github/workflows/gameday-loop.yml").read_text()
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn('cron: "17 * * * *"', workflow)
        self.assertIn('cron: "47 14 * * *"', workflow)
        self.assertIn('cron: "47 20 * * *"', workflow)
        self.assertIn(".github/workflows/gameday-loop.yml", workflow)
        self.assertIn("branches: [main]", workflow)
        self.assertIn("group: gameday-loop", workflow)
        self.assertIn("cancel-in-progress: false", workflow)
        self.assertNotIn("cancel-in-progress: true", workflow)
        self.assertIn("actions: write", workflow)
        self.assertIn("contents: write", workflow)
        self.assertIn("FH_REPORT_PASSWORD: ${{ secrets.FH_REPORT_PASSWORD }}", workflow)
        self.assertIn("timeout-minutes: 360", workflow)
        self.assertIn("bash tools/gameday_cycle.sh", workflow)
        self.assertIn("bash tools/gameday_loop.sh", workflow)
        self.assertIn("handoff", workflow)
        self.assertIn("tools/gameday.py", workflow)
        loop = (ROOT / "tools" / "gameday_loop.sh").read_text()
        self.assertIn("git pull --rebase -X theirs", loop)
        self.assertIn("pre-lock", loop)
        update_yml = (ROOT / ".github/workflows/update.yml").read_text()
        self.assertIn("bash tools/gameday_kickstart.sh", update_yml)
        self.assertIn("github.event_name == 'schedule'", update_yml)
        self.assertIn("workflow_dispatch:", update_yml)
        self.assertIn('cron: "17 * * * *"', update_yml)
        self.assertIn("branches: [main]", update_yml)
        self.assertIn("github.actor != 'github-actions[bot]'", update_yml)
        self.assertIn("github.event_name == 'push'", update_yml)
        self.assertIn('"tools/**"', update_yml)
        self.assertIn('"*.html"', update_yml)
        self.assertIn('"!*-report.js"', update_yml)
        self.assertIn('"!*-data.js"', update_yml)
        rankings = (ROOT / ".github/workflows/rankings.yml").read_text()
        self.assertIn("workflow_dispatch:", rankings)
        self.assertNotIn("gameday", rankings)

    def test_prelock_refresh_lands_before_thursday_sunday_monday_kickoffs(self):
        # Fake clocks, no network. Kickoffs are the published Week 17 slate.
        thu_kick = dt.datetime(2026, 12, 31, 17, 15, tzinfo=gameday.PT).astimezone(dt.timezone.utc)
        sun_kicks = [
            dt.datetime(2027, 1, 3, 10, 0, tzinfo=gameday.PT).astimezone(dt.timezone.utc),
            dt.datetime(2027, 1, 3, 13, 5, tzinfo=gameday.PT).astimezone(dt.timezone.utc),
            dt.datetime(2027, 1, 3, 13, 25, tzinfo=gameday.PT).astimezone(dt.timezone.utc),
            dt.datetime(2027, 1, 3, 17, 20, tzinfo=gameday.PT).astimezone(dt.timezone.utc),
        ]
        sat_kicks = [
            dt.datetime(2027, 1, 2, 13, 30, tzinfo=gameday.PT).astimezone(dt.timezone.utc),
            dt.datetime(2027, 1, 2, 17, 0, tzinfo=gameday.PT).astimezone(dt.timezone.utc),
        ]
        mon_kick = dt.datetime(2027, 1, 4, 17, 15, tzinfo=gameday.PT).astimezone(dt.timezone.utc)

        def pt(y, m, d, h, mi):
            return dt.datetime(y, m, d, h, mi, tzinfo=gameday.PT).astimezone(dt.timezone.utc)

        # Thursday: loop already refreshed at 4:09 PM; next hourly would be 5:09,
        # after the 5:15 lock. Pre-lock wake is 5:00 PM (15 minutes before).
        refresh = pt(2026, 12, 31, 16, 9)
        now = pt(2026, 12, 31, 16, 20)
        slept = gameday.sleep_seconds(refresh, now, kickoffs=[thu_kick])
        wake = now + dt.timedelta(seconds=slept)
        self.assertEqual(wake.astimezone(gameday.PT).strftime("%H:%M"), "17:00")
        self.assertTrue(gameday.in_gameday_window(pt(2026, 12, 31, 15, 30).astimezone(gameday.PT)))
        self.assertTrue(gameday.kickoff_covered(pt(2026, 12, 31, 17, 0), thu_kick))
        self.assertFalse(gameday.kickoff_covered(refresh, thu_kick))

        # After the 5:00 PM refresh, the 5:15 lock is covered; next sleep is hourly.
        refresh = pt(2026, 12, 31, 17, 0)
        now = pt(2026, 12, 31, 17, 5)
        slept = gameday.sleep_seconds(refresh, now, kickoffs=[thu_kick])
        self.assertEqual(slept, 55 * 60)

        # Sunday Jan 3: 9:09 AM refresh would otherwise wait until 10:09, after lock.
        refresh = pt(2027, 1, 3, 9, 9)
        now = pt(2027, 1, 3, 9, 20)
        slept = gameday.sleep_seconds(refresh, now, kickoffs=sun_kicks)
        wake = now + dt.timedelta(seconds=slept)
        self.assertEqual(wake.astimezone(gameday.PT).strftime("%H:%M"), "09:45")

        # 1:05 and 1:25 are separate locks: 12:50 PM then 1:10 PM.
        refresh = pt(2027, 1, 3, 9, 45)
        now = pt(2027, 1, 3, 9, 50)
        slept = gameday.sleep_seconds(refresh, now, kickoffs=sun_kicks)
        wake = now + dt.timedelta(seconds=slept)
        self.assertEqual(wake.astimezone(gameday.PT).strftime("%H:%M"), "10:45")
        refresh = pt(2027, 1, 3, 12, 9)
        now = pt(2027, 1, 3, 12, 20)
        slept = gameday.sleep_seconds(refresh, now, kickoffs=sun_kicks)
        wake = now + dt.timedelta(seconds=slept)
        self.assertEqual(wake.astimezone(gameday.PT).strftime("%H:%M"), "12:50")
        refresh = pt(2027, 1, 3, 12, 50)
        now = pt(2027, 1, 3, 12, 55)
        slept = gameday.sleep_seconds(refresh, now, kickoffs=sun_kicks)
        wake = now + dt.timedelta(seconds=slept)
        self.assertEqual(wake.astimezone(gameday.PT).strftime("%H:%M"), "13:10")
        refresh = pt(2027, 1, 3, 16, 9)
        now = pt(2027, 1, 3, 16, 20)
        slept = gameday.sleep_seconds(refresh, now, kickoffs=sun_kicks)
        wake = now + dt.timedelta(seconds=slept)
        self.assertEqual(wake.astimezone(gameday.PT).strftime("%H:%M"), "17:05")

        # Saturday games and Monday night use the same 15-minute lead.
        refresh = pt(2027, 1, 2, 13, 9)
        now = pt(2027, 1, 2, 13, 12)
        slept = gameday.sleep_seconds(refresh, now, kickoffs=sat_kicks)
        wake = now + dt.timedelta(seconds=slept)
        self.assertEqual(wake.astimezone(gameday.PT).strftime("%H:%M"), "13:15")
        refresh = pt(2027, 1, 4, 16, 9)
        now = pt(2027, 1, 4, 16, 20)
        slept = gameday.sleep_seconds(refresh, now, kickoffs=[mon_kick])
        wake = now + dt.timedelta(seconds=slept)
        self.assertEqual(wake.astimezone(gameday.PT).strftime("%H:%M"), "17:00")
        self.assertTrue(gameday.in_gameday_window(_pt(2027, 1, 4, 15, 30)))

        # Fallback slate matches those same PT kickoffs when the feed is down.
        fallback = gameday.fallback_kickoffs(pt(2027, 1, 3, 9, 0))
        local = {k.astimezone(gameday.PT).strftime("%a %H:%M") for k in fallback}
        for stamp in ("Sat 13:30", "Sat 17:00", "Sun 10:00", "Sun 13:05", "Sun 13:25", "Sun 17:20", "Mon 17:15"):
            self.assertIn(stamp, local)

        # Sleeper and ESPN parsers read the live field names without the network.
        sleeper_rows = [{"start_time": 1798766100000, "metadata": {"date_time": "2027-01-01T01:15:00+00:00"}}]
        parsed = gameday.kickoffs_from_sleeper_scores(sleeper_rows)
        self.assertEqual(parsed[0].astimezone(gameday.PT).strftime("%Y-%m-%d %H:%M"), "2026-12-31 17:15")
        espn = {"events": [{"date": "2027-01-03T18:00Z", "competitions": [{"startDate": "2027-01-03T18:00Z"}]}]}
        parsed = gameday.kickoffs_from_espn_scoreboard(espn)
        self.assertEqual(parsed[0].astimezone(gameday.PT).strftime("%H:%M"), "10:00")

        # CLI uses FH_KICKOFFS and does not need the network.
        env_kicks = thu_kick.isoformat()
        slept = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "gameday.py"), "sleep-seconds"],
            cwd=str(ROOT),
            env={**os.environ, "FH_NOW": pt(2026, 12, 31, 16, 20).isoformat(),
                 "FH_REFRESH_START": pt(2026, 12, 31, 16, 9).isoformat(),
                 "FH_KICKOFFS": env_kicks, "FH_REPORT_PASSWORD": ""},
            capture_output=True, text=True)
        self.assertEqual(slept.returncode, 0, slept.stderr)
        self.assertEqual(int(slept.stdout.strip()), 40 * 60)
        self.assertNotIn("FH_REPORT_PASSWORD", slept.stdout)

    def test_stay_alive_loop_covers_first_kickoff_when_cron_is_late_or_missing(self):
        # Fake clocks. Last week's first refreshes landed after lock because
        # the loop had already exited and GitHub cron restarted hours late.
        sat_kick = dt.datetime(2027, 1, 2, 13, 30, tzinfo=gameday.PT).astimezone(dt.timezone.utc)
        sat_late = dt.datetime(2027, 1, 2, 17, 0, tzinfo=gameday.PT).astimezone(dt.timezone.utc)
        thu_kick = dt.datetime(2026, 12, 31, 17, 15, tzinfo=gameday.PT).astimezone(dt.timezone.utc)
        mon_kick = dt.datetime(2027, 1, 4, 17, 15, tzinfo=gameday.PT).astimezone(dt.timezone.utc)
        sun_kicks = [
            dt.datetime(2027, 1, 3, 10, 0, tzinfo=gameday.PT).astimezone(dt.timezone.utc),
            dt.datetime(2027, 1, 3, 13, 5, tzinfo=gameday.PT).astimezone(dt.timezone.utc),
            dt.datetime(2027, 1, 3, 13, 25, tzinfo=gameday.PT).astimezone(dt.timezone.utc),
            dt.datetime(2027, 1, 3, 17, 20, tzinfo=gameday.PT).astimezone(dt.timezone.utc),
        ]
        fri_kick = dt.datetime(2026, 12, 25, 13, 0, tzinfo=gameday.PT).astimezone(dt.timezone.utc)
        slate = [thu_kick, sat_kick, sat_late, *sun_kicks, mon_kick]

        def pt(y, m, d, h, mi):
            return dt.datetime(y, m, d, h, mi, tzinfo=gameday.PT).astimezone(dt.timezone.utc)

        def walk(start, end, kickoffs):
            now = start
            refresh_started = None
            stamps = []
            guard = 0
            while now <= end and guard < 5000:
                guard += 1
                if gameday.refresh_due(now, refresh_started, kickoffs):
                    stamps.append(now)
                    refresh_started = now
                    now = now + dt.timedelta(minutes=1)
                    continue
                secs = gameday.sleep_seconds(refresh_started or now, now, kickoffs=kickoffs)
                if secs <= 0:
                    secs = 60
                now = now + dt.timedelta(seconds=secs)
            self.assertLess(guard, 5000)
            return stamps

        def covers(stamps, kick):
            return any(gameday.kickoff_covered(stamp, kick) for stamp in stamps)

        # Loop already alive from Tuesday: Saturday 1:30 is covered even if
        # every cron from Friday night through Saturday afternoon is missing.
        stamps = walk(pt(2026, 12, 29, 8, 0), pt(2027, 1, 2, 13, 30), slate)
        self.assertTrue(covers(stamps, sat_kick), stamps)
        sat_prelock = [s for s in stamps if s.astimezone(gameday.PT).date() == dt.date(2027, 1, 2)
                       and s < sat_kick]
        self.assertTrue(sat_prelock)
        self.assertEqual(sat_prelock[-1].astimezone(gameday.PT).strftime("%H:%M"), "13:15")

        # Delayed cron: chain died Monday night, backup cron does not fire
        # until Saturday 12:40 PM. Starting then still beats a 1:30 lock.
        stamps = walk(pt(2027, 1, 2, 12, 40), pt(2027, 1, 2, 13, 30), [sat_kick, sat_late])
        self.assertTrue(covers(stamps, sat_kick), stamps)

        # Missing cron on Thursday: loop alive since Tuesday still hits 5:00 PM.
        stamps = walk(pt(2026, 12, 29, 8, 0), pt(2026, 12, 31, 17, 15), slate)
        self.assertTrue(covers(stamps, thu_kick), stamps)
        thu_pre = [s for s in stamps if s.astimezone(gameday.PT).strftime("%m-%d %H:%M") == "12-31 17:00"]
        self.assertTrue(thu_pre)

        # Sunday first slate and Monday night stay covered with no cron at all.
        stamps = walk(pt(2027, 1, 2, 18, 0), pt(2027, 1, 3, 10, 0), slate)
        self.assertTrue(covers(stamps, sun_kicks[0]), stamps)
        stamps = walk(pt(2027, 1, 3, 23, 40), pt(2027, 1, 4, 17, 15), slate)
        self.assertTrue(covers(stamps, mon_kick), stamps)

        # Unusual Friday kickoff, outside the hardcoded window.
        self.assertFalse(gameday.in_gameday_window(_pt(2026, 12, 25, 12, 45)))
        stamps = walk(pt(2026, 12, 24, 22, 0), pt(2026, 12, 25, 13, 0), [fri_kick])
        self.assertTrue(covers(stamps, fri_kick), stamps)
        self.assertTrue(gameday.refresh_due(pt(2026, 12, 25, 12, 45), None, [fri_kick]))

        # Idle Tuesday sleep goes to Thursday's window, not a 60-minute poll.
        slept = gameday.sleep_seconds(pt(2026, 12, 29, 8, 0), pt(2026, 12, 29, 8, 10), kickoffs=slate)
        wake = pt(2026, 12, 29, 8, 10) + dt.timedelta(seconds=slept)
        self.assertEqual(wake.astimezone(gameday.PT).strftime("%a %H:%M"), "Thu 15:30")

        # Previous loop exited here, so a 3:43 PM Saturday cron was already late.
        self.assertFalse(gameday.in_gameday_window(_pt(2026, 12, 26, 12, 57)))
        self.assertTrue(gameday.in_gameday_window(_pt(2027, 1, 2, 13, 0)))

        # Long idle sleep must not busy-loop handoffs: remaining budget is positive
        # at the start of a job even when the next kickoff is days away.
        job = pt(2026, 12, 29, 8, 0)
        self.assertGreater(gameday.budget_remaining(job, job + dt.timedelta(hours=1)), 4 * 3600)
        self.assertEqual(gameday.budget_remaining(job, job + dt.timedelta(hours=5, minutes=30)), 0)

        # Cycle gate writes on an unusual kickoff day when the loop asks it to.
        saved = {k: os.environ.get(k) for k in ("FH_KICKOFFS", "FH_KICKOFF_GATE")}
        try:
            os.environ["FH_KICKOFFS"] = fri_kick.isoformat()
            os.environ["FH_KICKOFF_GATE"] = "true"
            ok, why = update.should_run(_pt(2026, 12, 25, 12, 45), False, _pt(2026, 12, 25, 8, 0))
            self.assertTrue(ok)
            self.assertIn("kickoff", why)
        finally:
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

        gate = (ROOT / "tools" / "gameday_gate.sh").read_text()
        kick = (ROOT / "tools" / "gameday_kickstart.sh").read_text()
        loop = (ROOT / "tools" / "gameday_loop.sh").read_text()
        self.assertNotIn("if ! python3 tools/gameday.py inside", gate)
        self.assertNotIn("if ! python3 tools/gameday.py inside", kick)
        self.assertNotIn("if ! python3 tools/gameday.py inside", loop)
        self.assertIn("python3 tools/gameday.py inside", gate)
        self.assertIn("budget-remaining", loop)
        self.assertIn("refresh-due", loop)
        self.assertIn("Previous gate, for an easy revert", gate)
        self.assertIn("Previous loop, for an easy revert", loop)

        fallback = gameday.fallback_kickoffs(pt(2026, 12, 29, 8, 0))
        local = {k.astimezone(gameday.PT).strftime("%a %H:%M") for k in fallback}
        self.assertIn("Thu 17:15", local)
        self.assertIn("Sat 13:30", local)

    def test_pages_cache_bust_data_scripts_and_keep_order(self):
        fresh = (ROOT / "fresh.js").read_text()
        self.assertIn("document.write", fresh)
        self.assertIn("FH_FRESH_FILES", fresh)
        self.assertIn("?v=", fresh)
        pages = {
            "index.html": ["best-league-report.js", "zbt-report.js", "oopsilons-report.js", "spacex-report.js",
                           "best-power-data.js", "spacex-playoff-data.js"],
            "best-league.html": ["best-league-report.js", "best-podcast-data.js", "best-power-data.js", "best-playoff-data.js"],
            "zbt.html": ["zbt-report.js", "zbt-podcast-data.js", "zbt-power-data.js", "zbt-playoff-data.js"],
            "oopsilons.html": ["oopsilons-report.js", "oops-podcast-data.js", "oops-power-data.js", "oops-playoff-data.js"],
            "spacex-ff.html": ["spacex-report.js", "spacex-podcast-data.js", "spacex-power-data.js", "spacex-playoff-data.js"],
        }
        for fn, needed in pages.items():
            text = (ROOT / fn).read_text()
            self.assertLess(text.find('src="refresh.js"'), text.find("FH_FRESH_FILES"))
            self.assertLess(text.find("FH_FRESH_FILES"), text.find('src="fresh.js"'))
            self.assertLess(text.find('src="fresh.js"'), text.find('src="podcast.js"'))
            self.assertLess(text.find('src="podcast.js"'), text.find('src="power.js"'))
            self.assertLess(text.find('src="power.js"'), text.find('src="playoffs.js"'))
            for name in needed:
                self.assertIn('"%s"' % name, text)
        # Encrypted reports are still ciphertext files; cache-busting does not unwrap them.
        report = (ROOT / "best-league-report.js").read_text()
        self.assertIn("window.LOCKED", report)
        self.assertNotIn("STARTERS", report)


class RankingsRefresh(unittest.TestCase):
    def test_week_counts_only_when_every_game_is_final(self):
        orig = sources.sleeper_scores
        try:
            sources.sleeper_scores = lambda season, week: []
            self.assertFalse(sources.week_final("2026", 10))
            sources.sleeper_scores = lambda season, week: [{"status": "complete"}, {"status": "in_progress"}]
            self.assertFalse(sources.week_final("2026", 10))
            sources.sleeper_scores = lambda season, week: [
                {"status": "complete"},
                {"status": "in_progress", "metadata": {"is_over": True}},
            ]
            self.assertTrue(sources.week_final("2026", 10))
            sources.sleeper_scores = lambda season, week: [{"status": "complete"}, {"status": "complete"}]
            self.assertTrue(sources.week_final("2026", 10))
        finally:
            sources.sleeper_scores = orig

    def test_week_started_waits_for_an_actual_kickoff(self):
        orig = sources.sleeper_scores
        try:
            sources.sleeper_scores = lambda season, week: []
            self.assertFalse(sources.week_started("2026", 16))
            sources.sleeper_scores = lambda season, week: [
                {"status": "pre_game"}, {"status": "scheduled"},
            ]
            self.assertFalse(sources.week_started("2026", 16))
            sources.sleeper_scores = lambda season, week: [
                {"status": "pre_game"}, {"status": "in_game"},
            ]
            self.assertTrue(sources.week_started("2026", 16))
            sources.sleeper_scores = lambda season, week: [
                {"status": "complete", "metadata": {"is_over": True}},
            ]
            self.assertTrue(sources.week_started("2026", 15))
        finally:
            sources.sleeper_scores = orig

    def test_a_decided_week_does_not_wait_for_nfl_state(self):
        # last_scored_leg is 12 and /state/nfl has already flipped to week 14.
        # The old gate required state.week == last+1, so week 13 was dropped.
        sched = [
            {"week": 12, "status": "complete", "home": "Z", "away": "A"},
            {"week": 13, "status": "complete", "home": "A", "away": "B"},
            {"week": 13, "status": "complete", "home": "C", "away": "D"},
            {"week": 14, "status": "pre_game", "home": "A", "away": "B"},
            {"week": 14, "status": "pre_game", "home": "C", "away": "D"},
        ]
        orig = (sources.sleeper_scores, sources.sleeper_stats, sources.sleeper_state)
        sources.sleeper_scores = lambda season, week: []
        sources.sleeper_stats = lambda season, week, stype: []
        def state():
            raise AssertionError("completed_leg read /state/nfl")
        sources.sleeper_state = state
        try:
            last, got = sources.completed_leg("2026", 12, 14, lambda w: [], {}, sched)
            self.assertEqual(last, 13)
            self.assertIs(got, sched)
            # Same slate, but one Week 13 game is still going and a starter is in it.
            open_sched = [dict(g, status="in_game") if g["week"] == 13 and g["home"] == "C" else g for g in sched]
            live = [
                {"matchup_id": 1, "roster_id": 1, "starters": ["p1"]},
                {"matchup_id": 1, "roster_id": 2, "starters": ["p2"]},
                {"matchup_id": 2, "roster_id": 3, "starters": ["p3"]},
                {"matchup_id": 2, "roster_id": 4, "starters": ["p4"]},
            ]
            players = {"p1": {"team": "A"}, "p2": {"team": "B"}, "p3": {"team": "C"}, "p4": {"team": "D"}}
            last_open, _ = sources.completed_leg("2026", 12, 14, lambda w: live, players, open_sched)
            self.assertEqual(last_open, 12)
        finally:
            sources.sleeper_scores, sources.sleeper_stats, sources.sleeper_state = orig
        for name in ("power.py", "podcast.py"):
            text = (ROOT / "tools" / name).read_text()
            self.assertIn("S.completed_leg(", text)
            self.assertNotIn("== last + 1 and S.week_final", text)

    def test_starters_can_close_a_week_or_just_one_matchup(self):
        sched = [
            {"week": 12, "status": "complete", "home": "Z", "away": "Y"},
            {"week": 13, "status": "complete", "home": "A", "away": "B"},
            {"week": 13, "status": "in_game", "home": "C", "away": "D"},
        ]
        done = [
            {"matchup_id": 1, "roster_id": 1, "starters": ["p1", "0"]},
            {"matchup_id": 1, "roster_id": 2, "starters": ["p2"]},
        ]
        players = {"p1": {"team": "A"}, "p2": {"team": "B"}, "p3": {"team": "C"}, "p4": {"team": "D"}, "bye": {"team": "Z"}}
        team_of = sources.team_lookup([], players)
        # Monday night is still live, but nobody started those teams.
        self.assertFalse(sources.week_games_final(sched, 13, None))
        self.assertTrue(sources.week_decided(sched, 13, None, done, team_of))
        self.assertTrue(sources.starters_done(["bye", "0"], team_of, 13, sched))
        self.assertFalse(sources.team_game_over("", 13, sched))
        self.assertFalse(sources.team_game_over("NOPE", 13, sched))
        both = done + [
            {"matchup_id": 2, "roster_id": 3, "starters": ["p3"]},
            {"matchup_id": 2, "roster_id": 4, "starters": ["p4"]},
        ]
        self.assertFalse(sources.week_decided(sched, 13, None, both, team_of))
        self.assertEqual(sources.finished_matchups(both, team_of, 13, sched, None), [(1, 2)])
        # The scores feed can finish a game the schedule still lists as open.
        scores = [{"status": "in_progress", "metadata": {"home_team": "C", "away_team": "D", "is_over": True}}]
        self.assertTrue(sources.week_games_final(sched, 13, scores))
        self.assertTrue(sources.team_game_over("C", 13, sched, scores))

    def test_all_four_leagues_and_best_stays_frozen(self):
        argv = ["--league", "all"]
        got = leagues.pick(argv)
        self.assertEqual([x["key"] for x in got], ["best", "zbt", "oops", "spacex"])
        self.assertEqual(argv, [])
        self.assertEqual(leagues.FROZEN["best"]["tau0"], 4.6)
        self.assertEqual(leagues.FROZEN["best"]["injuries"], "oct31")

    def test_rankings_workflow_commits_only_the_public_snapshots(self):
        text = (ROOT / ".github/workflows/rankings.yml").read_text()
        self.assertIn("workflow_dispatch:", text)
        self.assertNotIn("schedule:", text)
        self.assertIn("python tools/podcast.py --league all\n", text)
        self.assertIn("python tools/power.py --league all\n", text)
        self.assertIn("python tools/playoffs.py --league all\n", text)
        self.assertNotIn("python tools/update.py", text)
        self.assertNotIn("python tools/seal.py", text)
        self.assertNotIn("FH_REPORT_PASSWORD", text)
        self.assertNotIn("FH_POWER_TAU0", text)
        for name in ("best-league-report.js", "zbt-report.js", "oopsilons-report.js", "spacex-report.js", "tools/lock.json"):
            self.assertNotIn(name, text)
        for name in ("best-power-data.js", "best-podcast-data.js", "best-playoff-data.js",
                      "zbt-power-data.js", "zbt-podcast-data.js", "zbt-playoff-data.js",
                      "oops-power-data.js", "oops-podcast-data.js", "oops-playoff-data.js",
                      "spacex-power-data.js", "spacex-podcast-data.js", "spacex-playoff-data.js"):
            self.assertIn(name, text)
        self.assertIn("git push", text)
        self.assertIn("grep -vxE", text)

    def test_update_workflow_refreshes_power_and_luck_on_the_same_gate(self):
        text = (ROOT / ".github/workflows/update.yml").read_text()
        self.assertIn('cron: "17 * * * *"', text)
        self.assertIn('cron: "47 14 * * *"', text)
        self.assertIn('cron: "47 20 * * *"', text)
        self.assertIn("older than ~20 hours", text)
        self.assertNotIn("before 9:00 AM PT, outside that window", text)
        self.assertIn("timeout-minutes: 40", text)
        self.assertIn("fetch-depth: 0", text)
        self.assertIn("python tools/podcast.py --league all\n", text)
        self.assertIn("python tools/power.py --league all\n", text)
        self.assertIn("python tools/playoffs.py --league all\n", text)
        self.assertLess(text.find("python tools/podcast.py --league all"), text.find("python tools/power.py --league all"))
        self.assertLess(text.find("python tools/power.py --league all"), text.find("python tools/playoffs.py --league all"))
        self.assertIn("steps.update.outputs.rankings == 'true'", text)
        self.assertIn("steps.rankings.outcome == 'success'", text)
        self.assertIn("FH_REPORT_PASSWORD: ${{ secrets.FH_REPORT_PASSWORD }}", text)
        self.assertIn("push:", text)
        self.assertIn("github.event_name != 'push' || github.actor != 'github-actions[bot]'", text)
        self.assertNotIn('echo "$FH_REPORT_PASSWORD"', text)
        self.assertNotIn("echo $FH_REPORT_PASSWORD", text)
        for name in update.RANK_FILES:
            self.assertIn(name, text)
        self.assertIn("python tools/seal.py verify", text)
        self.assertNotIn("tools/power_cal.json", text)
        self.assertNotIn("tools/lock.json", text)
        self.assertNotIn("FH_POWER_TAU0", text)
        for fn in ("power.js", "podcast.js"):
            src = (ROOT / fn).read_text()
            self.assertNotIn("hourly update does not", src)
            self.assertIn("scheduled update also rewrites this view", src)
        for fn in ("power.py", "podcast.py"):
            src = (ROOT / "tools" / fn).read_text()
            self.assertNotIn("hourly update does not", src)
            self.assertIn("daily update", src)

    def test_pages_load_rank_refresh_on_power_and_luck(self):
        for fn in ("index.html", "best-league.html", "zbt.html", "oopsilons.html", "spacex-ff.html"):
            text = (ROOT / fn).read_text()
            self.assertIn('<script src="refresh-rank.js"></script>', text)
            self.assertIn('<script src="playoffs.js"></script>', text)
            self.assertLess(text.find('src="power.js"'), text.find('src="playoffs.js"'))
            self.assertLess(text.find('src="playoffs.js"'), text.find('src="refresh-rank.js"'))
            self.assertLess(text.find('data-v="power"'), text.find('data-v="podcast"'))
            self.assertLess(text.find('data-v="podcast"'), text.find('data-v="report"'))
            self.assertIn('src="fresh.js"', text)
            self.assertIn("FH_FRESH_FILES", text)
            self.assertLess(text.find('src="fresh.js"'), text.find('src="podcast.js"'))
            self.assertLess(text.find('src="lock.js"'), text.find('src="fresh.js"'))
            self.assertNotIn('-report.js"></script>', text)
            self.assertNotIn('-data.js"></script>', text)

    def test_rank_refresh_script(self):
        r = subprocess.run(["node", str(ROOT / "tools" / "test_rank_refresh.js")], cwd=str(ROOT), capture_output=True, text=True)
        if r.returncode != 0:
            self.fail(r.stdout + "\n" + r.stderr)


if __name__ == "__main__":
    if "--page" in sys.argv:
        i = sys.argv.index("--page")
        print(write_fixture_page(sys.argv[i + 1]))
    else:
        unittest.main()
