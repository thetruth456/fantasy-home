#!/usr/bin/env python3
"""Offline tests for the power, luck, and weekly-report additions.

No network, no passwords, and no writes to the repo data files.
"""
import json
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402
import leagues  # noqa: E402
import playoffs  # noqa: E402
import playoff_features as PF  # noqa: E402
import podcast  # noqa: E402
import power  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def _rec(w=0, l=0, t=0, pf=0.0):
    return dict(w=w, l=l, t=t, pf=pf)


class Stake(unittest.TestCase):
    def test_assigning_the_win_does_not_require_outscoring(self):
        # Team 1 scored 1 and team 2 scored 100. Forcing team 1's win still
        # puts the win on team 1; points for stay with whoever scored them.
        rids = [1, 2, 3, 4]
        rec = {r: _rec() for r in rids}
        pairs = {1: [(1, 2), (3, 4)]}
        draws = [{1: {1: 1.0, 2: 100.0, 3: 50.0, 4: 10.0}}]
        out = power.stake_odds(draws, rec, rids, pairs, 2, 1)
        self.assertEqual(out[1]["opp"], 2)
        self.assertEqual(out[1]["win"], 100.0)
        self.assertEqual(out[1]["loss"], 0.0)
        self.assertEqual(out[2]["win"], 100.0)
        self.assertEqual(out[2]["loss"], 0.0)

    def test_a_clinched_team_has_no_swing(self):
        rec = {1: _rec(6, 0, pf=100), 2: _rec(0, 6, pf=10)}
        draws = [{1: {1: 10.0, 2: 30.0}}]
        out = power.stake_odds(draws, rec, [1, 2], {1: [(1, 2)]}, 1, 1)
        self.assertEqual(out[1]["win"], 100.0)
        self.assertEqual(out[1]["loss"], 100.0)
        self.assertEqual(out[2]["win"], 0.0)
        self.assertEqual(out[2]["loss"], 0.0)

    def test_a_tie_can_be_assigned_either_way(self):
        rec = {1: _rec(), 2: _rec()}
        draws = [{1: {1: 5.0, 2: 5.0}}]
        out = power.stake_odds(draws, rec, [1, 2], {1: [(1, 2)]}, 1, 1)
        self.assertEqual(out[1]["win"], 100.0)
        self.assertEqual(out[1]["loss"], 0.0)
        self.assertEqual(out[2]["win"], 100.0)
        self.assertEqual(out[2]["loss"], 0.0)

    def test_missing_week_is_skipped(self):
        rec = {1: _rec(), 2: _rec()}
        draws = [{1: {1: 5.0, 2: 4.0}}]
        self.assertIsNone(power.stake_odds(draws, rec, [1, 2], {1: [(1, 2)]}, 1, 9))
        self.assertIsNone(power.stake_odds([], rec, [1, 2], {1: [(1, 2)]}, 1, 1))

    def test_best_league_stays_frozen(self):
        self.assertEqual(leagues.FROZEN["best"]["tau0"], 4.6)
        power.set_cal("best")
        self.assertEqual(power.TAU0, 4.6)
        power.set_cal("zbt")
        with open(Path(__file__).resolve().parent / "power_cal.json") as f:
            self.assertEqual(power.TAU0, json.load(f)["use"]["zbt"]["tau0"])
        power.set_cal("best")


class Clinch(unittest.TestCase):
    """Exact remaining-matchup enumeration. Points for are ignored on purpose."""

    def test_a_lead_clinches_and_a_team_with_no_path_is_out(self):
        rec = {1: power_rec(6), 2: power_rec(0), 3: power_rec(3), 4: power_rec(3)}
        out = power.playoff_clinch(rec, [1, 2, 3, 4], [(1, 2), (3, 4)], 2, 1, 1)
        self.assertTrue(out[1]["clinch"])
        self.assertTrue(out[1]["bye_clinch"])
        self.assertEqual(out[1]["scenario"], "")
        self.assertEqual(out[1]["out_if"], "Clinched")
        self.assertEqual(out[2]["out_if"], "Eliminated")
        self.assertEqual(out[3]["out_if"], "Out if they lose out")
        self.assertEqual(out[1]["best_rank"], 1)
        self.assertEqual(out[1]["worst_rank"], 1)
        self.assertTrue(out[2]["elim"])
        self.assertTrue(out[2]["bye_elim"])
        self.assertEqual(out[2]["scenario"], "")
        self.assertGreater(out[2]["best_rank"], 2)

    def test_worst_case_tie_blocks_a_clinch_and_ignores_points_for(self):
        # Team 1 has the most points for. A loss still ties two teams for the last spot,
        # and the worst ordering of that tie drops team 1 to 3rd.
        high = {1: power_rec(5, pf=1000), 2: power_rec(5, pf=100), 3: power_rec(5, pf=100), 4: power_rec(0, pf=50)}
        low = {1: power_rec(5, pf=1), 2: power_rec(5, pf=100), 3: power_rec(5, pf=100), 4: power_rec(0, pf=50)}
        games = [(1, 4), (2, 3)]
        hi = power.playoff_clinch(high, [1, 2, 3, 4], games, 2, 1, 1)
        lo = power.playoff_clinch(low, [1, 2, 3, 4], games, 2, 1, 1)
        self.assertEqual(hi, lo)
        self.assertFalse(hi[1]["clinch"])
        self.assertFalse(hi[1]["elim"])
        self.assertEqual(hi[1]["best_rank"], 1)
        self.assertEqual(hi[1]["worst_rank"], 3)
        self.assertEqual(hi[1]["scenario"], "In with 1 win")
        self.assertEqual(hi[1]["out_if"], "Out only if they lose out and lose tiebreaks")
        self.assertEqual(hi[1]["bye_scenario"], "Needs 1 win plus tiebreak help")
        self.assertTrue(hi[4]["elim"])
        self.assertEqual(hi[4]["scenario"], "")

    def test_tiebreak_only_path_is_named(self):
        # One win leaves team 4 tied for the last spot in every such outcome, and never clear of it.
        rec = {1: power_rec(5), 2: power_rec(5), 3: power_rec(5), 4: power_rec(4)}
        out = power.playoff_clinch(rec, [1, 2, 3, 4], [(1, 2), (3, 4)], 2, 1, 1)
        self.assertFalse(out[4]["clinch"])
        self.assertFalse(out[4]["elim"])
        self.assertEqual(out[4]["scenario"], "Needs 1 win plus tiebreak help")
        self.assertEqual(out[4]["out_if"], "Out unless they win out and win tiebreaks")

    def test_two_wins_can_be_guaranteed_or_need_help(self):
        # Team 1 must win both. Half of those outcomes get them in: help, not a lot of it.
        half = {1: power_rec(2), 2: power_rec(4), 3: power_rec(4), 4: power_rec(2)}
        out = power.playoff_clinch(half, [1, 2, 3, 4], [(1, 4), (1, 4), (2, 3), (2, 3)], 2, 1, 2)
        self.assertEqual(out[1]["scenario"], "Needs 2 wins plus help")
        self.assertEqual(out[1]["out_if"], "Out unless they win out and get help")
        self.assertFalse(out[1]["clinch"])
        self.assertFalse(out[1]["elim"])
        # One of four win-out outcomes works, so the help is a lot.
        lots = {1: power_rec(3), 2: power_rec(5), 3: power_rec(5), 4: power_rec(5)}
        out = power.playoff_clinch(lots, [1, 2, 3, 4], [(1, 2), (1, 3), (2, 4), (3, 4)], 2, 1, 2)
        self.assertEqual(out[1]["scenario"], "Needs to win out and lots of help")
        self.assertEqual(out[1]["out_if"], "Out unless they win out and get help")
        self.assertEqual(out[1]["best_rank"], 2)
        self.assertGreater(out[1]["worst_rank"], 2)

    def test_in_with_two_wins_requires_the_sweep(self):
        # Beating both opponents leaves team 1 tied for the bye at worst. One win can leave two teams ahead.
        rec = {1: power_rec(4), 2: power_rec(5), 3: power_rec(3), 4: power_rec(3)}
        out = power.playoff_clinch(rec, [1, 2, 3, 4], [(1, 2), (1, 3), (2, 4), (3, 4)], 2, 1, 2)
        self.assertEqual(out[1]["scenario"], "In with 2 wins")
        self.assertEqual(out[1]["out_if"], "Out if they lose 1 and lose tiebreaks")
        self.assertFalse(out[1]["clinch"])
        self.assertGreater(out[1]["worst_rank"], 2)

    def test_three_weeks_left_skips_the_enumeration(self):
        rec = {1: power_rec(9), 2: power_rec(0), 3: power_rec(0), 4: power_rec(0)}
        out = power.playoff_clinch(rec, [1, 2, 3, 4], [(1, 2)], 2, 1, 3)
        self.assertFalse(any(v["clinch"] or v["elim"] or v["scenario"] or v["out_if"] for v in out.values()))
        self.assertIsNone(out[1]["best_rank"])

    def test_finished_season_uses_points_for_then_points_against(self):
        rec = {
            1: power_rec(5, pf=100, pa=10),
            2: power_rec(5, pf=100, pa=20),
            3: power_rec(5, pf=90, pa=99),
            4: power_rec(4, pf=200, pa=1),
        }
        out = power.playoff_clinch(rec, [1, 2, 3, 4], [], 2, 1, 0)
        self.assertEqual(out[2]["best_rank"], 1)  # same wins and points for, more points against
        self.assertEqual(out[1]["best_rank"], 2)
        self.assertTrue(out[2]["bye_clinch"])
        self.assertTrue(out[1]["clinch"])
        self.assertFalse(out[1]["bye_clinch"])
        self.assertTrue(out[3]["elim"])
        self.assertTrue(out[4]["elim"])
        self.assertEqual(out[2]["out_if"], "Clinched")
        self.assertEqual(out[4]["out_if"], "Eliminated")

    def test_best_league_independent_path_names_the_games_and_the_gaps(self):
        # Week 14, after the Week 13 finals. Points are the rounded season totals.
        import scenarios
        names = {
            1: "KA13 (RIP)", 2: "CeeDees Seattle Backs", 3: "Robbie's Rowdy Team",
            4: "Hoosier Daddy", 5: "Lil bro still ass", 6: "Cooked",
            7: "MarshawnLynchPleaseSaveMe", 8: "Buck Love", 9: "Chuba Wubba Hubba",
            10: "Super Omarion Bros", 11: "THE Independent Variable", 12: "JahsifJeffyGayGriddyGang",
        }
        rec = {
            1: dict(w=4, l=9, t=0, pf=1172.2), 2: dict(w=10, l=3, t=0, pf=1529.3),
            3: dict(w=6, l=7, t=0, pf=1314.0), 4: dict(w=8, l=5, t=0, pf=1379.2),
            5: dict(w=6, l=7, t=0, pf=1210.6), 6: dict(w=8, l=5, t=0, pf=1183.8),
            7: dict(w=3, l=10, t=0, pf=1134.8), 8: dict(w=5, l=8, t=0, pf=1254.3),
            9: dict(w=7, l=6, t=0, pf=1318.9), 10: dict(w=7, l=6, t=0, pf=1448.7),
            11: dict(w=7, l=6, t=0, pf=1473.9), 12: dict(w=7, l=6, t=0, pf=1401.9),
        }
        games = [(7, 9), (6, 8), (1, 11), (2, 10), (3, 4), (5, 12)]
        out = scenarios.breakdown(rec, list(names), games, 6, 2, names)
        text = " ".join(out[11]["detail"])
        self.assertEqual(out[11]["summary"], "In with a win")
        self.assertIn("Omarion beats CeeDees", text)
        self.assertIn("Jahsif beats Lil bro", text)
        self.assertIn("Chuba beats Marshawn", text)
        self.assertIn("Hoosier beats Robbie", text)
        self.assertIn("Cooked beats Buck", text)
        self.assertIn("leads Omarion by 25", text)
        self.assertIn("Jahsif by 72", text)
        self.assertIn("Chuba by 155", text)
        self.assertIn("at least one of", text)
        self.assertIn("Omarion (vs CeeDees)", text)
        self.assertIn("Jahsif (vs Lil bro)", text)
        self.assertIn("Chuba (vs Marshawn)", text)
        self.assertIn("Robbie over Hoosier", text)
        self.assertIn("Buck over Cooked", text)
        win = out[11]["sections"][0]
        loss = out[11]["sections"][1]
        bye = out[11]["sections"][2]
        self.assertEqual(win["label"], "With a win")
        self.assertEqual(win["status"], "In")
        self.assertEqual(win["mode"], "any")
        self.assertIn({"for": 2, "over": 10, "for_name": "CeeDees", "over_name": "Omarion"}, win["needs"])
        self.assertEqual([g["gap"] for g in win["gaps"]], [25, 72, 155])
        self.assertIn("extreme week", win["note"])
        self.assertIn("Not a clinch", win["note"])
        self.assertEqual(loss["status"], "Needs help")
        self.assertEqual(loss["mode"], "any")
        self.assertEqual(sorted((n["for_name"], n["over_name"]) for n in loss["needs"]),
                         [("CeeDees", "Omarion"), ("Lil bro", "Jahsif"), ("Marshawn", "Chuba")])
        self.assertEqual(bye["label"], "Bye")
        self.assertEqual(bye["mode"], "all")
        self.assertIn({"for": 3, "over": 4, "for_name": "Robbie", "over_name": "Hoosier"}, bye["needs"])
        self.assertIn({"for": 8, "over": 6, "for_name": "Buck", "over_name": "Cooked"}, bye["needs"])
        self.assertEqual(out[2]["summary"], "In either way")
        self.assertTrue(out[2]["detail"][-1].startswith("Bye either way"))
        self.assertTrue(out[7]["summary"].startswith("Out even"))
        self.assertIn("points for", " ".join(out[3]["detail"]))
        # Two weeks still returns a sentence, without pretending one game decides it.
        two = scenarios.breakdown(
            {1: dict(w=4, l=4, t=0, pf=800), 2: dict(w=4, l=4, t=0, pf=790),
             3: dict(w=4, l=4, t=0, pf=780), 4: dict(w=4, l=4, t=0, pf=770)},
            [1, 2, 3, 4], [(1, 2), (1, 2), (3, 4), (3, 4)], 2, 1, {1: "A", 2: "B", 3: "C", 4: "D"})
        self.assertTrue(two[1]["detail"])
        self.assertNotIn("vs", " ".join(two[1]["detail"]))
        self.assertEqual([s["label"] for s in two[1]["sections"]], ["Winning both", "Losing both"])

    def test_root_for_picks_the_side_that_raises_the_odds(self):
        import scenarios
        rids = [1, 2, 3, 4]
        rec = {r: dict(w=0, l=0, t=0, pf=0.0) for r in rids}
        draws = [{1: {1: 10.0, 2: 0.0, 3: 8.0, 4: 1.0}}]
        got = power.root_odds(draws, rec, rids, {1: [(1, 2), (3, 4)]}, 1, 1)
        names = {1: "A", 2: "B", 3: "C", 4: "D"}
        # One playoff spot. C is in only when B beats A, because A outscores C.
        rows = scenarios.pick_root(3, got, names)
        self.assertEqual(rows[0]["for_name"], "B")
        self.assertEqual(rows[0]["over_name"], "A")
        self.assertEqual(rows[0]["po"], 100.0)
        self.assertEqual(rows[0]["other"], 0.0)

    def test_a_stale_seven_team_bracket_keeps_the_seed_chart(self):
        # Sleeper still has last week's 7th-place roster in the 7 seed. The chart
        # is 4v5 (plays the bye), 2v7, and 3v6, which is what this bracket was
        # when those rosters really were seeds 1 through 7.
        raw = [
            {"m": 1, "r": 1, "t1": 14, "t2": 11},
            {"m": 2, "r": 1, "t1": 5, "t2": 1},
            {"m": 3, "r": 1, "t1": 4, "t2": 3},
            {"m": 4, "r": 2, "t1": 6, "t2_from": {"w": 1}},
            {"m": 5, "r": 2, "t1_from": {"w": 2}, "t2_from": {"w": 3}},
            {"m": 6, "r": 2, "t1_from": {"l": 2}, "t2_from": {"l": 3}},
            {"p": 1, "m": 7, "r": 3, "t1_from": {"w": 4}, "t2_from": {"w": 5}},
        ]
        out = power.seven_team_chart(raw)
        by = {x["m"]: x for x in out.values()}
        self.assertEqual(by[1]["a"], ("s", 4))
        self.assertEqual(by[1]["b"], ("s", 5))
        self.assertEqual(by[2]["a"], ("s", 2))
        self.assertEqual(by[2]["b"], ("s", 7))
        self.assertEqual(by[3]["a"], ("s", 3))
        self.assertEqual(by[3]["b"], ("s", 6))
        self.assertEqual(by[4]["a"], ("s", 1))
        self.assertEqual(by[4]["b"], ("w", 1))
        self.assertEqual(by[5]["a"], ("w", 2))
        self.assertEqual(by[5]["b"], ("w", 3))
        self.assertEqual(by[7]["a"], ("w", 4))
        self.assertEqual(by[7]["b"], ("w", 5))
        self.assertTrue(by[7]["final"])
        self.assertFalse(by[1]["final"])
        self.assertIsNone(power.seven_team_chart([{"p": 1, "m": 1, "r": 1, "t1": 1, "t2": 2}]))

    def test_a_finished_matchup_is_added_and_then_dropped_from_the_rest(self):
        # Week 13 final: 107.58 beats 106.86, so a 7-5 team goes to 7-6 and the
        # points for include that game. The head-to-head is no longer remaining.
        rec = {
            1: dict(w=7, l=5, t=0, pf=1367.10, pa=0.0, scores=[1367.10]),
            7: dict(w=2, l=10, t=0, pf=1027.20, pa=0.0, scores=[1027.20]),
        }
        power.fold_result(rec, 7, 1, {7: 107.58, 1: 106.86})
        self.assertEqual((rec[1]["w"], rec[1]["l"], rec[1]["t"]), (7, 6, 0))
        self.assertAlmostEqual(rec[1]["pf"], 1473.96)
        self.assertEqual(rec[7]["w"], 3)
        self.assertEqual(power.drop_pairs([(7, 1), (2, 6), (1, 7)], [(1, 7)]), [(2, 6)])

    def test_one_loss_can_miss_only_with_other_results(self):
        # Team 3 is safe if it wins both. One loss is fatal only in some of the other results.
        rec = {1: power_rec(5), 2: power_rec(5), 3: power_rec(4), 4: power_rec(3)}
        out = power.playoff_clinch(rec, [1, 2, 3, 4], [(1, 4), (1, 4), (2, 3), (2, 3)], 2, 1, 2)
        self.assertEqual(out[3]["scenario"], "In with 2 wins")
        self.assertEqual(out[3]["out_if"], "Out if they lose 1 and get no help")
        # One loss is enough on its own: every such outcome is out even if tiebreaks go their way.
        alone = {1: power_rec(3), 2: power_rec(4), 3: power_rec(4), 4: power_rec(3)}
        out = power.playoff_clinch(alone, [1, 2, 3, 4], [(1, 2), (1, 2), (3, 4), (3, 4)], 2, 1, 2)
        self.assertEqual(out[1]["out_if"], "Out if they lose 1")


def power_rec(w=0, l=0, t=0, pf=0.0, pa=0.0):
    return dict(w=w, l=l, t=t, pf=pf, pa=pa)


class LuckMath(unittest.TestCase):
    def setUp(self):
        self.scores = {1: {1: 10.0, 2: 5.0, 3: 8.0, 4: 7.0}, 2: {1: 3.0, 2: 6.0, 3: 9.0, 4: 4.0}}
        self.pairs = {1: [(1, 2), (3, 4)], 2: [(1, 3), (2, 4)]}

    def test_schedule_swap_diagonal_is_the_real_record_and_skips_playing_yourself(self):
        sw = podcast.schedule_swap(self.scores, self.pairs)
        self.assertEqual(sw[1][1], [1, 1, 0])
        # Team 2 played team 1 in week 1, so that week is left out. Week 2, team 1's 3 loses to team 4's 4.
        self.assertEqual(sw[1][2], [0, 1, 0])
        self.assertEqual(sw[2][2], [1, 1, 0])

    def test_allplay_counts_every_opponent_and_only_the_weeks_it_is_given(self):
        one = podcast.allplay({1: self.scores[1]})
        self.assertEqual(one[1], [3, 0, 0])
        self.assertEqual(one[2], [0, 3, 0])
        self.assertEqual(one[3], [2, 1, 0])
        self.assertEqual(one[4], [1, 2, 0])
        both = podcast.allplay(self.scores)
        self.assertEqual(both[1][0] + both[1][1] + both[1][2], 6)

    def test_final_weeks_drop_a_week_that_is_not_over(self):
        sched = [
            dict(week=1, status="complete"),
            dict(week=2, status="complete"),
            dict(week=2, status="pre_game"),
        ]
        self.assertEqual(podcast.final_weeks(sched, [1, 2, 3]), [1])

    def test_bench_gap_respects_flex_and_refuses_a_second_quarterback(self):
        slots = ["QB", "RB", "WR", "FLEX"]
        m = dict(roster_id=1, starters=["qb", "rb", "wr8", "0"], points=23,
                 players=["qb", "rb", "wr8", "wr12"],
                 players_points={"qb": 10, "rb": 5, "wr8": 8, "wr12": 12})
        got = podcast.bench_gap(slots, power.lineup, [m], lambda pid: {"qb": "QB", "rb": "RB", "wr8": "WR", "wr12": "WR"}[pid])
        self.assertAlmostEqual(got[1]["left"], 12)
        self.assertAlmostEqual(got[1]["opt"], 35)
        self.assertAlmostEqual(got[1]["actual"], 23)
        self.assertAlmostEqual(got[1]["gap"], 12)
        m2 = dict(roster_id=2, starters=["qb", "rb", "0"], points=15,
                  players=["qb", "rb", "qb2"], players_points={"qb": 10, "rb": 5, "qb2": 30})
        got2 = podcast.bench_gap(["QB", "RB", "FLEX"], power.lineup, [m2], lambda pid: "QB" if pid.startswith("qb") else "RB")
        self.assertAlmostEqual(got2[2]["opt"], 35)  # QB 30, RB 5; the other QB cannot fill FLEX
        self.assertAlmostEqual(got2[2]["gap"], 20)
        self.assertAlmostEqual(got2[2]["left"], 30)


class Weekly(unittest.TestCase):
    def test_playoff_index_uses_points_allowed_and_skips_a_bye(self):
        sched = [
            dict(week=1, home="AAA", away="BBB", status="complete"),
            dict(week=1, home="DDD", away="EEE", status="complete"),
            dict(week=15, home="CCC", away="BBB"),
            dict(week=16, home="CCC", away="AAA"),
        ]
        rows = {1: [
            dict(player_id="a", team="AAA", stats={"pts": 30}),
            dict(player_id="b", team="BBB", stats={"pts": 10}),
        ]}
        allowed, league = build.points_allowed(sched, rows, lambda pid: "WR", lambda st, pos: st["pts"], [1])
        self.assertAlmostEqual(allowed["BBB"]["WR"], 30)
        self.assertAlmostEqual(allowed["AAA"]["WR"], 10)
        self.assertAlmostEqual(allowed["DDD"]["WR"], 0)
        self.assertAlmostEqual(league["WR"], 10)
        self.assertEqual(build.playoff_index("CCC", "WR", sched, allowed, league), 2.0)
        self.assertIsNone(build.playoff_index("", "WR", sched, allowed, league))
        self.assertIsNone(build.playoff_index("CCC", "QB", sched, allowed, league))

    def test_trade_targets_name_the_surplus_not_the_starters(self):
        def roster(rid, owner, pids):
            return dict(roster_id=rid, owner_id=owner, players=pids, reserve=[])
        rosters = [
            roster(1, "kyle", ["rb40"]),
            roster(2, "deep", ["rb5", "rb10", "rb20", "rb22"]),
            roster(3, "even", ["rb8", "rb12"]),
            roster(4, "hurt", ["rb3", "rb6", "rb9"]),
        ]
        users = [
            dict(user_id="kyle", display_name="kfelder30", metadata=dict(team_name="North")),
            dict(user_id="deep", display_name="deep", metadata=dict(team_name="Deep")),
            dict(user_id="even", display_name="even", metadata=dict(team_name="Even")),
            dict(user_id="hurt", display_name="hurt", metadata=dict(team_name="Hurt")),
        ]
        values = {
            "rb40": dict(name="Thin Back", pos="RB", team="GB", rank=40, status=""),
            "rb5": dict(name="Stud Back", pos="RB", team="DET", rank=5, status=""),
            "rb10": dict(name="Second Back", pos="RB", team="DET", rank=10, status=""),
            "rb20": dict(name="Spare Back", pos="RB", team="PHI", rank=20, status=""),
            "rb22": dict(name="Extra Back", pos="RB", team="PHI", rank=22, status=""),
            "rb8": dict(name="Even One", pos="RB", team="KC", rank=8, status=""),
            "rb12": dict(name="Even Two", pos="RB", team="KC", rank=12, status=""),
            "rb3": dict(name="Hurt Stud", pos="RB", team="SF", rank=3, status="IR"),
            "rb6": dict(name="Hurt Two", pos="RB", team="SF", rank=6, status=""),
            "rb9": dict(name="Hurt Three", pos="RB", team="SF", rank=9, status=""),
        }
        slots = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX"]
        got = build.trade_targets(rosters, users, "kyle", values, slots, 12, "ros")
        self.assertEqual(got["team"], "North")
        rb = next(p for p in got["positions"] if p["pos"] == "RB")
        self.assertEqual(rb["have"], 0)
        self.assertEqual(rb["need"], 2)
        names = {c["name"] for t in rb["teams"] for c in t["candidates"]}
        self.assertIn("Spare Back", names)
        self.assertIn("Extra Back", names)
        self.assertNotIn("Stud Back", names)
        self.assertNotIn("Second Back", names)
        self.assertNotIn("Even One", names)
        self.assertNotIn("Hurt Stud", names)
        self.assertTrue(all(t["name"] != "North" for t in rb["teams"]))

    def test_no_ranks_names_nobody(self):
        rosters = [dict(roster_id=1, owner_id="kyle", players=["a"], reserve=[])]
        users = [dict(user_id="kyle", display_name="kfelder30", metadata=dict(team_name="North"))]
        values = {"a": dict(name="A", pos="RB", team="GB", rank=None, status="")}
        got = build.trade_targets(rosters, users, "kyle", values, ["RB", "RB"], 12, "none")
        self.assertEqual(got["positions"], [])
        self.assertIn("No rest-of-season", got["note"])

    def test_projection_fallback_ranks_by_points(self):
        rosters = [dict(roster_id=1, owner_id="kyle", players=["a", "b"], reserve=[])]
        values, src = build.roster_values(
            rosters, {}, None,
            {"a": dict(stats={"pts": 10}, player=dict(position="RB", first_name="Low", last_name="Back")),
             "b": dict(stats={"pts": 40}, player=dict(position="RB", first_name="High", last_name="Back"))},
            lambda st, pos: st["pts"])
        self.assertEqual(src, "proj")
        self.assertEqual(values["b"]["rank"], 1)
        self.assertEqual(values["a"]["rank"], 2)
        self.assertIsNone(build.positional_rank("RB", "WR3"))
        self.assertEqual(build.positional_rank("WR", "WR3"), 3)

    def test_faab_remaining_and_priority_when_the_league_does_not_use_it(self):
        users = [dict(user_id="kyle", display_name="kfelder30", metadata=dict(team_name="North")),
                 dict(user_id="other", display_name="other", metadata=dict(team_name="Other"))]
        rosters = [
            dict(roster_id=1, owner_id="kyle", settings=dict(waiver_budget_used=71, waiver_position=9)),
            dict(roster_id=2, owner_id="other", settings=dict(waiver_budget_used=-3, waiver_position=1)),
        ]
        faab = build.waiver_snapshot(dict(settings=dict(waiver_type=2, waiver_budget=100)), rosters, users, "kyle")
        self.assertEqual(faab["mode"], "faab")
        by = {r["name"]: r for r in faab["rows"]}
        self.assertEqual(by["North"]["remaining"], 29)
        self.assertTrue(by["North"]["you"])
        self.assertEqual(by["Other"]["remaining"], 103)
        self.assertEqual(faab["rows"][0]["name"], "Other")
        pri = build.waiver_snapshot(dict(settings=dict(waiver_type=0, waiver_budget=100)), rosters, users, "kyle")
        self.assertEqual(pri["mode"], "priority")
        self.assertNotIn("budget", pri)
        self.assertEqual([r["priority"] for r in pri["rows"]], [1, 9])


def _slate(pairs):
    rows = []
    for i, (a, b) in enumerate(pairs, 1):
        rows.append(dict(matchup_id=i, roster_id=a, points=0))
        rows.append(dict(matchup_id=i, roster_id=b, points=0))
    return rows


class FinalSeason(unittest.TestCase):
    """Regular season ended after week 14. Week 15 is the playoff bracket, not a slate."""

    def _matchups(self):
        return {w: _slate([(1, 2), (3, 4)]) for w in range(1, 15)}

    def test_last_scored_week_is_the_last_regular_week_and_week_15_is_not_read(self):
        class Boom(dict):
            def __getitem__(self, key):
                if key == 15:
                    raise AssertionError("looked up week 15")
                return dict.__getitem__(self, key)

        M = Boom(self._matchups())
        # last scored week 14, next week 15, playoffs start at 15, no week 15 loaded.
        self.assertTrue(power.regular_season_over(15, 15, 14, M, 4))
        self.assertEqual(power.history_last(14, 14), 13)
        # A full week 14 is still in season. The Monte Carlo path stays in place.
        self.assertFalse(power.regular_season_over(14, 15, 14, M, 4))
        self.assertFalse(power.regular_season_over(10, 15, 14, M, 4))
        self.assertEqual(power.history_last(10, 14), 10)

    def test_a_partial_playoff_slate_is_not_a_remaining_regular_season(self):
        partial = {14: [dict(matchup_id=1, roster_id=1), dict(matchup_id=1, roster_id=2)]}
        self.assertTrue(power.regular_season_over(14, 15, 14, partial, 4))
        empty = {w: [] for w in range(1, 15)}
        self.assertFalse(power.regular_season_over(1, 15, 14, empty, 4))
        self.assertFalse(power.regular_season_over(10, 15, 14, empty, 4))
        self.assertTrue(power.regular_season_over(14, 15, 14, empty, 4))
        # Even a full pairing on the playoff week does not count as regular season.
        loaded = self._matchups()
        loaded[15] = _slate([(1, 2), (3, 4)])
        self.assertTrue(power.regular_season_over(15, 15, 14, loaded, 4))

    def test_final_rows_use_completed_weeks_and_the_actual_standings(self):
        rec = {
            1: power_rec(10, 4, pf=1500, pa=1100),
            2: power_rec(9, 5, pf=1400, pa=1200),
            3: power_rec(8, 6, pf=1300, pa=1250),
            4: power_rec(1, 13, pf=900, pa=1600),
        }
        # Team 4 scored the most per game and missed the playoffs. Rank follows that,
        # not a simulated playoff rate.
        ppg = {1: 100.0, 2: 110.0, 3: 105.0, 4: 140.0}
        team = {r: dict(rid=r, name="T%s" % r, user="u%s" % r) for r in rec}
        clin = power.playoff_clinch(rec, [1, 2, 3, 4], [], 2, 1, 0)
        rows = power.final_power_rows(team, rec, ppg, 12.0, clin, None, None, 2, 14)
        by = {x["rid"]: x for x in rows}
        self.assertEqual(rows[0]["rid"], 4)
        self.assertEqual(by[4]["rank"], 1)
        self.assertEqual(by[4]["strength"], 140.0)
        self.assertEqual(by[4]["playoff"], 0.0)
        self.assertTrue(by[4]["elim"])
        self.assertEqual(by[4]["title"], 0.0)
        self.assertEqual(by[1]["playoff"], 100.0)
        self.assertEqual(by[1]["first"], 100.0)
        self.assertEqual(by[1]["bye"], 100.0)
        self.assertTrue(by[1]["clinch"])
        self.assertTrue(by[1]["bye_clinch"])
        self.assertIsNone(by[1]["title"])
        self.assertIsNone(by[1]["final"])
        self.assertEqual(by[2]["playoff"], 100.0)
        self.assertEqual(by[2]["first"], 0.0)
        self.assertEqual(by[2]["bye"], 0.0)
        self.assertIsNone(by[2]["title"])
        self.assertTrue(by[3]["elim"])
        self.assertEqual(by[3]["playoff"], 0.0)
        for x in rows:
            self.assertEqual(x["left"], [])
            self.assertIsNone(x["sos"])
            self.assertIsNone(x["proj"])
            self.assertIsNone(x["wk"])
            self.assertIn(x["playoff"], (0.0, 100.0))
            self.assertEqual(x["power"], x["ap"])
            self.assertEqual(x["games"], 14)
        raw = power.allplay_rate(ppg, 12.0, [1, 2, 3, 4])
        self.assertAlmostEqual(sum(raw.values()), 200.0, places=6)
        self.assertGreater(raw[4], raw[2])
        self.assertGreater(raw[2], raw[1])
        # A decided final fills the title. It does not invent one before that.
        self.assertIsNone(power.bracket_champion([{"p": 1, "m": 5, "r": 3, "w": None, "l": None}]))
        raw = [{"p": 1, "m": 5, "r": 3, "w": 2, "l": 1}]
        self.assertEqual(power.bracket_champion(raw), 2)
        decided = power.final_power_rows(team, rec, ppg, 12.0, clin, 2, (2, 1), 2, 14)
        got = {x["rid"]: x for x in decided}
        self.assertEqual(got[2]["title"], 100.0)
        self.assertEqual(got[1]["title"], 0.0)
        self.assertEqual(got[4]["title"], 0.0)
        self.assertEqual(got[2]["final"], 100.0)
        self.assertEqual(got[1]["final"], 100.0)
        self.assertEqual(got[4]["final"], 0.0)
        self.assertEqual(got[4]["rank"], 1)

    def test_history_stops_before_the_playoff_week(self):
        # last scored week == reg_end. The old history loop then read M[15].
        asked = []

        def proj(season, week, season_type):
            if int(week) >= 15:
                raise AssertionError("projection week %s" % week)
            asked.append(int(week))
            return [
                {"player_id": "p1", "team": "AAA", "stats": {"pass_yd": 10}},
                {"player_id": "p2", "team": "BBB", "stats": {"pass_yd": 8}},
            ]

        def stats(season, week, season_type):
            if int(week) >= 15:
                raise AssertionError("stats week %s" % week)
            return []

        class Boom(dict):
            def __getitem__(self, key):
                if int(key) >= 15:
                    raise AssertionError("matchup week %s" % key)
                return dict.__getitem__(self, key)

        def week_rows(w):
            return [
                dict(matchup_id=1, roster_id=1, points=10, players=["p1"]),
                dict(matchup_id=1, roster_id=2, points=8, players=["p2"]),
            ]

        M = Boom({w: week_rows(w) for w in range(1, 15)})
        sched = [{"week": w, "home": "AAA", "away": "BBB"} for w in range(1, 15)]
        players = {"p1": {"position": "QB", "team": "AAA"}, "p2": {"position": "QB", "team": "BBB"}}
        prior = ({1: 0.0, 2: 0.0}, {1: 0.0, 2: 0.0}, None, 0.0)
        old = power.NPATH
        power.NPATH = 2
        try:
            with unittest.mock.patch.object(power.S, "sleeper_projections", proj), unittest.mock.patch.object(power.S, "sleeper_stats", stats):
                out = power.history("2026", 14, 14, 2, ["QB"], lambda s: float(s.get("pass_yd") or 0), [1, 2], M, lambda w: [(1, 2)], sched, {}, players, 10.0, 1, prior, 0)
        finally:
            power.NPATH = old
        self.assertEqual(out[-1]["week"], 13)
        self.assertNotIn(15, asked)
        self.assertIn(14, asked)


class ChampionshipOdds(unittest.TestCase):
    """Championship percents stay honest: they sum to 100, and a team that is out is 0."""

    BR = [
        dict(m=1, r=1, a=("s", 2), b=("s", 3), final=False),
        dict(m=2, r=2, a=("s", 1), b=("w", 1), final=True),
    ]
    RAW = [
        {"m": 1, "r": 1, "t1": 2, "t2": 3, "w": None, "l": None},
        {"p": 1, "m": 2, "r": 2, "t1": 1, "t2": None, "t1_from": None, "t2_from": {"w": 1}, "w": None, "l": None},
    ]

    def test_known_field_titles_sum_to_about_100_and_outsiders_stay_out(self):
        mu = {15: {1: 120.0, 2: 100.0, 3: 90.0, 4: 80.0}, 16: {1: 120.0, 2: 100.0, 3: 90.0, 4: 80.0}}
        odds = power.title_odds_known(self.BR, self.RAW, [1, 2, 3], mu, 15, 400, 7, None, 1.0, 12.0, 0.0)
        filled = power.fill_title([1, 2, 3, 4], odds, {1, 2, 3})
        self.assertAlmostEqual(sum(filled.values()), 100.0, delta=0.4)
        self.assertEqual(filled[4], 0.0)
        self.assertGreater(filled[1], filled[3])

    def test_a_decided_game_eliminates_the_loser(self):
        raw = [
            {"m": 1, "r": 1, "t1": 2, "t2": 3, "w": 2, "l": 3},
            {"p": 1, "m": 2, "r": 2, "t1": 1, "t2": 2, "t2_from": {"w": 1}, "w": None, "l": None},
        ]
        self.assertEqual(power.bracket_losers(raw), {3})
        mu = {16: {1: 110.0, 2: 100.0, 3: 200.0}}
        odds = power.title_odds_known(self.BR, raw, [1, 2, 3], mu, 15, 300, 11, None, 1.0, 8.0, 0.0,
                                      decided={1: 2})
        filled = power.fill_title([1, 2, 3], odds, power.title_alive([1, 2, 3], {1, 2, 3}, raw))
        self.assertEqual(filled[3], 0.0)
        self.assertAlmostEqual(filled[1] + filled[2], 100.0, delta=0.4)
        self.assertGreater(filled[1], 0.0)
        self.assertGreater(filled[2], 0.0)

    def test_the_champion_is_100_and_everyone_else_is_0(self):
        raw = [{"p": 1, "m": 2, "r": 2, "t1": 1, "t2": 2, "w": 2, "l": 1}]
        self.assertEqual(power.bracket_champion(raw), 2)
        alive = power.title_alive([1, 2, 3], {1, 2}, raw)
        self.assertEqual(alive, {2})
        filled = power.fill_title([1, 2, 3], {2: 100.0}, alive)
        self.assertEqual(filled, {1: 0.0, 2: 100.0, 3: 0.0})

    def test_adding_title_odds_does_not_change_playoff_or_bye_percents(self):
        rids = [1, 2, 3, 4]
        mu = {1: {1: 110.0, 2: 100.0, 3: 90.0, 4: 80.0}}
        rec = {r: [0.0, 0.0] for r in rids}
        play = dict(BR=self.BR, pstart=2, mu={2: {1: 110.0, 2: 100.0, 3: 90.0, 4: 80.0}, 3: {1: 110.0, 2: 100.0, 3: 90.0, 4: 80.0}}, inj=None, k=1.0)
        plain = power.sim_odds(mu, rec, rids, lambda w: [(1, 2), (3, 4)], 3, 10.0, 0.0, 200, 21, nbye=1)
        titled = power.sim_odds(mu, rec, rids, lambda w: [(1, 2), (3, 4)], 3, 10.0, 0.0, 200, 21, nbye=1, play=play)
        self.assertEqual(plain["po"], titled["po"])
        self.assertEqual(plain["bye"], titled["bye"])
        self.assertAlmostEqual(sum(titled["title"].values()), 100.0, delta=0.4)
        if titled["po"][4] == 0:
            self.assertEqual(titled["title"][4], 0.0)

    def test_live_week_uses_locked_points_for_finished_starters(self):
        slots = ["QB"]
        team = {1: dict(players=["a"]), 2: dict(players=["b"])}
        matchups = [
            dict(roster_id=1, starters=["a"], starters_points=[22.0], players_points={"a": 22.0}),
            dict(roster_id=2, starters=["b"], starters_points=[4.0], players_points={"b": 4.0}),
        ]
        proj = {"a": {"team": "AAA", "stats": {"pass_yd": 10}}, "b": {"team": "BBB", "stats": {"pass_yd": 30}}}
        players = {"a": {"position": "QB", "team": "AAA"}, "b": {"position": "QB", "team": "BBB"}}
        done = {(15, "AAA")}
        live, left = set(), {}
        got = power.live_week_outlook(slots, matchups, team, [1, 2], players, proj, lambda s: float(s.get("pass_yd") or 0),
                                      {}, "best", 15, done, live, left, {})
        self.assertEqual(got["locked"][1], 22.0)
        self.assertEqual(got["rem"][1], 0.0)
        self.assertEqual(got["locked"][2], 0.0)
        self.assertGreater(got["rem"][2], 0.0)

    def test_playoff_history_points_are_required_by_the_chart_series(self):
        # The postseason writer appends week 14 and later playoff weeks. This checks
        # the helper that marks a team out once the winners bracket has beaten them.
        raw = [
            {"m": 1, "r": 1, "t1": 4, "t2": 5, "w": 5, "l": 4},
            {"m": 2, "r": 1, "t1": 3, "t2": 6, "w": None, "l": None},
            {"m": 3, "r": 2, "t1": 1, "t2_from": {"w": 1}, "w": None, "l": None},
            {"m": 4, "r": 2, "t1": 2, "t2_from": {"w": 2}, "w": None, "l": None},
            {"p": 1, "m": 6, "r": 3, "t1_from": {"w": 3}, "t2_from": {"w": 4}, "w": None, "l": None},
        ]
        self.assertIn(4, power.bracket_losers(raw))
        self.assertNotIn(5, power.bracket_losers(raw))

    def test_reach_the_final_uses_the_same_bracket_as_the_title(self):
        mu = {15: {1: 120.0, 2: 100.0, 3: 90.0}, 16: {1: 120.0, 2: 100.0, 3: 90.0}}
        rates = power.bracket_rates_known(self.BR, self.RAW, [1, 2, 3], mu, 15, 400, 7, None, 1.0, 12.0, 0.0)
        title = power.title_odds_known(self.BR, self.RAW, [1, 2, 3], mu, 15, 400, 7, None, 1.0, 12.0, 0.0)
        self.assertEqual(rates["title"], title)
        self.assertAlmostEqual(sum(rates["title"].values()), 100.0, delta=0.4)
        self.assertAlmostEqual(sum(rates["reach"].values()), 200.0, delta=0.6)
        for rid in (1, 2, 3):
            self.assertGreaterEqual(rates["reach"][rid] + 0.05, rates["title"][rid])

    def test_consolation_last_place_is_the_worst_consolation_finish(self):
        raw = [
            {"m": 1, "r": 1, "t1": 3, "t2": 4},
            {"m": 2, "r": 1, "t1": 5, "t2": 6},
            {"m": 3, "r": 2, "t1": 1, "t2_from": {"w": 1}},
            {"m": 4, "r": 2, "t1": 2, "t2_from": {"w": 2}},
            {"p": 5, "m": 5, "r": 2, "t1_from": {"l": 1}, "t2_from": {"l": 2}},
            {"p": 1, "m": 6, "r": 3, "t1_from": {"w": 3}, "t2_from": {"w": 4}},
            {"p": 3, "m": 7, "r": 3, "t1_from": {"l": 3}, "t2_from": {"l": 4}},
        ]
        order = [10, 11, 1, 2, 3, 4, 5, 6]
        chart = power.consolation_chart(raw, order, 2)
        self.assertEqual(power.consolation_mode(raw), "consolation")
        # Higher score wins. Team 6 loses both of its games and finishes last.
        strength = {1: 130, 2: 120, 3: 110, 4: 100, 5: 90, 6: 40}
        def game(a, b, week, match):
            return a if strength[a] >= strength[b] else b
        won, lost = power.play_consolation(chart, order[2:], 15, game)
        places = power.consolation_places(chart, won, lost, order[2:], 2, 8)
        self.assertEqual(places[6], 8)
        self.assertEqual(power.last_place_team(chart, won, lost, order[2:], 2, 8), 6)
        self.assertIn("11th and 12th", power.last_place_rule(12, 6, "consolation"))
        self.assertIn("12th", power.last_place_rule(12, 6, "consolation"))
        self.assertIn("14th", power.last_place_rule(14, 7, "consolation"))
        self.assertIn("no placement game", power.last_place_rule(14, 7, "consolation"))

    def test_zbt_consolation_team_with_no_placement_game_finishes_last(self):
        raw = [
            {"m": 1, "r": 1, "t1": 4, "t2": 5},
            {"m": 2, "r": 1, "t1": 6, "t2": 7},
            {"m": 3, "r": 1, "t1": 8, "t2": 9},
            {"m": 4, "r": 2, "t1": 3, "t2_from": {"w": 1}},
            {"m": 5, "r": 2, "t1_from": {"w": 2}, "t2_from": {"w": 3}},
            {"m": 6, "r": 2, "t1_from": {"l": 2}, "t2_from": {"l": 3}},
            {"p": 1, "m": 7, "r": 3, "t1_from": {"w": 4}, "t2_from": {"w": 5}},
            {"p": 3, "m": 8, "r": 3, "t1_from": {"l": 4}, "t2_from": {"l": 5}},
            {"p": 5, "m": 9, "r": 3, "t1_from": {"l": 1}, "t2_from": {"w": 6}},
        ]
        order = [1, 2, 10, 11, 12, 13, 14, 3, 4, 5, 6, 7, 8, 9]
        chart = power.consolation_chart(raw, order, 7)
        strength = {3: 140, 4: 130, 5: 120, 6: 110, 7: 100, 8: 90, 9: 40}
        def game(a, b, week, match):
            return a if strength[a] >= strength[b] else b
        won, lost = power.play_consolation(chart, order[7:], 15, game)
        places = power.consolation_places(chart, won, lost, order[7:], 7, 14)
        self.assertEqual(places[9], 14)
        self.assertEqual(power.last_place_team(chart, won, lost, order[7:], 7, 14), 9)
        self.assertEqual(sorted(places.values()), list(range(8, 15)))

    def test_adding_reach_and_last_does_not_change_title_odds(self):
        rids = [1, 2, 3, 4]
        mu = {1: {1: 110.0, 2: 100.0, 3: 90.0, 4: 80.0}}
        rec = {r: [0.0, 0.0] for r in rids}
        bracket = [dict(m=1, r=1, a=("s", 1), b=("s", 2), final=True)]
        play = dict(BR=bracket, pstart=2, mu={2: {1: 110.0, 2: 100.0, 3: 90.0, 4: 80.0}}, inj=None, k=1.0)
        titled = power.sim_odds(mu, rec, rids, lambda w: [(1, 2), (3, 4)], 2, 10.0, 0.0, 200, 21, nbye=1, play=play)
        play2 = dict(play)
        play2["CB"] = [dict(m=1, r=1, a=("s", 1), b=("s", 2), p=1)]
        play2["mode"] = "consolation"
        both = power.sim_odds(mu, rec, rids, lambda w: [(1, 2), (3, 4)], 2, 10.0, 0.0, 200, 21, nbye=1, play=play2)
        self.assertEqual(titled["po"], both["po"])
        self.assertEqual(titled["bye"], both["bye"])
        self.assertEqual(titled["title"], both["title"])
        self.assertAlmostEqual(sum(both["reach"].values()), 200.0, delta=0.6)
        for rid in rids:
            self.assertGreaterEqual(both["reach"][rid] + 0.05, both["title"][rid])


class Playoffs(unittest.TestCase):
    def test_history_keeps_winners_bracket_games_and_matches_user_ids(self):
        teams = [
            dict(rid=1, uid="u1", name="North", starters=[], players=[]),
            dict(rid=2, uid="u2", name="South", starters=[], players=[]),
            dict(rid=3, uid="u3", name="East", starters=[], players=[]),
        ]
        games = [
            dict(season="2025", week=16, round="Championship", uid_a="u1", uid_b="u2", pts_a=120.5, pts_b=110.0),
            dict(season="2024", week=15, round="Round 1", uid_a="u2", uid_b="u1", pts_a=99.0, pts_b=101.25),
            dict(season="2024", week=15, round="Round 1", uid_a="u1", uid_b="gone", pts_a=100.0, pts_b=90.0),
        ]
        pairs = playoffs.pair_history(teams, games)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]["name_a"], "North")
        self.assertEqual(pairs[0]["name_b"], "South")
        self.assertEqual(pairs[0]["wins_a"], 2)
        self.assertEqual(pairs[0]["wins_b"], 0)
        self.assertEqual(len(pairs[0]["games"]), 2)
        self.assertEqual(pairs[0]["games"][0]["pts_a"], 101.25)
        note = playoffs.history_note(["2025", "2024"], pairs)
        self.assertNotIn("gone", note)
        self.assertNotIn("Sleeper user id", note)
        self.assertIn("2024–2025", note)

    def test_empty_history_says_so_instead_of_inventing_games(self):
        self.assertIn("first season", playoffs.past_note([]))
        self.assertIn("first season", playoffs.history_note([], []))
        self.assertIn("None of the current teams met", playoffs.history_note(["2025"], []))
        self.assertNotIn("Sleeper user id", playoffs.history_note(["2025"], []))
        self.assertEqual(playoffs.pair_history(
            [dict(rid=1, uid="u1", name="North", starters=[], players=[])], []), [])

    def test_regular_season_weeks_are_not_read_as_playoff_games(self):
        league = {"league_id": "L", "season": "2025", "settings": {"playoff_week_start": 15}}
        bracket = [
            {"m": 1, "r": 1, "t1": 1, "t2": 2, "w": 1, "l": 2},
            {"m": 6, "r": 3, "p": 1, "t1": 1, "t2": 2, "w": 1, "l": 2},
        ]
        rosters = [dict(roster_id=1, owner_id="u1"), dict(roster_id=2, owner_id="u2")]
        matchups = {
            15: [dict(matchup_id=1, roster_id=1, points=110.0), dict(matchup_id=1, roster_id=2, points=90.0)],
            17: [dict(matchup_id=1, roster_id=1, points=130.0), dict(matchup_id=1, roster_id=2, points=100.0)],
            8: [dict(matchup_id=1, roster_id=1, points=200.0), dict(matchup_id=1, roster_id=2, points=50.0)],
        }

        def fake_get(path):
            if path.endswith("/winners_bracket"):
                return bracket
            if path.endswith("/rosters"):
                return rosters
            if "/matchups/" in path:
                return matchups[int(path.rsplit("/", 1)[-1])]
            raise AssertionError(path)

        orig = playoffs.get
        playoffs.get = fake_get
        try:
            games = playoffs.season_playoff_games(league, {"u1", "u2"})
        finally:
            playoffs.get = orig
        self.assertEqual([g["week"] for g in games], [15, 17])
        self.assertEqual(games[1]["round"], "Championship")
        self.assertTrue(all(g["week"] >= 15 for g in games))

    def test_team_outlook_averages_starter_playoff_sos(self):
        sched = [
            dict(week=1, home="AAA", away="BBB", status="complete"),
            dict(week=1, home="DDD", away="EEE", status="complete"),
            dict(week=15, home="CCC", away="BBB"),
            dict(week=16, home="CCC", away="AAA"),
        ]
        rows = {1: [
            dict(player_id="a", team="AAA", stats={"pts": 30}),
            dict(player_id="b", team="BBB", stats={"pts": 10}),
        ]}
        allowed, league = build.points_allowed(sched, rows, lambda pid: "WR", lambda st, pos: st["pts"], [1])
        players = {
            "wr1": {"position": "WR", "team": "CCC"},
            "wr2": {"position": "WR", "team": "CCC"},
        }
        team = dict(rid=1, name="North", starters=["wr1", "wr2"], players=["wr1", "wr2", "bench"])
        got = playoffs.team_outlook(team, players, sched, allowed, league)
        self.assertEqual(got["used"], "starters")
        self.assertEqual(got["n"], 2)
        self.assertEqual(got["overall"], 2.0)
        self.assertEqual(got["weeks"]["15"], 3.0)
        self.assertEqual(got["weeks"]["16"], 1.0)

    def test_outlook_falls_back_to_the_roster_when_starters_are_empty(self):
        sched = [
            dict(week=1, home="AAA", away="BBB", status="complete"),
            dict(week=15, home="CCC", away="BBB"),
            dict(week=16, home="CCC", away="AAA"),
        ]
        rows = {1: [
            dict(player_id="a", team="AAA", stats={"pts": 30}),
            dict(player_id="b", team="BBB", stats={"pts": 10}),
        ]}
        allowed, league = build.points_allowed(sched, rows, lambda pid: "WR", lambda st, pos: st["pts"], [1])
        players = {"wr1": {"position": "WR", "team": "CCC"}}
        team = dict(rid=1, name="North", starters=[], players=["wr1"])
        got = playoffs.team_outlook(team, players, sched, allowed, league)
        self.assertEqual(got["used"], "roster")
        self.assertEqual(got["overall"], 1.0)

    def test_head_to_head_preview_keeps_the_named_sides(self):
        pair = dict(rid_a=1, rid_b=2, wins_a=2, wins_b=0, ties=0,
                    games=[dict(season="2024", week=15, round="Round 1", pts_a=120.0, pts_b=90.0)])
        got = PF.h2h_for(pair, 2, 1)
        self.assertEqual(got["wins_a"], 0)
        self.assertEqual(got["wins_b"], 2)
        self.assertEqual(got["games"][0]["pts_a"], 90.0)
        empty = PF.h2h_for(None, 1, 2)
        self.assertIn("have not met", empty["note"])

    def test_best_lineup_gap_uses_flex_and_real_points(self):
        slots = ["QB", "RB", "WR", "FLEX"]
        players = {"qb": {"position": "QB"}, "rb": {"position": "RB"}, "wr": {"position": "WR"}, "wr2": {"position": "WR"}}
        match = dict(roster_id=1, starters=["qb", "rb", "wr", "0"], points=23,
                     players=["qb", "rb", "wr", "wr2"],
                     players_points={"qb": 10, "rb": 5, "wr": 8, "wr2": 12})
        got = PF.one_gap(slots, match, players)
        self.assertAlmostEqual(got["opt"], 35)
        self.assertAlmostEqual(got["gap"], 12)

    def _six_team_bracket(self, recorded=False):
        raw = [
            {"m": 1, "r": 1, "t1": 10, "t2": 9, "w": 9 if recorded else None, "l": 10 if recorded else None},
            {"m": 2, "r": 1, "t1": 11, "t2": 6, "w": 11 if recorded else None, "l": 6 if recorded else None},
            {"m": 3, "r": 2, "t1": 2, "t2": 9 if recorded else None, "t2_from": {"w": 1}},
            {"m": 4, "r": 2, "t1": 4, "t2": 11 if recorded else None, "t2_from": {"w": 2}},
            {"p": 5, "m": 5, "r": 2, "t1": 10 if recorded else None, "t2": 6 if recorded else None,
             "t1_from": {"l": 1}, "t2_from": {"l": 2}},
            {"p": 1, "m": 6, "r": 3, "t1_from": {"w": 3}, "t2_from": {"w": 4}},
            {"p": 3, "m": 7, "r": 3, "t1_from": {"l": 3}, "t2_from": {"l": 4}},
        ]
        return raw

    def test_round_two_pairings_come_from_final_scores_when_sleeper_winners_are_missing(self):
        raw = self._six_team_bracket(recorded=False)
        matchups = {15: [
            dict(roster_id=10, points=95.88), dict(roster_id=9, points=117.94),
            dict(roster_id=11, points=102.58), dict(roster_id=6, points=100.40),
        ]}
        decided = PF.decided_winners(raw, matchups, 15, lambda week: week == 15)
        self.assertEqual(decided[1], 9)
        self.assertEqual(decided[2], 11)
        raw_by_m = {g["m"]: g for g in raw}
        self.assertEqual(PF.known_sides(raw_by_m[3], decided, raw_by_m), (2, 9))
        self.assertEqual(PF.known_sides(raw_by_m[4], decided, raw_by_m), (4, 11))
        self.assertEqual(PF.known_sides(raw_by_m[5], decided, raw_by_m), (10, 6))

    def test_sleeper_recorded_winner_beats_the_scoreboard(self):
        raw = self._six_team_bracket(recorded=False)
        raw[0]["w"] = 10
        matchups = {15: [
            dict(roster_id=10, points=95.88), dict(roster_id=9, points=117.94),
            dict(roster_id=11, points=102.58), dict(roster_id=6, points=100.40),
        ]}
        decided = PF.decided_winners(raw, matchups, 15, lambda week: True)
        self.assertEqual(decided[1], 10)
        raw_by_m = {g["m"]: g for g in raw}
        self.assertEqual(PF.known_sides(raw_by_m[3], decided, raw_by_m), (2, 10))
        self.assertEqual(PF.known_sides(raw_by_m[5], decided, raw_by_m), (9, 6))

    def test_unfinished_week_does_not_advance_the_bracket_from_partial_scores(self):
        raw = self._six_team_bracket(recorded=False)
        matchups = {15: [
            dict(roster_id=10, points=40.0), dict(roster_id=9, points=12.0),
            dict(roster_id=11, points=8.0), dict(roster_id=6, points=3.0),
        ]}
        decided = PF.decided_winners(raw, matchups, 15, lambda week: False)
        self.assertEqual(decided, {})
        raw_by_m = {g["m"]: g for g in raw}
        self.assertIsNone(PF.known_sides(raw_by_m[3], decided, raw_by_m))
        self.assertIsNone(PF.known_sides(raw_by_m[5], decided, raw_by_m))

    def test_preview_fills_round_two_and_does_not_call_week_16_under_way_before_kickoff(self):
        raw = self._six_team_bracket(recorded=False)
        teams = [
            dict(rid=2, name="CeeDees Seattle Backs"),
            dict(rid=4, name="Hoosier Daddy"),
            dict(rid=6, name="Cooked"),
            dict(rid=9, name="Chuba Wubba Hubba"),
            dict(rid=10, name="Super Omarion Bros"),
            dict(rid=11, name="THE Independent Variable"),
        ]
        matchups = {
            15: [
                dict(roster_id=10, points=95.88, starters=[], players_points={}),
                dict(roster_id=9, points=117.94, starters=[], players_points={}),
                dict(roster_id=11, points=102.58, starters=[], players_points={}),
                dict(roster_id=6, points=100.40, starters=[], players_points={}),
            ],
            16: [
                dict(roster_id=2, points=0.0, starters=[], players_points={}),
                dict(roster_id=9, points=0.0, starters=[], players_points={}),
                dict(roster_id=4, points=0.0, starters=[], players_points={}),
                dict(roster_id=11, points=0.0, starters=[], players_points={}),
                dict(roster_id=10, points=0.0, starters=[], players_points={}),
                dict(roster_id=6, points=0.0, starters=[], players_points={}),
            ],
        }

        def fake_get(url):
            if url.endswith("/winners_bracket"):
                return raw
            if "/matchups/" in url:
                return matchups[int(url.rsplit("/", 1)[-1])]
            raise AssertionError(url)

        orig_get, orig_final, orig_started, orig_proj = (
            PF.S.get_json, PF.S.week_final, PF.S.week_started, PF.S.sleeper_projections)
        PF.S.get_json = fake_get
        PF.S.week_final = lambda season, week: int(week) == 15
        PF.S.week_started = lambda season, week: int(week) == 15
        PF.S.sleeper_projections = lambda season, week, kind: []
        try:
            preview = PF.build_preview(
                dict(id="L", key="best"),
                dict(season="2026", settings={"playoff_week_start": 15}, scoring_settings={}),
                teams, dict(week=16, season="2026", players={}),
                [], [], None, None)
        finally:
            PF.S.get_json, PF.S.week_final, PF.S.week_started, PF.S.sleeper_projections = (
                orig_get, orig_final, orig_started, orig_proj)
        names = [(g["round"], g["a"]["name"], g["b"]["name"]) for g in preview["games"]]
        self.assertEqual(preview["unset"], [])
        self.assertFalse(preview["live"])
        self.assertEqual(preview["note"], "Playoff round 2, Week 16.")
        self.assertNotIn("under way", preview["note"])
        self.assertEqual(names, [
            ("Round 2", "CeeDees Seattle Backs", "Chuba Wubba Hubba"),
            ("Round 2", "Hoosier Daddy", "THE Independent Variable"),
            ("5th place", "Super Omarion Bros", "Cooked"),
        ])
        self.assertTrue(all(not g["live"] for g in preview["games"]))

    def test_bench_blunders_do_not_mark_finished_week_15_live_before_week_16_starts(self):
        raw = self._six_team_bracket(recorded=False)
        teams = [
            dict(rid=6, uid="u6", name="Cooked"),
            dict(rid=9, uid="u9", name="Chuba Wubba Hubba"),
            dict(rid=10, uid="u10", name="Super Omarion Bros"),
            dict(rid=11, uid="u11", name="THE Independent Variable"),
        ]
        league = dict(
            league_id="L", season="2026",
            settings={"playoff_week_start": 15},
            roster_positions=["QB", "WR", "BN"],
        )
        def match(rid, pts, starter, bench=None, bench_pts=0):
            players = [starter] + ([bench] if bench else [])
            points = {starter: pts}
            if bench:
                points[bench] = bench_pts
            return dict(roster_id=rid, matchup_id=rid, points=pts, starters=[starter, "0"],
                        players=players, players_points=points)
        payloads = {
            "/winners_bracket": raw,
            "/rosters": [dict(roster_id=t["rid"], owner_id=t["uid"]) for t in teams],
            "/users": [dict(user_id=t["uid"], display_name=t["name"], metadata={"team_name": t["name"]}) for t in teams],
            "/matchups/15": [
                match(10, 95.88, "qb10"), match(9, 117.94, "qb9"),
                match(11, 102.58, "qb11"), match(6, 80.00, "qb6", "wr6", 30.0),
            ],
            "/matchups/16": [],
            "/matchups/17": [],
        }

        def fake_get(url):
            for suffix, value in payloads.items():
                if url.endswith(suffix):
                    return value
            raise AssertionError(url)

        orig_get, orig_final, orig_started = PF.S.get_json, PF.S.week_final, PF.S.week_started
        PF.S.get_json = fake_get
        PF.S.week_final = lambda season, week: int(week) == 15
        PF.S.week_started = lambda season, week: int(week) == 15
        try:
            got = PF.build_blunders(
                league, teams, dict(week=16, season="2026", players={
                    "qb10": {"position": "QB"}, "qb9": {"position": "QB"},
                    "qb11": {"position": "QB"}, "qb6": {"position": "QB"},
                    "wr6": {"position": "WR"},
                }),
                [], {t["uid"]: t for t in teams})
        finally:
            PF.S.get_json, PF.S.week_final, PF.S.week_started = orig_get, orig_final, orig_started
        self.assertTrue(got["current"])
        self.assertTrue(all(r["week"] == 15 and not r["live"] for r in got["current"]))
        self.assertNotIn("still in progress", got["note_current"])
        self.assertNotIn("Week 16", got["note_current"])
        self.assertTrue(any(r.get("flipped") for r in got["past"]))


class Pages(unittest.TestCase):
    def test_new_sections_are_on_every_league_and_power_luck_do_not_name_kyle(self):
        pages = {"index.html": ["best", "zbt", "oops", "spacex"], "best-league.html": ["best"],
                 "zbt.html": ["zbt"], "oopsilons.html": ["oops"], "spacex-ff.html": ["spacex"]}
        for fn, keys in pages.items():
            text = (ROOT / fn).read_text()
            for k in keys:
                self.assertIn('id="%s-t-trade"' % k, text)
                self.assertIn('id="%s-t-faab"' % k, text)
                self.assertLess(text.find('id="%s-data-notes"' % k), text.find('id="%s-t-trade"' % k))
        for fn in ("power.js", "podcast.js", "playoffs.js"):
            src = (ROOT / fn).read_text()
            self.assertNotIn("kfelder", src)
            self.assertNotIn("(you)", src)
        for fn, keys in pages.items():
            text = (ROOT / fn).read_text()
            self.assertIn('src="playoffs.js"', text)
            for k in keys:
                self.assertIn("%s-playoff-data.js" % k, text)
        self.assertNotIn("odds", (ROOT / "report-core.js").read_text())

    def test_view_script(self):
        import subprocess
        r = subprocess.run(["node", str(ROOT / "tools" / "test_views.js")], cwd=str(ROOT), capture_output=True, text=True)
        if r.returncode != 0:
            self.fail(r.stdout + "\n" + r.stderr)


if __name__ == "__main__":
    unittest.main()
