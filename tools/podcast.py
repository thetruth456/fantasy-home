"""One-off generator for the "Podcast" luck report (static snapshot), one file per league (tools/leagues.py).

Run for every league by the daily update (.github/workflows/update.yml) and, on demand, by .github/workflows/rankings.yml.
Writes <key>-podcast-data.js (window.PODCAST[key]), e.g. best-podcast-data.js.
Usage: python tools/podcast.py [--league best|zbt|oops|spacex|all] [last_week]
       (default league best; default week: Sleeper's last fully scored week, plus any
        later week whose games or starters are already done — /state/nfl is not consulted)
"""
import json, os, sys, math, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sources as S
import leagues as LG

LEAGUE = LG.BY_KEY["best"]["id"]
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def out_path(key, kind):
    return os.path.join(os.environ.get("FH_OUT_DIR") or ROOT, "%s-%s-data.js" % (key, kind))
CACHE = os.environ.get("FH_CACHE_DIR") or os.path.join(ROOT, ".cache")
DECAY = 0.97          # pick value = 100 * DECAY ** (pick - 1)
CLOSE = 10.0          # a "close" game is decided by fewer than this many points
# Misses known not to be injuries, from Sleeper tags seen in an earlier players dump (the dump only keeps the current tag).
KNOWN_NOT_INJURY = {"13288": "Coach's Decision (Sleeper tag on Oct 28)"}  # Nicholas Singleton
NOT_INJURY = {"Coach's Decision", "Suspension", "Personal", "Not Injury Related"}

RULED_OUT = {"Out", "IR", "PUP"}   # Sleeper tags that count as a miss for a game not played yet (Questionable/Doubtful do not)

# Long-term absences, from news reports (checked Oct 31, 2026; re-checked Nov 2 for every player rostered in the four leagues, again after Monday night: no new timelines). back = first date he is expected to be able to play:
#   "season" = every remaining game; {"week": n} = first week he can play. A reported range of N weeks uses the
#   midpoint, counted in weeks after the week he got hurt (so he misses Weeks inj+1 .. inj+N, minus byes).
# Every row needs a source; no reported timeline -> no row (Sleeper's tag covers this week only).
LONG_TERM = {
    "9226": dict(back="season", injury="Torn ACL (Week 3, Sep 27)", timeline="Out for the 2026 season", basis="Season-ending",
                 sources=["https://www.nfl.com/news/dolphins-rb-devon-achane-miss-2026-season-acl-tear",
                          "https://www.cbssports.com/nfl/news/devon-achane-knee-injury-dolphins-chiefs-2026/"]),
    "5927": dict(back="season", injury="Torn patellar tendon (Oct 19), surgery Oct 30", timeline="Out for the 2026 season", basis="Season-ending",
                 sources=["https://www.nfl.com/news/commanders-wr-terry-mclaurin-out-rest-of-season-torn-patellar-tendon",
                          "https://www.commanders.com/news/commanders-terry-mclaurin-injured-reserve-jer-zhan-newton"]),
    "10222": dict(back="season", injury="Neck surgery (IR Sep 30)", timeline="Out for the 2026 season", basis="Season-ending",
                  sources=["https://www.nfl.com/news/packers-wr-jayden-reed-to-undergo-neck-surgery-miss-rest-of-2026-season"]),
    "12508": dict(back="season", injury="Knee surgery: meniscus, MCL/PCL (Sep 25)", timeline="4–6 months; out for the rest of the regular season", basis="Season-ending",
                  sources=["https://www.giants.com/news/jaxson-dart-to-miss-rest-of-regular-season-jameis-winston-to-start-quarterback-injury-john-harbaugh",
                           "https://giantswire.usatoday.com/story/sports/nfl/giants/2026/10/01/timeline-giants-jaxson-dart-return-revealed-surgery-went-well/92030077007/"]),
    "6904": dict(back="season", injury="Blood clots in leg and lungs (IR Oct 17)", timeline="Likely out for the rest of 2026", basis="Season-ending",
                 sources=["https://www.nfl.com/news/eagles-qb-jalen-hurts-out-2026-season-blood-clots",
                          "https://www.philadelphiaeagles.com/news/eagles-place-jalen-hurts-on-injured-reserve-sign-rb-jaydon-blue-to-the-active-roster-2026-nfl-week-6-panthers"]),
    "8205": dict(back={"week": 16}, injury="Back surgery (IR)", timeline="Lions hope for a late-December return", basis="Late December: back Week 16 (Dec 28)",
                 sources=["https://sports.yahoo.com/articles/isiah-pacheco-injury-dan-campbell-172500189.html",
                          "https://www.cbssports.com/fantasy/football/news/lions-isiah-pacheco-still-targeting-december-return/"]),
    "2133": dict(back={"week": 15}, injury="Ruptured hamstring (Week 6, Oct 18), surgery Oct 28", timeline="6–10 weeks (McVay hopes for the short end)",
                 basis="Midpoint 8 weeks after Week 6: misses Weeks 7–14",
                 sources=["https://www.cbssports.com/fantasy/football/news/rams-davante-adams-undergoes-hamstring-surgery/",
                          "https://www.nbcsports.com/fantasy/football/player-news/2026-10-28/mcvay-optimistic-on-adams-hammy-return-post-op"]),
    "13417": dict(back={"week": 13}, injury="Ankle (Week 1), surgery Sep 16", timeline="About 10 weeks; team says on track for December", basis="Latest report: first December game, Week 13",
                  sources=["https://www.espn.co.uk/nfl/story/_/id/49960208/49ers-dezhaun-stribling-surgery-miss-10-weeks",
                           "https://www.cbssports.com/fantasy/football/news/49ers-dezhaun-stribling-remains-on-track-for-december-return/"]),
    "11655": dict(back={"week": 13}, injury="Hamstring strain (Week 7), IR", timeline="IR; earliest return Week 13, not season-ending", basis="Earliest return",
                  sources=["https://www.espn.com/nfl/story/_/id/50300226/giants-place-rb-tyrone-tracy-ir-hamstring-injury",
                           "https://www.giants.com/news/tyrone-tracy-jr-injured-reserve-gregory-desrosiers-dean-lowry-practice-squad-roster-moves-bye-week-joe-schoen"]),
    "8121": dict(back={"week": 12}, injury="Shoulder (IR Oct 19)", timeline="IR; earliest return Week 12 (after Week 11 bye), timeline uncertain", basis="Earliest return",
                 sources=["https://apnews.com/article/romeo-doubs-patriots-injured-reserve-41773cdcbdf5fdd693667b3c8c5ac7ce",
                          "https://www.fantasypros.com/nfl/news/614938/romeo-doubs-shoulder-facing-uncertain-timetable-to-retun.php"]),
    "12533": dict(back={"week": 11}, injury="Groin (Week 5), IR Oct 19", timeline="IR; estimated return around Nov 23", basis="Nov 23 is his Week 11 game",
                  sources=["https://www.espn.com/nfl/story/_/id/50221053",
                           "https://www.nbcsports.com/fantasy/football/player-news/2026-10-19/commanders-place-croskey-merritt-groin-on-ir"]),
    "11583": dict(back={"week": 10}, injury="Core muscle (Week 2), surgery Sep 23", timeline="6–8 weeks", basis="Midpoint 7 weeks after Week 2: misses Weeks 3–9",
                  sources=["https://www.nfl.com/news/panthers-rb-jonathon-brooks-surgery-out-six-weeks",
                           "https://www.cbssports.com/fantasy/football/news/panthers-jonathon-brooks-spotted-jogging-thursday/"]),
    "11618": dict(back={"week": 11}, injury="Knee PCL sprain (Week 3, Sep 27), IR", timeline="6–8 weeks; no return date set as of Oct 29", basis="Midpoint 7 weeks after Week 3: misses Weeks 4–10",
                  sources=["https://www.reuters.com/sports/reports-bucs-wr-jalen-mcmillan-knee-out-6-8-weeks--flm-2026-09-29/",
                           "https://www.joebucsfan.com/2026/10/update-on-jalen-mcmillan/"]),
    "9225": dict(back={"week": 11}, injury="Core muscle (Week 4, Oct 4), surgery", timeline="About six weeks or less", basis="6 weeks after Week 4: misses Weeks 5–10",
                 sources=["https://www.cbssports.com/fantasy/football/news/eagles-tank-bigsby-placed-on-ir/",
                          "https://www.philadelphiaeagles.com/news/eagles-place-rb-tank-bigsby-on-injured-reserve-release-lb-anfernee-orji-from-the-practice-squad"]),
    "6819": dict(back={"week": 10}, injury="Plantar fasciitis (short-term IR Oct 10)", timeline="Earliest return Week 10; surgery not ruled out", basis="Earliest return",
                 sources=["https://www.espn.com/nfl/story/_/id/50149634/steelers-placing-wr-pittman-injured-reserve",
                          "https://www.nbcsports.com/nfl/profootballtalk/rumor-mill/news/steelers-wr-michael-pittman-headed-to-ir"]),
    "12489": dict(back={"week": 13}, injury="Knee (practice, Week 8), short-term IR Oct 31", timeline="IR; eligible to return Week 13", basis="Earliest return",
                  sources=["https://www.denverbroncos.com/news/broncos-promote-s-taylor-rapp-to-active-roster-place-rb-rj-harvey-on-injured-reserve",
                           "https://www.nbcsports.com/nfl/profootballtalk/rumor-mill/news/broncos-will-put-running-back-r-j-harvey-on-injured-reserve-after-injury-in-practice"]),
    "8142": dict(back={"week": 10}, injury="Re-aggravated heel (IR)", timeline="Still rehabbing; coach said he would \u201cmost likely not\u201d open his practice window in Week 8; no return date",
                 basis="Not practicing yet: earliest realistic return Week 10",
                 sources=["https://coltswire.usatoday.com/story/sports/nfl/colts/2026/10/26/alec-pierce-injury-news-steichen-provides-week-8-update/92453176007/",
                          "https://www.nbcsports.com/nfl/profootballtalk/rumor-mill/news/alec-pierce-not-ready-to-return-to-practice-this-week"]),
    "7543": dict(back={"week": 9}, injury="Hamstring (IR Oct 1)", timeline="IR; earliest return Week 9 (Week 8 bye), no firmer date", basis="Earliest return",
                 sources=["https://apnews.com/article/saints-travis-etienne-injured-reserve-a19d20e13c1714fdfdeff81e1cb4dd5f",
                          "https://www.profootballnetwork.com/travis-etienne-jr-injury-update-week-7-2026-saints-steelers-paris/"]),
    "13281": dict(back={"week": 9}, injury="Hamstring (IR)", timeline="No return date; earliest Week 9 (Week 8 bye)", basis="Earliest return",
                  sources=["https://www.usatoday.com/story/sports/nfl/saints/2026/10/25/jordyn-tyson-injury-update-return-saints/92354996007/"]),
    "4881": dict(back={"week": 14}, injury="Right thumb (Week 8, Nov 1), surgery; IR", timeline="At least 4 games; earliest return Week 14 (Week 13 bye); could be season-ending",
                 basis="Earliest return",
                 sources=["https://www.usatoday.com/story/sports/nfl/ravens/2026/11/02/lamar-jackson-injury-update-thumb-return-timeline/92555873007/",
                          "https://www.nfl.com/news/ravens-qb-lamar-jackson-suffers-right-thumb-injury-bills"]),
    "12536": dict(back="season", injury="Turf toe (Week 7, Oct 25), IR Oct 28, surgery", timeline="Expected to miss the rest of the season", basis="Season-ending",
                  sources=["https://www.houstonchronicle.com/sports/texans/article/jaylin-noel-turf-toe-22499362.php",
                           "https://www.cbssports.com/fantasy/football/news/texans-jaylin-noel-needs-season-ending-surgery-on-toe/"]),
    "4454": dict(back="season", injury="Fractured tibia (Week 8, Nov 1)", timeline="About three months; out for the season", basis="Season-ending",
                 sources=["https://www.nbcsports.com/nfl/profootballtalk/rumor-mill/news/report-kendrick-bourne-has-a-fractured-tibia-will-miss-the-rest-of-the-season",
                          "https://www.cbssports.com/fantasy/football/news/cardinals-kendrick-bourne-out-for-season/"]),
}
# Frozen copy of the injury list as checked on Oct 31 (used for leagues in leagues.FROZEN, i.e. Best League: its live
# numbers were made with this list).
LONG_TERM_OCT31 = {
    "9226": dict(back="season", injury="Torn ACL (Week 3, Sep 27)", timeline="Out for the 2026 season", basis="Season-ending",
                 sources=["https://www.nfl.com/news/dolphins-rb-devon-achane-miss-2026-season-acl-tear",
                          "https://www.cbssports.com/nfl/news/devon-achane-knee-injury-dolphins-chiefs-2026/"]),
    "5927": dict(back="season", injury="Torn patellar tendon (Oct 19), surgery Oct 30", timeline="Out for the 2026 season", basis="Season-ending",
                 sources=["https://www.nfl.com/news/commanders-wr-terry-mclaurin-out-rest-of-season-torn-patellar-tendon",
                          "https://www.commanders.com/news/commanders-terry-mclaurin-injured-reserve-jer-zhan-newton"]),
    "10222": dict(back="season", injury="Neck surgery (IR Sep 30)", timeline="Out for the 2026 season", basis="Season-ending",
                  sources=["https://www.nfl.com/news/packers-wr-jayden-reed-to-undergo-neck-surgery-miss-rest-of-2026-season"]),
    "12508": dict(back="season", injury="Knee surgery: meniscus, MCL/PCL (Sep 25)", timeline="4–6 months; out for the rest of the regular season", basis="Season-ending",
                  sources=["https://www.giants.com/news/jaxson-dart-to-miss-rest-of-regular-season-jameis-winston-to-start-quarterback-injury-john-harbaugh",
                           "https://giantswire.usatoday.com/story/sports/nfl/giants/2026/10/01/timeline-giants-jaxson-dart-return-revealed-surgery-went-well/92030077007/"]),
    "6904": dict(back="season", injury="Blood clots in leg and lungs (IR Oct 17)", timeline="Likely out for the rest of 2026", basis="Season-ending",
                 sources=["https://www.nfl.com/news/eagles-qb-jalen-hurts-out-2026-season-blood-clots",
                          "https://www.philadelphiaeagles.com/news/eagles-place-jalen-hurts-on-injured-reserve-sign-rb-jaydon-blue-to-the-active-roster-2026-nfl-week-6-panthers"]),
    "8205": dict(back={"week": 16}, injury="Back surgery (IR)", timeline="Lions hope for a late-December return", basis="Late December: back Week 16 (Dec 28)",
                 sources=["https://sports.yahoo.com/articles/isiah-pacheco-injury-dan-campbell-172500189.html",
                          "https://www.cbssports.com/fantasy/football/news/lions-isiah-pacheco-still-targeting-december-return/"]),
    "2133": dict(back={"week": 15}, injury="Ruptured hamstring (Week 6, Oct 18), surgery Oct 28", timeline="6–10 weeks (McVay hopes for the short end)",
                 basis="Midpoint 8 weeks after Week 6: misses Weeks 7–14",
                 sources=["https://www.cbssports.com/fantasy/football/news/rams-davante-adams-undergoes-hamstring-surgery/",
                          "https://www.nbcsports.com/fantasy/football/player-news/2026-10-28/mcvay-optimistic-on-adams-hammy-return-post-op"]),
    "13417": dict(back={"week": 13}, injury="Ankle (Week 1), surgery Sep 16", timeline="About 10 weeks; team says on track for December", basis="Latest report: first December game, Week 13",
                  sources=["https://www.espn.co.uk/nfl/story/_/id/49960208/49ers-dezhaun-stribling-surgery-miss-10-weeks",
                           "https://www.cbssports.com/fantasy/football/news/49ers-dezhaun-stribling-remains-on-track-for-december-return/"]),
    "11655": dict(back={"week": 13}, injury="Hamstring strain (Week 7), IR", timeline="IR; earliest return Week 13, not season-ending", basis="Earliest return",
                  sources=["https://www.espn.com/nfl/story/_/id/50300226/giants-place-rb-tyrone-tracy-ir-hamstring-injury",
                           "https://www.giants.com/news/tyrone-tracy-jr-injured-reserve-gregory-desrosiers-dean-lowry-practice-squad-roster-moves-bye-week-joe-schoen"]),
    "8121": dict(back={"week": 12}, injury="Shoulder (IR Oct 19)", timeline="IR; earliest return Week 12 (after Week 11 bye), timeline uncertain", basis="Earliest return",
                 sources=["https://apnews.com/article/romeo-doubs-patriots-injured-reserve-41773cdcbdf5fdd693667b3c8c5ac7ce",
                          "https://www.fantasypros.com/nfl/news/614938/romeo-doubs-shoulder-facing-uncertain-timetable-to-retun.php"]),
    "12533": dict(back={"week": 11}, injury="Groin (Week 5), IR Oct 19", timeline="IR; estimated return around Nov 23", basis="Nov 23 is his Week 11 game",
                  sources=["https://www.espn.com/nfl/story/_/id/50221053",
                           "https://www.nbcsports.com/fantasy/football/player-news/2026-10-19/commanders-place-croskey-merritt-groin-on-ir"]),
    "11583": dict(back={"week": 10}, injury="Core muscle (Week 2), surgery Sep 23", timeline="6–8 weeks", basis="Midpoint 7 weeks after Week 2: misses Weeks 3–9",
                  sources=["https://www.nfl.com/news/panthers-rb-jonathon-brooks-surgery-out-six-weeks",
                           "https://www.cbssports.com/fantasy/football/news/panthers-jonathon-brooks-spotted-jogging-thursday/"]),
    "11618": dict(back={"week": 11}, injury="Knee PCL sprain (Week 3, Sep 27), IR", timeline="6–8 weeks; no return date set as of Oct 29", basis="Midpoint 7 weeks after Week 3: misses Weeks 4–10",
                  sources=["https://www.reuters.com/sports/reports-bucs-wr-jalen-mcmillan-knee-out-6-8-weeks--flm-2026-09-29/",
                           "https://www.joebucsfan.com/2026/10/update-on-jalen-mcmillan/"]),
    "9225": dict(back={"week": 11}, injury="Core muscle (Week 4, Oct 4), surgery", timeline="About six weeks or less", basis="6 weeks after Week 4: misses Weeks 5–10",
                 sources=["https://www.cbssports.com/fantasy/football/news/eagles-tank-bigsby-placed-on-ir/",
                          "https://www.philadelphiaeagles.com/news/eagles-place-rb-tank-bigsby-on-injured-reserve-release-lb-anfernee-orji-from-the-practice-squad"]),
    "6819": dict(back={"week": 10}, injury="Plantar fasciitis (short-term IR Oct 10)", timeline="Earliest return Week 10; surgery not ruled out", basis="Earliest return",
                 sources=["https://www.espn.com/nfl/story/_/id/50149634/steelers-placing-wr-pittman-injured-reserve",
                          "https://www.nbcsports.com/nfl/profootballtalk/rumor-mill/news/steelers-wr-michael-pittman-headed-to-ir"]),
    "12489": dict(back={"week": 13}, injury="Knee (practice, Week 8), short-term IR Oct 31", timeline="IR; eligible to return Week 13", basis="Earliest return",
                  sources=["https://www.denverbroncos.com/news/broncos-promote-s-taylor-rapp-to-active-roster-place-rb-rj-harvey-on-injured-reserve",
                           "https://www.nbcsports.com/nfl/profootballtalk/rumor-mill/news/broncos-will-put-running-back-r-j-harvey-on-injured-reserve-after-injury-in-practice"]),
    "8142": dict(back={"week": 9}, injury="Heel (IR)", timeline="Expected back Week 9", basis="Reported target",
                 sources=["https://www.rotoballer.com/when-is-alec-pierce-coming-back-week-7-fantasy-football-injury-return-update-2026-2/1970464",
                          "https://www.nbcsports.com/nfl/profootballtalk/rumor-mill/news/alec-pierce-not-ready-to-return-to-practice-this-week"]),
    "7543": dict(back={"week": 9}, injury="Hamstring (IR Oct 1)", timeline="IR; earliest return Week 9 (Week 8 bye), no firmer date", basis="Earliest return",
                 sources=["https://apnews.com/article/saints-travis-etienne-injured-reserve-a19d20e13c1714fdfdeff81e1cb4dd5f",
                          "https://www.profootballnetwork.com/travis-etienne-jr-injury-update-week-7-2026-saints-steelers-paris/"]),
    "13281": dict(back={"week": 9}, injury="Hamstring (IR)", timeline="No return date; earliest Week 9 (Week 8 bye)", basis="Earliest return",
                  sources=["https://www.usatoday.com/story/sports/nfl/saints/2026/10/25/jordyn-tyson-injury-update-return-saints/92354996007/"]),
}

# Players back from IR whose Sleeper tag has not caught up yet (their tag is ignored).
ACTIVATED = {"13286": "Activated from IR Nov 2, plays Week 8 (https://www.seahawks.com/news/seahawks-activate-rb-jadarian-price-from-injured-reserve)"}


def frozen(key):
    return (LG.FROZEN.get(key) or {}).get("injuries") == "oct31"


def long_term(key):
    """The injury list a league uses (frozen leagues keep the Oct 31 list)."""
    return LONG_TERM_OCT31 if frozen(key) else LONG_TERM


def ruled_out(pid, tag, key=None):
    return tag in RULED_OUT and (frozen(key) or pid not in ACTIVATED)


def get(path):
    return S.get_json(S.SLEEPER + path)


def final_weeks(sched, weeks):
    """Weeks in `weeks` whose NFL games are all final on the Sleeper schedule. A week with no games is not final."""
    by = {}
    for g in sched or []:
        by.setdefault(g.get("week"), []).append(g)
    out = []
    for w in weeks:
        gs = by.get(w) or []
        if gs and all(g.get("status") == "complete" for g in gs):
            out.append(w)
    return out


def schedule_swap(scores, pairs):
    """Each team's record on each team's schedule.

    scores: {week: {roster: points}}. pairs: {week: [(a, b), ...]}.
    The row team keeps its own score. The column is whose schedule. A week the
    column team played the row team is skipped, because a team cannot play itself.
    The diagonal is the team's own schedule, which is its real record.
    Returns {row: {column: [wins, losses, ties]}}.
    """
    rids = sorted({r for sc in scores.values() for r in sc})
    opp = {}
    for w, ps in pairs.items():
        for a, b in ps:
            opp[(w, a)] = b
            opp[(w, b)] = a
    out = {r: {} for r in rids}
    for row in rids:
        for col in rids:
            wns = ls = ts = 0
            for week, sc in scores.items():
                other = opp.get((week, col))
                if other is None or other == row or row not in sc or other not in sc:
                    continue
                if sc[row] > sc[other]:
                    wns += 1
                elif sc[row] < sc[other]:
                    ls += 1
                else:
                    ts += 1
            out[row][col] = [wns, ls, ts]
    return out


def allplay(scores):
    """Record if each team played every other team in every week of `scores`.

    Returns {roster: [wins, losses, ties]}. A team missing from a week does not
    play that week. Pass only weeks whose games are all final.
    """
    rids = sorted({r for sc in scores.values() for r in sc})
    out = {r: [0, 0, 0] for r in rids}
    for sc in scores.values():
        present = [r for r in rids if r in sc]
        for r in present:
            for o in present:
                if o == r:
                    continue
                if sc[r] > sc[o]:
                    out[r][0] += 1
                elif sc[r] < sc[o]:
                    out[r][1] += 1
                else:
                    out[r][2] += 1
    return out


_FLEX_SLOTS = {"FLEX", "SUPER_FLEX", "REC_FLEX", "WRRB_FLEX", "IDP_FLEX"}


def bench_gap(slots, lineup_fn, matchups, pos_of):
    """Season sums of bench points and the optimal-lineup gap.

    Left on the bench = points scored by rostered players who did not start.
    Optimal = the best legal lineup from that week's roster points (`lineup_fn`
    is power.lineup: fixed slots, then flex). Actual = the matchup's points.
    Gap = optimal minus actual. A starter whose position is missing keeps the
    slot's position when that slot is not a flex, so the actual lineup can be
    rebuilt. A player with no position still cannot fill a slot.
    Returns {roster: {left, opt, actual, gap}} as floats.
    """
    acc = {}
    for m in matchups:
        rid = m.get("roster_id")
        if rid is None:
            continue
        started, slot_pos = [], {}
        for i, pid in enumerate(m.get("starters") or []):
            if not pid or pid == "0":
                continue
            pid = str(pid)
            started.append(pid)
            slot = slots[i] if i < len(slots) else ""
            known = pos_of(pid) or ""
            if not known and slot and slot not in _FLEX_SLOTS:
                known = slot
            slot_pos[pid] = known
        started_set = set(started)
        pts = {}
        for pid, v in (m.get("players_points") or {}).items():
            try:
                pts[str(pid)] = float(v or 0)
            except (TypeError, ValueError):
                pts[str(pid)] = 0.0
        roster = [str(pid) for pid in (m.get("players") or []) if pid and pid != "0"]
        seen, ids = set(), []
        for pid in roster + started:
            if pid not in seen:
                seen.add(pid)
                ids.append(pid)
        left = sum(pts.get(pid, 0.0) for pid in roster if pid not in started_set)
        cands = [(pts.get(pid, 0.0), slot_pos.get(pid) or pos_of(pid) or "", pid) for pid in ids]
        opt = float(lineup_fn(slots, cands)[0])
        try:
            actual = float(m.get("points") or 0)
        except (TypeError, ValueError):
            actual = 0.0
        a = acc.setdefault(rid, dict(left=0.0, opt=0.0, actual=0.0))
        a["left"] += left
        a["opt"] += opt
        a["actual"] += actual
    for a in acc.values():
        a["gap"] = a["opt"] - a["actual"]
    return acc


def main(lg, last_arg=None):
    LEAGUE, KEY = lg["id"], lg["key"]
    OUT = out_path(KEY, "podcast")
    LT = long_term(KEY)
    L = get("/v1/league/%s" % LEAGUE)
    season = L["season"]
    last = int(last_arg) if last_arg else int(L["settings"].get("last_scored_leg") or 0)
    reg_end = int(L["settings"].get("playoff_week_start") or 15) - 1
    # An explicit week is left alone. Otherwise last_scored_leg is the default, and a
    # later week counts once it is decided, with no dependence on /state/nfl.
    if not last_arg:
        P = S.sleeper_players(CACHE)
        def matchups_of(w):
            return get("/v1/league/%s/matchups/%s" % (LEAGUE, w))
        last, sched = S.completed_leg(str(season), last, reg_end, matchups_of, P)
    else:
        P, sched = None, None
    if last < 1:
        raise SystemExit("no completed weeks yet")
    weeks = list(range(1, last + 1))
    users = {u["user_id"]: u for u in get("/v1/league/%s/users" % LEAGUE)}
    rosters = get("/v1/league/%s/rosters" % LEAGUE)
    team = {}
    for r in rosters:
        u = users.get(r["owner_id"]) or {}
        team[r["roster_id"]] = dict(rid=r["roster_id"], user=u.get("display_name") or "Team %s" % r["roster_id"],
                                    name=((u.get("metadata") or {}).get("team_name") or u.get("display_name") or "Team %s" % r["roster_id"]).strip())
    drafts = [d for d in get("/v1/league/%s/drafts" % LEAGUE) if d.get("status") == "complete"]
    picks = get("/v1/draft/%s/picks" % drafts[0]["draft_id"])
    if sched is None:
        sched = S.sleeper_schedule(season)
    played = {w: set() for w in weeks}
    for g in sched:
        if g["week"] in played and g.get("status") == "complete":
            played[g["week"]].update([g["home"], g["away"]])
    if P is None:
        P = S.sleeper_players(CACHE)
    stats = {w: {e["player_id"]: e for e in S.sleeper_stats(season, w, "regular") if e.get("player_id")} for w in weeks}
    Sc = L["scoring_settings"]

    def fpts(st):
        return sum(Sc[k] * v for k, v in st.items() if k in Sc and Sc[k] and isinstance(v, (int, float)))

    # ---------------- who held each player each week (trades and waivers move the charge)
    cur = last + 1                                    # the week in progress (not fully scored yet)
    st_ = L["settings"]
    rounds = math.ceil(math.log2(max(2, int(st_.get("playoff_teams") or 6))))
    per = 2 if st_.get("playoff_round_type") == 2 else 1          # 2 = two weeks per round
    end = int(st_.get("playoff_week_start") or 15) + rounds * per - 1 + (1 if st_.get("playoff_round_type") == 1 else 0)  # final fantasy week
    M = {w: get("/v1/league/%s/matchups/%s" % (LEAGUE, w)) for w in range(1, cur + 1)}
    hold = {w: {pid: m["roster_id"] for m in M[w] for pid in (m.get("players") or [])} for w in M}
    now_hold = {pid: r["roster_id"] for r in rosters for pid in (r.get("players") or [])}
    for w in range(cur + 1, end + 1):
        hold[w] = now_hold

    def holder(pid, w, drafted_by):
        for k in range(w, 0, -1):          # the team holding him that week, else the last team that held him
            if pid in hold.get(k, {}):
                return hold[k][pid]
        return drafted_by
    trades = []
    for w in range(1, cur + 1):
        for x in get("/v1/league/%s/transactions/%s" % (LEAGUE, w)):
            if x.get("type") == "trade" and x.get("status") == "complete":
                for pid, to in (x.get("adds") or {}).items():
                    trades.append(dict(week=w, ts=x.get("status_updated"), pid=pid, to=to, frm=(x.get("drops") or {}).get(pid)))

    # games per NFL team: week -> (date, complete)
    tg = {}
    for g in sched:
        for tm in (g["home"], g["away"]):
            tg.setdefault(tm, {})[g["week"]] = (g.get("date") or "", g.get("status") == "complete")
    if cur not in stats:
        stats[cur] = {e["player_id"]: e for e in S.sleeper_stats(season, cur, "regular") if e.get("player_id")}

    def back_week(lt):
        return 99 if lt["back"] == "season" else lt["back"]["week"]

    # ---------------- injuries (charged to whoever held the player that week)
    players, inj = [], {rid: dict(games=0, bill=0.0, games_so=0, bill_so=0.0, games_co=0, bill_co=0.0, early=0, worst=None) for rid in team}
    for p in picks:
        pid, md = p["player_id"], p.get("metadata") or {}
        q = P.get(pid) or {}
        name = q.get("full_name") or ("%s %s" % (md.get("first_name", ""), md.get("last_name", ""))).strip()
        pos = q.get("position") or md.get("position")
        tag = q.get("injury_status")
        part = q.get("injury_body_part")
        lt = LT.get(pid)
        missed, coming, gp, pts = [], [], 0, 0.0
        # NFL team by week; a week with no stats row uses the nearest week that has one (players traded between NFL teams)
        seen = {w: stats[w][pid]["team"] for w in weeks + [cur] if (stats[w].get(pid) or {}).get("team")}
        for w in weeks + [cur]:
            e = stats[w].get(pid) or {}
            st = e.get("stats") or {}
            near = sorted(seen, key=lambda k: (abs(k - w), -k))
            nfl = e.get("team") or ((seen[near[0]] if near else q["team"]) if q.get("team") else None)  # released players: skip
            if not nfl or w not in tg.get(nfl, {}):
                continue  # bye week, or no NFL team
            date, done = tg[nfl][w]
            if done:
                if st.get("gp"):
                    if w <= last:
                        gp += 1
                        pts += fpts(st)
                else:
                    missed.append(w)
            elif w == cur and (ruled_out(pid, tag, KEY) or (lt and w < back_week(lt))):
                coming.append(w)   # this week's game not played yet and he is already ruled out
        nfl = q.get("team")
        if lt and nfl:
            for w in range(cur + 1, min(end, back_week(lt) - 1) + 1):
                if w in tg.get(nfl, {}) and not tg[nfl][w][1]:
                    coming.append(w)
        if pid in KNOWN_NOT_INJURY:
            kind, tag, part = "not injury", KNOWN_NOT_INJURY[pid], None
        elif part in NOT_INJURY or tag in ("Sus", "NA"):
            kind = "not injury"
        elif tag or part:
            kind = "injured"
        else:
            kind = "no tag now"
        if kind == "not injury":
            coming = []
        val = 100 * DECAY ** (p["pick_no"] - 1)
        charged = {}
        for w in missed:
            charged.setdefault(holder(pid, w, p["roster_id"]), [0, 0])[0] += 1
        for w in coming:
            charged.setdefault(holder(pid, w, p["roster_id"]), [0, 0])[1] += 1
        now = now_hold.get(pid)
        rec = dict(pid=pid, pick=p["pick_no"], rnd=p["round"], name=name, pos=pos, rid=p["roster_id"], now=now, missed=missed, coming=coming,
                   val=round(val, 1), bill_so=round(val * len(missed), 1), bill_co=round(val * len(coming), 1),
                   bill=round(val * (len(missed) + len(coming)), 1), charged=[[r, a, b] for r, (a, b) in charged.items()],
                   gp=gp, ppg=round(pts / gp, 1) if gp else None,
                   status=" ".join(x for x in (tag, "(" + part + ")" if part else "") if x), kind=kind)
        if lt:
            rec["lt"] = dict(injury=lt["injury"], timeline=lt["timeline"], basis=lt["basis"], sources=lt["sources"],
                             back=back_week(lt))
        if missed or coming:
            players.append(rec)
        if kind == "not injury":
            continue
        for r, (a, b) in charged.items():
            t = inj[r]
            t["games_so"] += a; t["bill_so"] += val * a
            t["games_co"] += b; t["bill_co"] += val * b
            t["games"] += a + b; t["bill"] += val * (a + b)
            if p["round"] <= 5:
                t["early"] += a + b
            share = val * (a + b)
            if not t["worst"] or share > t["worst"]["bill"]:
                t["worst"] = dict(name=name, pick=p["pick_no"], games=a + b, bill=round(share, 1))
    players.sort(key=lambda r: -r["bill"])
    byp = {r["pid"]: r for r in players if r["kind"] != "not injury"}
    trades = [dict(t, name=byp[t["pid"]]["name"], pick=byp[t["pid"]]["pick"]) for t in trades if t["pid"] in byp]
    trades.sort(key=lambda t: (t["ts"] or 0))

    # ---------------- matchups
    games, scores = [], {w: {} for w in weeks}
    for w in weeks:
        by = {}
        for m in M[w]:
            scores[w][m["roster_id"]] = float(m.get("points") or 0)
            if m.get("matchup_id"):
                by.setdefault(m["matchup_id"], []).append(m)
        for pair in by.values():
            if len(pair) == 2:
                a, b = pair
                games.append(dict(week=w, a=a["roster_id"], b=b["roster_id"], pa=round(float(a["points"]), 2), pb=round(float(b["points"]), 2)))
    n = len(team)
    T = {rid: dict(w=0, l=0, t=0, pf=0.0, pa=0.0, apw=0, apl=0, apt=0, xw=0.0, cw=0, cl=0, dip=0.0, top=0, bottom=0, hiloss=None, lowin=None) for rid in team}
    avg = {rid: sum(scores[w][rid] for w in weeks) / len(weeks) for rid in team}
    for w in weeks:
        sc = scores[w]
        ranked = sorted(sc.values(), reverse=True)
        for rid, s in sc.items():
            above = sum(1 for o, v in sc.items() if o != rid and s > v)
            ties = sum(1 for o, v in sc.items() if o != rid and s == v)
            t = T[rid]
            t["apw"] += above; t["apt"] += ties; t["apl"] += n - 1 - above - ties
            t["xw"] += (above + 0.5 * ties) / (n - 1)
            if s == ranked[0]: t["top"] += 1
            if s == ranked[-1]: t["bottom"] += 1
    for g in games:
        for me, op, ms, os_ in ((g["a"], g["b"], g["pa"], g["pb"]), (g["b"], g["a"], g["pb"], g["pa"])):
            t = T[me]
            t["pf"] += ms; t["pa"] += os_
            # opponent's score vs this team, against that opponent's average in his other weeks
            other = [scores[w][op] for w in weeks if w != g["week"]]
            t["dip"] += (sum(other) / len(other)) - os_ if other else 0
            m = ms - os_
            if m > 0:
                t["w"] += 1
                if m < CLOSE: t["cw"] += 1
                if not t["lowin"] or ms < t["lowin"]["pts"]: t["lowin"] = dict(pts=ms, week=g["week"], opp=op, opp_pts=os_)
            elif m < 0:
                t["l"] += 1
                if -m < CLOSE: t["cl"] += 1
                if not t["hiloss"] or ms > t["hiloss"]["pts"]: t["hiloss"] = dict(pts=ms, week=g["week"], opp=op, opp_pts=os_)
            else:
                t["t"] += 1
    # ---------------- bye week merchant: points each opponent lost to NFL byes in the week they met this team
    from power import lineup
    slots = [x for x in L["roster_positions"] if x not in ("BN", "IR", "TAXI")]
    ppg_ = {}
    for w in weeks:
        for pid, e in stats[w].items():
            st = e.get("stats") or {}
            if st.get("gp"):
                x = ppg_.setdefault(pid, [0, 0.0]); x[0] += 1; x[1] += fpts(st)
    teams_wk = {w: {g["home"] for g in sched if g["week"] == w} | {g["away"] for g in sched if g["week"] == w} for w in weeks}

    def nfl_team(pid, w):
        e = stats[w].get(pid) or {}
        if e.get("team"):
            return e["team"]
        for k in sorted(weeks, key=lambda k: abs(k - w)):
            e = stats[k].get(pid) or {}
            if e.get("team"):
                return e["team"]
        return (P.get(pid) or {}).get("team")
    byeloss = {}
    for w in weeks:
        for m in M[w]:
            cands, live = [], []
            for pid in m.get("players") or []:
                g = ppg_.get(pid)
                v = (g[1] / g[0]) if g else 0.0
                c = (v, (P.get(pid) or {}).get("position") or "", pid)
                cands.append(c)
                if nfl_team(pid, w) in teams_wk[w]:
                    live.append(c)
            byeloss[(w, m["roster_id"])] = lineup(slots, cands)[0] - lineup(slots, live)[0]
    for g in games:
        for me, op, ms, os_ in ((g["a"], g["b"], g["pa"], g["pb"]), (g["b"], g["a"], g["pb"], g["pa"])):
            bl = byeloss.get((g["week"], op), 0.0)
            T[me]["bye_gain"] = T[me].get("bye_gain", 0.0) + bl
            if ms > os_ and ms - os_ < bl:
                T[me]["bye_wins"] = T[me].get("bye_wins", 0) + 1
    rows = []
    for rid, t in T.items():
        x = dict(team[rid])
        x.update(dict(w=t["w"], l=t["l"], t=t["t"], pf=round(t["pf"], 2), pa=round(t["pa"], 2), apw=t["apw"], apl=t["apl"], apt=t["apt"],
                      xw=round(t["xw"], 2), luck=round(t["w"] + 0.5 * t["t"] - t["xw"], 2), cw=t["cw"], cl=t["cl"],
                      dip=round(t["dip"] / len(weeks), 1), top=t["top"], bottom=t["bottom"], hiloss=t["hiloss"], lowin=t["lowin"],
                      inj_games=inj[rid]["games"], inj_bill=round(inj[rid]["bill"], 1), inj_early=inj[rid]["early"], inj_worst=inj[rid]["worst"],
                      inj_games_so=inj[rid]["games_so"], inj_bill_so=round(inj[rid]["bill_so"], 1),
                      inj_games_co=inj[rid]["games_co"], inj_bill_co=round(inj[rid]["bill_co"], 1),
                      bye_gain=round(t.get("bye_gain", 0.0), 1), bye_wins=t.get("bye_wins", 0)))
        rows.append(x)

    def z(vals):
        m = sum(vals) / len(vals)
        sd = math.sqrt(sum((v - m) ** 2 for v in vals) / len(vals)) or 1
        return [(v - m) / sd for v in vals]
    zl, zi = z([r["luck"] for r in rows]), z([r["inj_bill"] for r in rows])
    for r, a, b in zip(rows, zl, zi):
        r["idx"] = round((a - b) / 2, 2)   # positive = lucky
    rows.sort(key=lambda r: -r["idx"])
    for i, r in enumerate(rows):
        r["rank"] = i + 1
    close = sorted(games, key=lambda g: abs(g["pa"] - g["pb"]))[:6]
    fw = final_weeks(sched, weeks)
    scf = {w: scores[w] for w in fw}
    prs = {w: [(g["a"], g["b"]) for g in games if g["week"] == w] for w in fw}
    swapped = schedule_swap(scf, prs)
    played_all = allplay(scf)

    def pos_of(pid):
        return (P.get(str(pid)) or {}).get("position") or ""
    benched = bench_gap(slots, lineup, [m for w in fw for m in M[w]], pos_of)
    now = datetime.datetime.now(datetime.timezone.utc)
    data = dict(key=KEY, title=lg["name"], season=season, weeks=[weeks[0], weeks[-1]], league=L["name"], asof=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                close_margin=CLOSE, decay=DECAY, cur=cur, end=end, teams=rows, players=players, trades=trades, close=close, games=games,
                swap={str(r): {str(c): swapped[r][c] for c in swapped[r]} for r in swapped},
                allplay=dict(weeks=[fw[0], fw[-1]] if fw else None, n=len(fw), rec={str(r): played_all[r] for r in played_all}),
                bench={str(r): {k: round(v, 1) for k, v in benched[r].items()} for r in benched})
    with open(OUT, "w") as f:
        f.write("/* Static snapshot generated by tools/podcast.py. The daily update and the rankings workflow both rewrite it. */\n")
        f.write("window.PODCAST=window.PODCAST||{};\nwindow.PODCAST[%s]=" % json.dumps(KEY) + json.dumps(data, separators=(",", ":"), ensure_ascii=False) + ";\n")
    S.log("wrote %s (weeks %d-%d, %d teams, %d players with misses)" % (OUT, weeks[0], weeks[-1], len(rows), len(players)))


if __name__ == "__main__":
    args = sys.argv[1:]
    for lg in LG.pick(args):
        main(lg, args[0] if args else None)
