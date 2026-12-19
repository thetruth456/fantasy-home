"""One-off generator for the "Podcast: Power Rankings" tab (static snapshot), one file per league (tools/leagues.py).

Run for every league by the daily update (.github/workflows/update.yml) and, on demand, by .github/workflows/rankings.yml.
Writes <key>-power-data.js (window.POWER[key]), e.g. best-power-data.js. Stdlib only.
Usage: python tools/power.py [--league best|zbt|oops|spacex|all] [sims]   (default league best, 10000 sims)
League settings come from Sleeper: scoring, lineup slots, league size, playoff start, and the winners bracket
(seeds, byes and pairings are read from Sleeper's bracket). Calibration: tools/power_cal.json (tools/power_calibrate.py).
Model (also summarized on the page):
  each rostered player's weekly value = his own 2026 points per game (weight gp/(gp+G0)) + his Sleeper projection
  for that week (the rest). Each simulated season adds a persistent team-strength offset (see TAU0 / tau_k). Team weekly mean = best legal lineup from the
  CURRENT roster on those values, scaled so the league average matches real scoring. So production by players who
  are now hurt, traded or dropped no longer counts for anyone. A player counts as zero in a week when he has no
  projection (bye, or Sleeper has him out), when LONG_TERM in tools/podcast.py has him out, or (this week only)
  when Sleeper tags him Out/IR/PUP.
  This week (in progress): starters whose NFL game is final keep their real points; starters in a game under way keep their
  points so far plus the rest of their value scaled by the game time left (Sleeper scores feed); open slots use the best lineup
  from players who have not played yet. Weekly noise = the spread of real scores around each team's average (less the part
  future injuries now explain). Future weeks also draw random injuries per player (tools/injury.py); lineups re-form from the bench.
  Standings: wins (ties = half), then points for. Playoffs: Sleeper's fixed winners bracket (no reseeding).
  Clinch / elimination (separate from the percentages): with at most two regular-season weeks left, every
  win/loss outcome of the remaining matchups is enumerated. A week counts as decided once every NFL game is
  final, or every starter has finished, even if /state/nfl has not moved. A single finished matchup is already
  in the record and is left out of the enumeration. A tie on wins is taken both ways, because points for can
  still change.
  Once the regular season is over (the next week is settings.playoff_week_start, or no regular-season
  slate remains), the snapshot is final instead. Rankings use the completed weeks only. Playoff, bye, and
  1st-place rates are the standings, 100 or 0. Championship odds keep going: remaining winners-bracket
  games are simulated from Sleeper's fixed bracket, a decided playoff game uses the real result, and an
  in-progress playoff week counts finished starters at their real points. Remaining schedule and stake
  stay empty. The in-season model below is unchanged.
  The odds history stores championship odds (`title`) next to playoff (`po`) and bye (`bye`). Each
  regular-season point reruns the same reconstruction as those series, then plays the bracket. After
  the regular season the series continues through the playoff weeks.
"""
import json, os, sys, math, random, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scenarios as SC
import sources as S
import podcast as PC
import draftprior as DP
import injury as INJ
import leagues as LG

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.environ.get("FH_CACHE_DIR") or os.path.join(ROOT, ".cache")
G0 = 7.0                  # player level: weight on his 2026 points per game = gp / (gp + G0), rest = Sleeper projection
                          # (1 game 13%, 4 games 36%, 7 games 50%, 13 games 65%: more projection early, more real points later)
# Bayesian team strength. Constants per league from tools/power_cal.json (tools/power_calibrate.py --write): a league with
# 36+ team-seasons of its own history uses its own fit (Best League 2022-2025, 48), the others the fit pooled over every
# league's history (86 team-seasons). Numbers below are Best League's:
# * Future injuries are simulated (tools/injury.py): every player can miss games at Sleeper-measured per-game rates, for a
#   drawn number of games, and the best lineup re-forms from the rest of the roster (plus a waiver fill-in). A team's
#   expected value = its lineup averaged over those injury paths, so depth counts; each simulated season then follows one path.
# * Prior = the draft. Post-draft value (tools/draftprior.py, injury-averaged) predicts real season PPG with slope BETA0 = 0.51
#   (se 0.25). What it misses has sd 8.0; after removing week-to-week noise (that season's own weekly sd, ~19.9) and the
#   injury paths' own spread (the sim adds those explicitly) that leaves TAU0 = 5.5 pts/wk (trades, waivers, breakouts, busts).
# * Pre-draft = keeper surplus only, times PRE_SLOPE = 0.95 (how post-draft value tracked keeper surplus), plus the spread of
#   how drafts deviate from that (SIG_DRAFT = 4.68 pts/wk) and the injury spread (V_INJ = 5.18, its rosters are unknown) as
#   extra uncertainty.
# * In season, the roster model's edge over average is trusted more each week: beta_t = 1 - (1 - BETA0) * C / (C + t),
#   C = 7.6 fitted to how well the week-t model (injury-averaged) predicted rest-of-season PPG in 2022-2025 (0.51 -> 0.74
#   after week 7).
# * Every simulated season draws one persistent offset per team ~ N(0, tau_t), tau_t = 1/sqrt(1/TAU0^2 + t/sd^2)
#   (normal-normal update with weekly noise sd). Weekly noise is reduced to sqrt(sd^2 - injury week-to-week variance) so the
#   total weekly spread still matches real scores.
# (Without the injury model the same calibration gives BETA0 0.49, C 8.3, TAU0 5.1, SIG_DRAFT 4.75, slope 1.04.)
BETA0, BETA_C, SIG_DRAFT, PRE_SLOPE, V_INJ, TAU0 = 0.51, 7.6, 4.68, 0.95, 5.18, 5.5
CAL_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "power_cal.json")
CAL = {}


def set_cal(key):
    """Load the league's constants from power_cal.json (FH_POWER_TAU0 overrides TAU0)."""
    global BETA0, BETA_C, SIG_DRAFT, PRE_SLOPE, V_INJ, TAU0, CAL
    with open(CAL_FILE) as f:
        CAL = json.load(f)["use"][key]
    BETA0, BETA_C, SIG_DRAFT, PRE_SLOPE, V_INJ, TAU0 = (CAL[k] for k in ("beta0", "beta_c", "sig_draft", "pre_slope", "v_inj", "tau0"))
    fz = LG.FROZEN.get(key) or {}
    if "tau0" in fz:   # frozen league (leagues.FROZEN): keep the live model's TAU0
        TAU0 = CAL["tau0"] = fz["tau0"]
        CAL = dict(CAL, frozen=True)
    if os.environ.get("FH_POWER_TAU0"):
        TAU0 = float(os.environ["FH_POWER_TAU0"])
NPATH = int(os.environ.get("FH_POWER_PATHS", "2000"))   # injury paths per team (each simulated season picks one)


def beta_t(t):
    return 1.0 - (1.0 - BETA0) * BETA_C / (BETA_C + max(0, t))


def tau_pre():
    return math.sqrt(TAU0 ** 2 + V_INJ + (BETA0 * SIG_DRAFT) ** 2)


def inj_model(slots, cands, weeks, fa, rids, seed, n=None):
    """Per team: injury paths over weeks. Returns (expected lineup by week/team, paths by team, within-season variance)."""
    rng = random.Random(seed)
    E, PT, vw = {w: {} for w in weeks}, {}, []
    for r in rids:
        mean, paths = INJ.team_paths(slots, lineup, {w: cands[w][r] for w in weeks}, weeks, n or NPATH, rng, fa)
        for w in weeks:
            E[w][r] = mean[w]
        PT[r] = paths
        vw.append(INJ.path_var(paths, weeks)[0])
    return E, PT, (sum(vw) / len(vw) if vw else 0.0)


def blend_w(gp):
    return gp / (gp + G0) if gp and gp > 0 else 0.0


def tau_k(k, sd):
    return 1.0 / math.sqrt(1.0 / TAU0 ** 2 + k / sd ** 2) if TAU0 > 0 else 0.0
# Power score weights (0-100 scale each)
PW = dict(strength=0.40, playoff=0.30, first=0.15, title=0.15)
FLEX = {"FLEX": {"RB", "WR", "TE"}, "SUPER_FLEX": {"QB", "RB", "WR", "TE"}, "REC_FLEX": {"WR", "TE"}, "WRRB_FLEX": {"RB", "WR"}}


def game_left(md):
    """Share of an NFL game still to play from Sleeper's scores metadata (quarter_num, time_remaining)."""
    try:
        q = int(md.get("quarter_num") or md.get("quarter") or 1)
    except (TypeError, ValueError):
        return 0.5
    if md.get("is_overtime") or q > 4:
        return 0.03
    try:
        mm, ss = str(md.get("time_remaining") or "15:00").split(":")
        t = int(mm) + int(ss) / 60.0
    except ValueError:
        t = 7.5
    return max(0.0, min(1.0, ((4 - q) * 15 + min(15.0, t)) / 60.0))


def get(path):
    return S.get_json(S.SLEEPER + path)


def lineup(slots, cands):
    """Best lineup: fixed slots first, then flex slots. cands: list of (pts, pos, pid). Returns (total, [pid])."""
    pool = sorted(cands, reverse=True)
    used, tot, ids = set(), 0.0, []
    for s in sorted(slots, key=lambda s: s in FLEX):
        ok = FLEX.get(s, {s})
        for c in pool:
            if c[2] not in used and c[1] in ok:
                used.add(c[2]); tot += c[0]; ids.append(c[2])
                break
    return tot, ids


def phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def history(season, last, reg_end, nplay, slots, fpts, rids, M, pairs, sched, LT, P, sd, sims, prior, nbye=2, bracket=None, pstart=None, end=None, consol=None, mode="consolation"):
    """Playoff / bye odds as they looked after each completed week t = 0 (preseason) .. last, using only what was known then:
    records and points for through week t, each team's roster going into week t+1 (Sleeper matchup data), player points per
    game through week t (blended with projection by games played), team-strength uncertainty tau_k(t), and Sleeper's week t+1 projection as each
    player's weekly rate for the rest of the season (zero on NFL byes). A player with no week t+1 projection is treated as
    back the next week unless LONG_TERM says the injury runs longer. Same scoring spread, tiebreaks and seeding as the main model.
    When bracket is given, each point also stores championship odds from that same reconstruction, then Sleeper's fixed bracket."""
    games = {}
    for g in sched:
        games.setdefault(g["week"], set()).update((g["home"], g["away"]))
    # Same bound as the loop below. In-season last is unchanged; a finished regular
    # season does not request the playoff week's projections or stats.
    known = history_last(last, reg_end)
    pj = {w: {e["player_id"]: e for e in S.sleeper_projections(season, w, "regular") if e.get("player_id")} for w in range(1, known + 2)}
    stats = {w: S.sleeper_stats(season, w, "regular") for w in range(1, known + 1)}
    out = []
    post_dev, pre_dev, paths0, vw0 = prior
    play_weeks = list(range(int(pstart), int(end) + 1)) if bracket and pstart and end else []

    def play_of(mu_po, inj_po, k_po):
        if not bracket:
            return None
        return dict(BR=bracket, pstart=pstart, mu=mu_po, inj=inj_po, k=k_po, CB=consol, mode=mode)

    # known == last during the season. At reg_end it is one week earlier, so this
    # loop never reads the playoff week.
    for t in range(-1, known + 1):
        if t <= 0:  # -1 = before the draft (keepers only, rosters and so injuries unknown: in the noise), 0 = after the draft
            pre = t < 0
            base = {r: 100.0 + (BETA0 * PRE_SLOPE * pre_dev[r] if pre else BETA0 * post_dev[r]) for r in rids}
            mu_reg = {w: dict(base) for w in range(1, reg_end + 1)}
            mu_po = {w: dict(base) for w in play_weeks} if play_weeks else None
            out.append(dict(week=t, **sim_odds(mu_reg, {r: [0.0, 0.0] for r in rids}, rids, pairs, nplay, sd if pre else math.sqrt(sd ** 2 - vw0),
                                               tau_pre() if pre else TAU0, sims, 1000 + t, None if pre else paths0, nbye=nbye,
                                               play=play_of(mu_po, None if pre else paths0, 1.0) if mu_po else None)))
            S.log("history %s done" % ("pre-draft" if t < 0 else "post-draft"))
            continue
        nxt = t + 1
        pg = {}
        for w in range(1, t + 1):
            for e in stats[w]:
                st_ = e.get("stats") or {}
                if e.get("player_id") and st_.get("gp"):
                    x = pg.setdefault(e["player_id"], [0, 0.0]); x[0] += 1; x[1] += fpts(st_)
        rec = {r: [0.0, 0.0] for r in rids}   # wins (ties .5), points for
        for w in range(1, t + 1):
            pts = {m["roster_id"]: m.get("points") or 0.0 for m in M[w]}
            for a, b in pairs(w):
                rec[a][1] += pts[a]; rec[b][1] += pts[b]
                if pts[a] > pts[b]: rec[a][0] += 1
                elif pts[b] > pts[a]: rec[b][0] += 1
                else: rec[a][0] += .5; rec[b][0] += .5
        roster = {m["roster_id"]: m.get("players") or [] for m in M[nxt]}

        def rate(pid):
            e = pj[nxt].get(pid)
            if not e:
                return None, None
            pr = max(0.0, fpts(e.get("stats") or {}))
            return pr, e.get("team") or (P.get(pid) or {}).get("team")

        def last_rate(pid):  # most recent positive projection up to week t+1 (for players out that week)
            for w in range(nxt, 0, -1):
                e = pj[w].get(pid)
                if e:
                    v = max(0.0, fpts(e.get("stats") or {}))
                    if v > 0:
                        return v, e.get("team")
            return 0.0, (P.get(pid) or {}).get("team")
        weeks = list(range(nxt, reg_end + 1))
        mu, cw = {w: {} for w in weeks}, {}
        mu_po, cw_po = ({w: {} for w in play_weeks}, {}) if play_weeks else (None, None)
        for r in rids:
            vals = {}
            for pid in roster.get(r, []):
                pr, tm = rate(pid)
                out_now = not pr
                if out_now:
                    pr, tm = last_rate(pid)
                g = pg.get(pid)
                wt = blend_w(g[0]) if g and pr else 0.0
                v = wt * g[1] / g[0] + (1 - wt) * pr if wt else pr
                lt = LT.get(pid)
                vals[pid] = (v, tm, out_now, lt)
            for w in weeks:
                c = []
                for pid, (v, tm, out_now, lt) in vals.items():
                    if tm not in games.get(w, ()):
                        continue
                    if out_now and (w == nxt or (lt and (lt["back"] == "season" or w < lt["back"]["week"]))):
                        continue
                    c.append((v, (P.get(pid) or {}).get("position") or "", pid))
                cw.setdefault(w, {})[r] = c
                mu[w][r] = lineup(slots, c)[0]
            if mu_po is not None:
                for w in play_weeks:
                    c = []
                    for pid, (v, tm, out_now, lt) in vals.items():
                        if tm not in games.get(w, ()):
                            continue
                        if out_now and (lt and (lt["back"] == "season" or w < lt["back"]["week"])):
                            continue
                        c.append((v, (P.get(pid) or {}).get("position") or "", pid))
                    cw_po.setdefault(w, {})[r] = c
                    mu_po[w][r] = lineup(slots, c)[0]
        # future injuries from week t+2 (week t+1's injury report is known); waiver fill-ins from week t+1 projections
        rost = {p for v in roster.values() for p in v}
        fa = INJ.fa_floor([(max(0.0, fpts(e.get("stats") or {})), (P.get(pid) or {}).get("position") or "", pid) for pid, e in pj[nxt].items()], rost)
        fw = weeks[1:]
        E, PT, vw = inj_model(slots, cw, fw, fa, rids, 3000 + t, NPATH // 2)
        for w in fw:
            for r in rids:
                mu[w][r] = E[w][r]
        PT_po = None
        if mu_po is not None and play_weeks:
            # Separate injury paths so the playoff and bye series stay on the old draws.
            Epo, PT_po, _vw_po = inj_model(slots, cw_po, play_weeks, fa, rids, 4000 + t, NPATH // 2)
            for w in play_weeks:
                for r in rids:
                    mu_po[w][r] = Epo[w][r]
        if t >= 1:  # scale to the league's real scoring level so far
            lg = sum(rec[r][1] for r in rids) / (t * len(rids))
            k = lg / (sum(mu[w][r] for w in weeks for r in rids) / (len(weeks) * len(rids)))
            for w in weeks:
                for r in rids:
                    mu[w][r] *= k
            if mu_po is not None:
                for w in play_weeks:
                    for r in rids:
                        mu_po[w][r] *= k
        else:
            k = 1.0
        b = beta_t(t)
        for w in weeks:  # shrink each team's edge over the league toward the prior's trust level
            lw = sum(mu[w].values()) / len(rids)
            for r in rids:
                mu[w][r] = lw + b * (mu[w][r] - lw)
        if mu_po is not None:
            for w in play_weeks:
                lw = sum(mu_po[w].values()) / len(rids)
                for r in rids:
                    mu_po[w][r] = lw + b * (mu_po[w][r] - lw)
        piece = dict(week=t, **sim_odds(mu, rec, rids, pairs, nplay, math.sqrt(sd ** 2 - k * k * vw), tau_k(t, sd), sims, 1000 + t, PT, k, nbye,
                                        play=play_of(mu_po, PT_po, k)))
        if weeks:  # forward strength after this week: mean remaining regular-season points, same mu the odds used
            piece["st"] = {r: round(sum(mu[w][r] for w in weeks) / len(weeks), 1) for r in rids}
        out.append(piece)
        S.log("history after week %d done" % t)
    return out


def sim_odds(mu, rec, rids, pairs, nplay, sd, tk, sims, seed, inj=None, k=1.0, nbye=2, play=None):
    """inj: {rid: [path {week: lineup change vs expected}]} (one path drawn per team per simulated season), scaled by k.

    play, when given, is the championship simulation that runs after the same regular-season draws:
    dict(BR, pstart, mu, inj). Playoff and bye counts are taken before those extra draws, so adding
    championship odds does not change the playoff or bye series.
    """
    rng, irng = random.Random(seed), random.Random(seed + 77)   # separate stream for injury paths: same scoring draws as without
    prng, pirng = random.Random(seed + 91), random.Random(seed + 92)   # championship games stay off the playoff/bye streams
    crng = random.Random(seed + 93)   # consolation games stay off the championship stream
    weeks = sorted(mu)
    po, bye = {r: 0 for r in rids}, {r: 0 for r in rids}
    title = {r: 0 for r in rids}
    reach = {r: 0 for r in rids}
    last = {r: 0 for r in rids}
    PR = {w: pairs(w) for w in weeks}
    play_inj = (play or {}).get("inj")
    for _ in range(sims):
        W = {r: rec[r][0] for r in rids}; F = {r: rec[r][1] for r in rids}
        off = {r: rng.gauss(0, tk) if tk else 0.0 for r in rids}
        ip = {r: inj[r][irng.randrange(len(inj[r]))] for r in rids} if inj else None
        ip_po = {r: play_inj[r][pirng.randrange(len(play_inj[r]))] for r in rids} if play_inj else ip
        for w in weeks:
            for a, b in PR[w]:
                da, db = (k * ip[a].get(w, 0.0), k * ip[b].get(w, 0.0)) if ip else (0.0, 0.0)
                x, y = rng.gauss(mu[w][a] + off[a] + da, sd), rng.gauss(mu[w][b] + off[b] + db, sd)
                F[a] += x; F[b] += y
                if x > y: W[a] += 1
                elif y > x: W[b] += 1
                else: W[a] += .5; W[b] += .5
        order = sorted(rids, key=lambda r: (-W[r], -F[r]))
        for i, r in enumerate(order[:nplay]):
            po[r] += 1
            if i < nbye: bye[r] += 1
        if play:
            seeds = order[:nplay]
            champ, finalists = play_seed_bracket_full(play["BR"], seeds, play["pstart"],
                                      lambda a, b, w, _m: sim_score_game(prng, play["mu"], w, a, b, off, ip_po, play.get("k", k), sd))
            if champ is not None:
                title[champ] += 1
            if finalists:
                reach[finalists[0]] += 1
                reach[finalists[1]] += 1
            if play.get("CB"):
                consol = order[nplay:]
                won, lost = play_consolation(play["CB"], consol, play["pstart"],
                                             lambda a, b, w, _m: sim_score_game(crng, play["mu"], w, a, b, off, ip_po, play.get("k", k), sd))
                last_r = last_place_team(play["CB"], won, lost, consol, nplay, len(rids), play.get("mode") or "consolation")
                if last_r is not None:
                    last[last_r] += 1
    out = dict(po={r: round(po[r] / sims * 100, 1) for r in rids}, bye={r: round(bye[r] / sims * 100, 1) for r in rids})
    if play:
        out["title"] = {r: round(title[r] / sims * 100, 1) for r in rids}
        out["reach"] = {r: round(reach[r] / sims * 100, 1) for r in rids}
        if play.get("CB"):
            out["last"] = {r: round(last[r] / sims * 100, 1) for r in rids}
    return out


def sim_score_game(rng, mu, week, a, b, off, inj, k, sd):
    """One simulated head-to-head. A tie goes to the first team, same as the in-season bracket."""
    da = k * inj[a].get(week, 0.0) if inj else 0.0
    db = k * inj[b].get(week, 0.0) if inj else 0.0
    x = rng.gauss(mu[week][a] + off[a] + da, sd)
    y = rng.gauss(mu[week][b] + off[b] + db, sd)
    return a if x >= y else b


def play_seed_bracket(BR, seeds, pstart, game):
    """Play Sleeper's seed chart. game(a, b, week, match) returns the winner. Returns the champion."""
    champ, _finalists = play_seed_bracket_full(BR, seeds, pstart, game)
    return champ


def play_seed_bracket_full(BR, seeds, pstart, game):
    """Same winners-bracket walk as play_seed_bracket, also returning the two finalists."""
    won, champ, finalists = {}, None, None
    for x in BR:
        a = seeds[x["a"][1] - 1] if x["a"][0] == "s" else won[x["a"][1]]
        b = seeds[x["b"][1] - 1] if x["b"][0] == "s" else won[x["b"][1]]
        won[x["m"]] = game(a, b, pstart + x["r"] - 1, x)
        if x.get("final"):
            champ = won[x["m"]]
            finalists = (a, b)
    return champ, finalists


def bracket_side(x, n):
    """One side of a Sleeper bracket game: a roster id, or the winner or loser of an earlier match."""
    f = x.get("t%d_from" % n) or {}
    if "w" in f:
        return ("w", f["w"])
    if "l" in f:
        return ("l", f["l"])
    if x.get("t%d" % n) not in (None, ""):
        try:
            return ("t", int(x["t%d" % n]))
        except (TypeError, ValueError):
            return None
    return None


def consolation_mode(raw):
    """How the losers bracket advances. Winners advancing is a consolation bracket.
    Losers advancing is a toilet bowl, where the lower score moves toward last place."""
    fin = [x for x in raw or [] if x.get("p") == 1]
    if not fin:
        return "consolation"
    kinds = set()
    for n in (1, 2):
        side = bracket_side(fin[0], n)
        if side and side[0] in ("w", "l"):
            kinds.add(side[0])
    return "toilet" if kinds == {"l"} else "consolation"


def consolation_chart(raw, order, nplay):
    """Losers bracket as consolation-seed matches. Consolation seed 1 is the best team outside the playoffs."""
    seeds = list(order[nplay:])
    seed = {r: i + 1 for i, r in enumerate(seeds)}
    out = []
    for x in sorted(raw or [], key=lambda g: (g.get("r") or 0, g.get("m") or 0)):
        sides = []
        for n in (1, 2):
            side = bracket_side(x, n)
            if not side:
                return None
            if side[0] == "t":
                if side[1] not in seed:
                    return None
                sides.append(("s", seed[side[1]]))
            else:
                sides.append(side)
        out.append(dict(m=x["m"], r=x.get("r") or 1, a=sides[0], b=sides[1], p=x.get("p")))
    return out or None


def play_consolation(chart, seeds, pstart, game):
    """Play the losers bracket. game returns the higher score. Returns score winners and losers by match."""
    won, lost = {}, {}
    for x in chart:
        a = seeds[x["a"][1] - 1] if x["a"][0] == "s" else (won if x["a"][0] == "w" else lost)[x["a"][1]]
        b = seeds[x["b"][1] - 1] if x["b"][0] == "s" else (won if x["b"][0] == "w" else lost)[x["b"][1]]
        winner = game(a, b, pstart + x["r"] - 1, x)
        won[x["m"]] = winner
        lost[x["m"]] = b if winner == a else a
    return won, lost


def consolation_places(chart, won, lost, seeds, nplay, nteams, mode="consolation"):
    """Place the non-playoff teams. Last place is the worst of these places.

    Consolation: placement games award the best remaining places, and a team with
    no placement game takes the next open place, worst leftover last.
    Toilet bowl: the lower score advances toward the bottom, and the loser of the
    toilet final finishes last.
    """
    places = {}
    if mode == "toilet":
        fin = [x for x in chart if x.get("p") == 1]
        if fin:
            game = fin[0]
            places[lost[game["m"]]] = nteams
            places[won[game["m"]]] = nteams - 1
        leftover = [r for r in seeds if r not in places]
        place = nplay + 1
        for r in leftover:
            places[r] = place
            place += 1
        return places
    place = nplay + 1
    for x in sorted([g for g in chart if g.get("p")], key=lambda g: g.get("p") or 99):
        places[won[x["m"]]] = place
        places[lost[x["m"]]] = place + 1
        place += 2
    leftover = [r for r in seeds if r not in places]
    leftover.sort(key=lambda r: -seeds.index(r))
    for r in leftover:
        places[r] = place
        place += 1
    return places


def last_place_team(chart, won, lost, seeds, nplay, nteams, mode="consolation"):
    places = consolation_places(chart, won, lost, seeds, nplay, nteams, mode)
    for r, place in places.items():
        if place == nteams:
            return r
    return None


def last_place_rule(nteams, nplay, mode):
    last = nteams
    if mode == "toilet":
        return ("Last place is %dth. Teams that miss the playoffs enter Sleeper's toilet bowl. "
                "The lower score advances toward the bottom, and the team with fewer points in the toilet-bowl final finishes last. "
                "Playoff teams finish 1st through %dth from the winners bracket and its placement games, so they cannot finish last."
                % (last, nplay))
    if nteams == 14 and nplay == 7:
        how = ("The consolation bracket has seven teams. Placement games decide 8th through 13th. "
               "One consolation team has no placement game: the loser of the round-2 game between two first-round losers. That team finishes 14th.")
    elif nteams == 12 and nplay == 6:
        how = ("Placement games decide 7th through 12th. "
               "The loser of the consolation game for 11th and 12th finishes 12th.")
    else:
        how = ("Placement games decide the order below the playoff teams. "
               "A consolation team with no placement game takes the next open place, and the worst consolation finish is last.")
    return ("Last place is %dth. Teams that miss the playoffs enter Sleeper's consolation bracket, where the higher score advances. "
            "%s "
            "Playoff teams finish 1st through %dth from the winners bracket and its placement games, so they cannot finish last. "
            "Regular-season standing alone does not decide last place."
            % (last, how, nplay))


def title_path(raw):
    """Winners-bracket matches on the path to the title, earlier rounds first.

    Consolation games (placement other than the final) are left out. Each match keeps
    Sleeper's occupants and winner when those are filled in.
    """
    by = {x["m"]: x for x in raw or []}
    fin = [x for x in raw or [] if x.get("p") == 1]
    if not fin:
        return []
    need, seen, out = [fin[0]["m"]], set(), []
    while need:
        m = need.pop()
        if m in seen or m not in by:
            continue
        seen.add(m)
        x = by[m]
        out.append(x)
        for n in (1, 2):
            src = x.get("t%d_from" % n) or {}
            if "w" in src:
                need.append(src["w"])
    out.sort(key=lambda x: (x.get("r") or 0, x.get("m") or 0))
    return out


def bracket_losers(raw):
    """Roster ids that already lost a winners-bracket game."""
    lost = set()
    path_ids = {x["m"] for x in title_path(raw)}
    games = [x for x in raw or [] if x.get("m") in path_ids or x.get("p") in (None, 1)]
    for x in games:
        if x.get("l") not in (None, ""):
            try:
                lost.add(int(x["l"]))
            except (TypeError, ValueError):
                pass
        elif x.get("w") not in (None, "") and x.get("t1") not in (None, "") and x.get("t2") not in (None, ""):
            try:
                w, a, b = int(x["w"]), int(x["t1"]), int(x["t2"])
            except (TypeError, ValueError):
                continue
            lost.add(b if w == a else a if w == b else None)
    lost.discard(None)
    return lost


def match_sides(x, won):
    """Current occupants of a Sleeper winners-bracket match, or None if a side is not known yet."""
    sides = []
    for n in (1, 2):
        src = x.get("t%d_from" % n) or {}
        if "w" in src:
            if src["w"] not in won:
                return None
            sides.append(won[src["w"]])
        elif x.get("t%d" % n) not in (None, ""):
            try:
                sides.append(int(x["t%d" % n]))
            except (TypeError, ValueError):
                return None
        else:
            return None
    return sides[0], sides[1]


def known_winner(x, pts=None):
    """Winner of a decided winners-bracket game, from Sleeper or from the two scores."""
    if x.get("w") not in (None, ""):
        try:
            return int(x["w"])
        except (TypeError, ValueError):
            return None
    if not pts:
        return None
    sides = match_sides(x, {})
    if not sides:
        return None
    a, b = sides
    if a not in pts or b not in pts:
        return None
    if pts[a] > pts[b]:
        return a
    if pts[b] > pts[a]:
        return b
    return None


def title_alive(rids, nplay_ids, raw):
    """Teams that can still win the championship: in the field, and not already beaten in the winners bracket."""
    lost = bracket_losers(raw)
    champ = bracket_champion(raw)
    if champ is not None:
        return {champ}
    return {r for r in nplay_ids if r not in lost}


def live_week_outlook(slots, matchups, team, rids, P, proj, fpts, LT, key, week, done, live, left, pg):
    """Current-week mean, locked points, and remaining share, matching the in-season live week.

    Starters whose game is final keep their real points. Starters in a game under way keep
    their points so far plus the rest of their value scaled by the time left. Open slots
    use the best lineup from players who have not played yet.
    """
    def ppts(pid):
        e = proj.get(pid)
        if not e:
            return 0.0
        lt = LT.get(pid)
        if lt and (lt["back"] == "season" or week < lt["back"]["week"]):
            return 0.0
        if PC.ruled_out(pid, (P.get(pid) or {}).get("injury_status"), key):
            return 0.0
        return max(0.0, fpts(e.get("stats") or {}))

    def val(pid):
        b = ppts(pid)
        if b <= 0:
            return 0.0
        g = pg.get(pid)
        wt = blend_w(g[0]) if g else 0.0
        return wt * max(0.0, g[1] / g[0]) + (1 - wt) * b if wt else b

    def nfl(pid):
        e = proj.get(pid) or {}
        return e.get("team") or (P.get(pid) or {}).get("team")

    def pos(pid):
        return (P.get(pid) or {}).get("position") or ""

    by = {m["roster_id"]: m for m in matchups or []}
    locked, rem, mu, frac = {}, {}, {}, {}
    for r in rids:
        m = by.get(r) or {}
        sp = dict(zip(m.get("starters") or [], m.get("starters_points") or []))
        sp.update({p: v for p, v in (m.get("players_points") or {}).items() if v is not None})
        lk, free, lv = 0.0, list(slots), 0.0
        for i, pid in enumerate(m.get("starters") or []):
            g = (week, nfl(pid))
            if pid and pid != "0" and (g in done or g in live):
                lk += sp.get(pid) or 0.0
                if g in live and g not in done:
                    lv += val(pid) * left.get(g, 0.5)
                if i < len(slots):
                    free.remove(slots[i])
        avail = [(val(p), pos(p), p) for p in team[r]["players"]
                 if (week, nfl(p)) not in done and (week, nfl(p)) not in live]
        locked[r], rem[r] = lk, lineup(free, avail)[0] + lv
        mu[r] = locked[r] + rem[r]
        frac[r] = rem[r] / mu[r] if mu[r] else 1.0
    return dict(locked=locked, rem=rem, mu=mu, frac=frac)


def game_states(sched, season, week):
    """NFL games of `week` that are final, under way, and the share of each live game still to play."""
    done = {(g["week"], tm) for g in sched if g.get("week") == week and g.get("status") == "complete" for tm in (g["home"], g["away"])}
    live = {(g["week"], tm) for g in sched if g.get("week") == week and g.get("status") in ("in_game", "in_progress") for tm in (g["home"], g["away"])}
    left = {}
    for g in S.sleeper_scores(season, week):
        md = g.get("metadata") or {}
        tms = [md.get("home_team"), md.get("away_team")]
        if g.get("status") == "complete" or md.get("is_over"):
            done |= {(week, t) for t in tms if t}
            live -= {(week, t) for t in tms}
        elif g.get("status") in ("in_game", "in_progress") or md.get("is_in_progress"):
            live |= {(week, t) for t in tms if t}
            left.update({(week, t): game_left(md) for t in tms if t})
    for x in live:
        left.setdefault(x, 0.5)
    return done, live, left


def title_odds_known(BR, raw, seeds, mu, pstart, sims, seed, inj, k, sd, tk, live=None, decided=None):
    """Championship percent with the playoff field already known.

    decided maps match id to the winner of a finished game. live, when set, is the
    current playoff week's outlook (locked points and remaining projection). A team
    that cannot win is left at 0 by the simulation itself: it never reaches the final.
    """
    rates = bracket_rates_known(BR, raw, seeds, mu, pstart, sims, seed, inj, k, sd, tk, live=live, decided=decided)
    return rates["title"]


def bracket_rates_known(BR, raw, seeds, mu, pstart, sims, seed, inj, k, sd, tk, live=None, decided=None):
    """Championship and reach-the-final percents from the same winners-bracket draws."""
    rng, irng = random.Random(seed), random.Random(seed + 77)
    field = list(seeds)
    title = {r: 0 for r in field}
    reach = {r: 0 for r in field}
    decided = dict(decided or {})
    path = title_path(raw)
    round1 = [x for x in path if x.get("r") == 1]
    use_raw = bool(round1) and all(x.get("t1") not in (None, "") and x.get("t2") not in (None, "") for x in round1)
    for _ in range(sims):
        off = {r: rng.gauss(0, tk) if tk else 0.0 for r in field}
        ip = {r: inj[r][irng.randrange(len(inj[r]))] for r in field} if inj else None

        def game(a, b, week, match):
            mid = match["m"] if isinstance(match, dict) else match
            if mid in decided:
                return decided[mid]
            if live and week == live["week"]:
                fa, fb = live["frac"].get(a, 1.0), live["frac"].get(b, 1.0)
                xa = live["locked"].get(a, 0.0) + rng.gauss(live["rem"].get(a, mu.get(week, {}).get(a, 0.0)) + fa * off.get(a, 0.0),
                                                           sd * math.sqrt(max(fa, 0.0)))
                xb = live["locked"].get(b, 0.0) + rng.gauss(live["rem"].get(b, mu.get(week, {}).get(b, 0.0)) + fb * off.get(b, 0.0),
                                                           sd * math.sqrt(max(fb, 0.0)))
                return a if xa >= xb else b
            return sim_score_game(rng, mu, week, a, b, off, ip, k, sd)

        champ, finalists = None, None
        if use_raw:
            won, ok = {}, True
            for x in path:
                if x["m"] in decided:
                    won[x["m"]] = decided[x["m"]]
                else:
                    sides = match_sides(x, won)
                    if not sides:
                        ok = False
                        break
                    won[x["m"]] = game(sides[0], sides[1], pstart + x["r"] - 1, x)
                if x.get("p") == 1:
                    champ = won[x["m"]]
                    finalists = match_sides(x, won)
            if not ok:
                champ, finalists = None, None
        if champ is None:
            champ, finalists = play_seed_bracket_full(BR, field, pstart, game)
        if champ is not None:
            title[champ] = title.get(champ, 0) + 1
        if finalists:
            reach[finalists[0]] = reach.get(finalists[0], 0) + 1
            reach[finalists[1]] = reach.get(finalists[1], 0) + 1
    n = float(sims) or 1.0
    return dict(
        title={r: round(title.get(r, 0) / n * 100, 1) for r in field},
        reach={r: round(reach.get(r, 0) / n * 100, 1) for r in field},
    )


def decided_bracket_games(raw, matchups_by_week, pstart, sched, season, P, through_week, current_week=None):
    """Match winners already known through `through_week`.

    A current playoff week can also lock a game whose starters have all finished,
    even when the rest of that week is still open.
    """
    decided = {}
    team_of = S.team_lookup([], P)
    scores_cache = {}
    for x in title_path(raw):
        week = pstart + int(x.get("r") or 1) - 1
        rows = matchups_by_week.get(week) or []
        pts = {m["roster_id"]: float(m.get("points") or 0.0) for m in rows} if rows else None
        winner = None
        if week <= through_week:
            winner = known_winner(x, pts)
            if winner is None and pts:
                sides = match_sides(x, decided)
                if sides:
                    winner = known_winner({"t1": sides[0], "t2": sides[1]}, pts)
        elif current_week is not None and week == current_week and rows and pts:
            if week not in scores_cache:
                scores_cache[week] = S.sleeper_scores(season, week)
            finished = {frozenset(p) for p in S.finished_matchups(rows, team_of, week, sched, scores_cache[week])}
            sides = match_sides(x, decided)
            if sides and frozenset(sides) in finished:
                winner = known_winner({"t1": sides[0], "t2": sides[1]}, pts)
            elif x.get("w") not in (None, ""):
                winner = known_winner(x, pts)
        if winner is not None:
            decided[x["m"]] = winner
    return decided


def consolation_sides(x, won, lost):
    """Current occupants of a losers-bracket match, or None if a side is not known yet."""
    sides = []
    for n in (1, 2):
        side = bracket_side(x, n)
        if not side:
            return None
        if side[0] == "w":
            if side[1] not in won:
                return None
            sides.append(won[side[1]])
        elif side[0] == "l":
            if side[1] not in lost:
                return None
            sides.append(lost[side[1]])
        else:
            sides.append(side[1])
    return sides[0], sides[1]


def decided_consolation_games(raw, matchups_by_week, pstart, sched, season, P, through_week, current_week=None):
    """Losers-bracket winners already known through `through_week`."""
    decided = {}
    lost = {}
    team_of = S.team_lookup([], P)
    scores_cache = {}
    games = sorted(raw or [], key=lambda g: (g.get("r") or 0, g.get("m") or 0))
    for x in games:
        week = pstart + int(x.get("r") or 1) - 1
        rows = matchups_by_week.get(week) or []
        pts = {m["roster_id"]: float(m.get("points") or 0.0) for m in rows} if rows else None
        sides = consolation_sides(x, decided, lost)
        winner = None
        if week <= through_week:
            winner = known_winner(x, pts)
            if winner is None and pts and sides:
                winner = known_winner({"t1": sides[0], "t2": sides[1]}, pts)
        elif current_week is not None and week == current_week and rows and pts and sides:
            if week not in scores_cache:
                scores_cache[week] = S.sleeper_scores(season, week)
            finished = {frozenset(p) for p in S.finished_matchups(rows, team_of, week, sched, scores_cache[week])}
            if frozenset(sides) in finished:
                winner = known_winner({"t1": sides[0], "t2": sides[1]}, pts)
            elif x.get("w") not in (None, ""):
                winner = known_winner(x, pts)
        if winner is not None and sides:
            decided[x["m"]] = winner
            lost[x["m"]] = sides[0] if winner == sides[1] else sides[1]
    return decided


def last_odds_known(chart, raw, consol, mu, pstart, sims, seed, inj, k, sd, tk, nplay, nteams, mode="consolation", live=None, decided=None):
    """Chance each consolation team finishes last. Playoff teams are left out and stay 0."""
    rng, irng = random.Random(seed), random.Random(seed + 77)
    field = list(consol)
    last = {r: 0 for r in field}
    decided = dict(decided or {})
    lost_known = {}
    for mid, winner in decided.items():
        game = next((x for x in raw or [] if x.get("m") == mid), None)
        sides = consolation_sides(game, decided, lost_known) if game else None
        if sides:
            lost_known[mid] = sides[0] if winner == sides[1] else sides[1]
    for _ in range(sims):
        off = {r: rng.gauss(0, tk) if tk else 0.0 for r in field}
        ip = {r: inj[r][irng.randrange(len(inj[r]))] for r in field} if inj else None

        def game(a, b, week, match):
            mid = match["m"] if isinstance(match, dict) else match
            if mid in decided:
                return decided[mid]
            if live and week == live["week"]:
                fa, fb = live["frac"].get(a, 1.0), live["frac"].get(b, 1.0)
                xa = live["locked"].get(a, 0.0) + rng.gauss(live["rem"].get(a, mu.get(week, {}).get(a, 0.0)) + fa * off.get(a, 0.0),
                                                           sd * math.sqrt(max(fa, 0.0)))
                xb = live["locked"].get(b, 0.0) + rng.gauss(live["rem"].get(b, mu.get(week, {}).get(b, 0.0)) + fb * off.get(b, 0.0),
                                                           sd * math.sqrt(max(fb, 0.0)))
                return a if xa >= xb else b
            return sim_score_game(rng, mu, week, a, b, off, ip, k, sd)

        won, lost = {}, {}
        ok = True
        for x in chart:
            if x["m"] in decided:
                winner = decided[x["m"]]
                sides = consolation_sides(x, won, lost)
                if not sides:
                    # decided game whose earlier sides are already known from decided/lost_known
                    sides = consolation_sides(x, decided, lost_known)
                if not sides:
                    ok = False
                    break
                won[x["m"]] = winner
                lost[x["m"]] = sides[0] if winner == sides[1] else sides[1]
            else:
                sides = consolation_sides(x, won, lost)
                if not sides:
                    ok = False
                    break
                winner = game(sides[0], sides[1], pstart + x["r"] - 1, x)
                won[x["m"]] = winner
                lost[x["m"]] = sides[1] if winner == sides[0] else sides[0]
        if not ok:
            won, lost = play_consolation(chart, field, pstart, game)
        last_r = last_place_team(chart, won, lost, field, nplay, nteams, mode)
        if last_r is not None:
            last[last_r] = last.get(last_r, 0) + 1
    n = float(sims) or 1.0
    return {r: round(last.get(r, 0) / n * 100, 1) for r in field}


def fill_last(rids, field_odds):
    """Last-place percent for every team. Playoff teams are 0."""
    return {r: float(field_odds.get(r, 0.0)) for r in rids}


def fill_title(rids, field_odds, alive):
    """Championship percent for every team. Teams already out of the winners bracket are 0."""
    out = {}
    for r in rids:
        if r not in alive:
            out[r] = 0.0
        else:
            out[r] = float(field_odds.get(r, 0.0))
    return out


def stake_odds(draws, rec, rids, pairs, nplay, cur):
    """Playoff rate if each team is assigned the win, and the loss, in week `cur`.

    draws is the list of {week: {roster: points}} already drawn by the simulation.
    Each team keeps the points it scored in that draw. Only the win or the loss is
    assigned, so a team can "win" a game it scored fewer points in. Every other
    game stays as drawn. Returns {roster: {opp, win, loss}} in percent, or None
    when this week was not part of the simulation (the regular season is over).
    """
    if not draws or cur not in draws[0]:
        return None
    weeks = sorted(w for w in draws[0] if w in pairs)
    matchups = list(pairs.get(cur) or [])
    if not matchups:
        return None
    opp = {}
    for a, b in matchups:
        opp[a], opp[b] = b, a
    n = len(draws)
    hit = {r: [0, 0] for r in rids}  # times the forced win, and the forced loss, still made the playoffs
    base_w = {r: rec[r]["w"] + 0.5 * rec[r]["t"] for r in rids}
    base_f = {r: float(rec[r]["pf"]) for r in rids}
    for draw in draws:
        W = dict(base_w)
        F = dict(base_f)
        natural = {}
        for w in weeks:
            sc = draw[w]
            for x, y in pairs[w]:
                sx, sy = sc[x], sc[y]
                F[x] += sx
                F[y] += sy
                if sx > sy:
                    W[x] += 1
                    got = x
                elif sy > sx:
                    W[y] += 1
                    got = y
                else:
                    W[x] += 0.5
                    W[y] += 0.5
                    got = None
                if w == cur:
                    natural[(x, y)] = got
        for (x, y), got in natural.items():
            for winner in (x, y):
                W2 = dict(W)
                if got is None:
                    W2[x] -= 0.5
                    W2[y] -= 0.5
                else:
                    W2[got] -= 1
                W2[winner] += 1
                made = set(sorted(rids, key=lambda r: (-W2[r], -F[r]))[:nplay])
                loser = y if winner == x else x
                if winner in made:
                    hit[winner][0] += 1
                if loser in made:
                    hit[loser][1] += 1
    return {r: dict(opp=opp[r], win=round(hit[r][0] / n * 100, 1), loss=round(hit[r][1] / n * 100, 1)) for r in rids if r in opp}


def root_odds(draws, rec, rids, pairs, nplay, cur):
    """Playoff percent for every team if each side of each current-week game is assigned the win.

    Same draws and assignment as stake_odds. Returns a list of {a, b, po} with po[roster]
    the percent, or None when this week was not simulated.
    """
    if not draws or cur not in draws[0]:
        return None
    weeks = sorted(w for w in draws[0] if w in pairs)
    matchups = list(pairs.get(cur) or [])
    if not matchups:
        return None
    n = len(draws)
    hit = {(a, b): {a: {r: 0 for r in rids}, b: {r: 0 for r in rids}} for a, b in matchups}
    base_w = {r: rec[r]["w"] + 0.5 * rec[r]["t"] for r in rids}
    base_f = {r: float(rec[r]["pf"]) for r in rids}
    for draw in draws:
        W = dict(base_w)
        F = dict(base_f)
        natural = {}
        for w in weeks:
            sc = draw[w]
            for x, y in pairs[w]:
                sx, sy = sc[x], sc[y]
                F[x] += sx
                F[y] += sy
                if sx > sy:
                    W[x] += 1
                    got = x
                elif sy > sx:
                    W[y] += 1
                    got = y
                else:
                    W[x] += 0.5
                    W[y] += 0.5
                    got = None
                if w == cur:
                    natural[(x, y)] = got
        for (x, y), got in natural.items():
            if (x, y) not in hit:
                continue
            for winner in (x, y):
                W2 = dict(W)
                if got is None:
                    W2[x] -= 0.5
                    W2[y] -= 0.5
                else:
                    W2[got] -= 1
                W2[winner] += 1
                made = set(sorted(rids, key=lambda r: (-W2[r], -F[r]))[:nplay])
                box = hit[(x, y)][winner]
                for r in made:
                    box[r] += 1
    out = []
    for a, b in matchups:
        po = {}
        for side in (a, b):
            po[side] = {r: round(hit[(a, b)][side][r] / n * 100, 1) for r in rids}
        out.append(dict(a=a, b=b, po=po))
    return out


def _blank_clinch(rids):
    return {r: dict(clinch=False, elim=False, bye_clinch=False, bye_elim=False,
                    scenario="", bye_scenario="", out_if="", best_rank=None, worst_rank=None) for r in rids}


def _win_phrase(n, tail):
    """'1 win' or '2 wins', then tail ('', ' plus help', ' plus tiebreak help')."""
    return "%d win%s%s" % (n, "" if n == 1 else "s", tail)


def _scenario(n_out, n_worst, n_best):
    """Short path for a team that is neither clinched nor eliminated.

    n_*[k] counts remaining-game outcomes in which this team wins exactly k of its own games.
    'In with k wins' means every outcome with at least k wins is in even if this team loses
    every points-for tie. Otherwise the smallest k that is in under the best tie is used:
    'plus tiebreak help' when every such outcome still has them in the group (only the tie
    can knock them out), 'plus help' when some of those outcomes leave them strictly short,
    and 'win out and lots of help' when they must win every game and fewer than half of
    those outcomes get them in even with the tiebreak.
    """
    G = len(n_out) - 1

    def covers(arr, k):
        return sum(n_out[k:]) > 0 and all(arr[j] == n_out[j] for j in range(k, G + 1))

    for k in range(0, G + 1):
        if covers(n_worst, k):
            return "" if k == 0 else "In with " + _win_phrase(k, "")
    for k in range(0, G + 1):
        if covers(n_best, k):
            if k == 0:
                return "Needs tiebreak help"
            if k == G and G > 1:
                return "Needs to win out plus tiebreak help"
            return "Needs " + _win_phrase(k, " plus tiebreak help")
    live = [k for k in range(0, G + 1) if n_best[k]]
    if not live:
        return ""
    N = live[0]
    if N == 0:
        return "Needs help"
    if N == G and n_out[N] and n_best[N] / n_out[N] < 0.5:
        return "Needs to win out and lots of help"
    return "Needs " + _win_phrase(N, " plus help")


def _loss_words(n, games):
    """'lose 1', 'lose 2', or 'lose out' when every remaining game is a loss."""
    if n == games:
        return "lose out"
    if n == 1:
        return "lose 1"
    return "lose %d" % n


def _out_if(n_out, n_worst, n_best):
    """Fewest losses that can miss the playoffs, and whether that miss needs more than the losses.

    A miss is a worst-case rank outside the spots (this team loses every points-for tie).
    A strict miss is outside even if this team wins every tie. n_*[k] counts outcomes with
    exactly k wins. Clinched and eliminated are named outright.
    """
    G = len(n_out) - 1
    if all(n_worst[k] == n_out[k] for k in range(G + 1)) and sum(n_out) > 0:
        return "Clinched"
    if sum(n_best) == 0:
        return "Eliminated"
    L = next(L for L in range(0, G + 1) if n_out[G - L] > n_worst[G - L])
    k = G - L
    strict = n_out[k] - n_best[k] > 0
    tie_only = not strict
    safe = n_worst[k] > 0
    if L == 0:
        if tie_only and not safe:
            return "Out unless they win out and win tiebreaks"
        if tie_only:
            return "Out if they win out and lose tiebreaks"
        if not safe:
            return "Out unless they win out and get help"
        return "Out if they win out and get no help"
    words = _loss_words(L, G)
    if n_best[k] == 0:
        return "Out if they " + words
    if tie_only and L == G:
        return "Out only if they lose out and lose tiebreaks"
    if tie_only:
        return "Out if they " + words + " and lose tiebreaks"
    return "Out if they " + words + " and get no help"


def fold_result(rec, a, b, pts):
    """Add one finished fantasy matchup to the running record. pts maps roster id to points."""
    for x, y in ((a, b), (b, a)):
        px, py = float(pts[x]), float(pts[y])
        rec[x]["pf"] += px
        rec[x]["pa"] += py
        rec[x]["scores"].append(px)
        rec[x]["w" if px > py else "l" if px < py else "t"] += 1


def drop_pairs(pairs, finished):
    """Pair list with the finished head-to-heads removed. Order of the rest is kept."""
    done = {frozenset(p) for p in finished}
    return [p for p in pairs if frozenset(p) not in done]


def playoff_clinch(rec, rids, matchups, nplay, nbye, weeks_left):
    """Exact clinch and elimination from the real remaining matchups.

    The matchups passed in are the ones not yet decided. A fantasy matchup is decided
    once both lineups' starters have finished their NFL games, and a whole week is
    decided once every NFL game is final or every starter is done. Neither check reads
    /state/nfl. Each remaining matchup is a win or a loss, at most 2^14 outcomes, and
    only when two or fewer regular-season weeks remain. Points for can still move, so a
    tie on wins is not broken with today's points: worst rank puts this team behind
    everyone it is tied with, best rank puts it ahead of them. Sleeper's order is wins,
    then points for, then points against; that full order is used only when no games
    remain. With three or more weeks left the flags stay false.
    """
    rids = list(rids)
    if weeks_left > 2 or len(matchups) > 14:
        return _blank_clinch(rids)
    units = {r: 2 * rec[r]["w"] + rec[r].get("t", 0) for r in rids}

    def pack(best, worst, n_out=None, n_worst_po=None, n_best_po=None, n_worst_bye=None, n_best_bye=None):
        out = {}
        for r in rids:
            clinch = worst[r] <= nplay
            elim = best[r] > nplay
            bye_clinch = worst[r] <= nbye if nbye else False
            bye_elim = best[r] > nbye if nbye else True
            scenario = "" if clinch or elim or not n_out else _scenario(n_out[r], n_worst_po[r], n_best_po[r])
            bye_scenario = ""
            if nbye and not bye_clinch and not bye_elim and n_out:
                bye_scenario = _scenario(n_out[r], n_worst_bye[r], n_best_bye[r])
            if n_out:
                out_if = _out_if(n_out[r], n_worst_po[r], n_best_po[r])
            elif clinch:
                out_if = "Clinched"
            elif elim:
                out_if = "Eliminated"
            else:
                out_if = ""
            out[r] = dict(clinch=clinch, elim=elim, bye_clinch=bye_clinch, bye_elim=bye_elim,
                          scenario=scenario, bye_scenario=bye_scenario, out_if=out_if,
                          best_rank=best[r], worst_rank=worst[r])
        return out

    if not matchups:
        order = sorted(rids, key=lambda r: (-units[r], -rec[r].get("pf", 0.0), -rec[r].get("pa", 0.0)))
        rank = {r: i + 1 for i, r in enumerate(order)}
        return pack(rank, rank)

    games = [(a, b) for a, b in matchups]
    own = {r: [] for r in rids}
    for i, (a, b) in enumerate(games):
        own[a].append(i)
        own[b].append(i)
    n_out, n_wp, n_bp, n_wb, n_bb = {}, {}, {}, {}, {}
    for r in rids:
        g = len(own[r]) + 1
        n_out[r] = [0] * g
        n_wp[r] = [0] * g
        n_bp[r] = [0] * g
        n_wb[r] = [0] * g
        n_bb[r] = [0] * g
    best = {r: len(rids) + 1 for r in rids}
    worst = {r: 0 for r in rids}
    n = len(games)
    for mask in range(1 << n):
        wins = dict(units)
        got = {r: 0 for r in rids}
        for i, (a, b) in enumerate(games):
            if (mask >> i) & 1:
                wins[a] += 2
                got[a] += 1
            else:
                wins[b] += 2
                got[b] += 1
        order = sorted(rids, key=lambda r: -wins[r])
        i = 0
        while i < len(order):
            j = i + 1
            while j < len(order) and wins[order[j]] == wins[order[i]]:
                j += 1
            for t in order[i:j]:
                b, w = i + 1, j
                k = got[t]
                best[t] = min(best[t], b)
                worst[t] = max(worst[t], w)
                n_out[t][k] += 1
                if w <= nplay:
                    n_wp[t][k] += 1
                if b <= nplay:
                    n_bp[t][k] += 1
                if nbye and w <= nbye:
                    n_wb[t][k] += 1
                if nbye and b <= nbye:
                    n_bb[t][k] += 1
            i = j
    return pack(best, worst, n_out, n_wp, n_bp, n_wb, n_bb)


def _slot(x, n):
    """One side of a Sleeper bracket game: a roster id, or the winner of an earlier match."""
    f = x.get("t%d_from" % n)
    if f and "w" in f:
        return ("w", f["w"])
    if x.get("t%d" % n) and not f:
        return ("t", x["t%d" % n])
    return None


def seven_team_chart(B):
    """Seed chart for Sleeper's 7-team winners bracket, ignoring the roster ids in it.

    Shape: one bye (seed 1) plays the winner of 4v5; 2v7 and 3v6 play, and those
    winners meet. Sleeper writes the current occupants into the slots and does not
    refresh them when the week finishes, so a team that just fell to 8th still
    occupies the 7 seed. The match numbers and which side is which stay as Sleeper
    has them. Returns None when the bracket is not this shape.
    """
    by = {x["m"]: x for x in B or []}
    fin = [x for x in B or [] if x.get("p") == 1]
    if len(fin) != 1:
        return None
    final = fin[0]
    a, b = _slot(final, 1), _slot(final, 2)
    if not a or not b or a[0] != "w" or b[0] != "w":
        return None

    def kids(x):
        return _slot(x, 1), _slot(x, 2)

    def bye_match(x):
        k = kids(x)
        return bool(k[0] and k[1] and sorted(s[0] for s in k) == ["t", "w"])

    def pair_match(x):
        k = kids(x)
        return bool(k[0] and k[1] and k[0][0] == "w" and k[1][0] == "w")

    left, right = by.get(a[1]), by.get(b[1])
    if not left or not right:
        return None
    if bye_match(left) and pair_match(right):
        bye_m, pair_m = left, right
    elif bye_match(right) and pair_match(left):
        bye_m, pair_m = right, left
    else:
        return None
    bk = kids(bye_m)
    play_id = bk[0][1] if bk[0][0] == "w" else bk[1][1]
    play = by.get(play_id)
    pk = kids(pair_m)
    others = [by.get(pk[0][1]), by.get(pk[1][1])]
    if not play or any(x is None for x in others):
        return None
    others.sort(key=lambda x: x["m"])
    for m in [play] + others:
        k = kids(m)
        if not k[0] or not k[1] or k[0][0] != "t" or k[1][0] != "t":
            return None

    def box(x, a_, b_):
        return dict(m=x["m"], r=x["r"], a=a_, b=b_, final=x.get("p") == 1)

    out = {
        play["m"]: box(play, ("s", 4), ("s", 5)),
        others[0]["m"]: box(others[0], ("s", 2), ("s", 7)),
        others[1]["m"]: box(others[1], ("s", 3), ("s", 6)),
        pair_m["m"]: box(pair_m, ("w", pk[0][1]), ("w", pk[1][1])),
        final["m"]: box(final, ("w", a[1]), ("w", b[1])),
    }
    if bk[0][0] == "t":
        out[bye_m["m"]] = box(bye_m, ("s", 1), ("w", play["m"]))
    else:
        out[bye_m["m"]] = box(bye_m, ("w", play["m"]), ("s", 1))
    return out


def bracket(league_id, order, nplay):
    """Sleeper's winners bracket as seed-based matches on the path to the title.
    order = current standings (roster ids, best first; Sleeper fills its bracket from the same standings).
    Returns (matches sorted by round: dict(m, r, a, b, final) with a side = ("s", seed) or ("w", match), number of byes)."""
    B = get("/v1/league/%s/winners_bracket" % league_id) or []
    seed = {r: i + 1 for i, r in enumerate(order)}
    by = {x["m"]: x for x in B}
    fin = [x for x in B if x.get("p") == 1]

    def side(x, n):
        s = _slot(x, n)
        if not s:
            return None
        if s[0] == "w":
            return s
        return ("s", seed[s[1]]) if s[1] in seed else None
    out, need = {}, [fin[0]["m"]] if fin else []
    while need:
        m = need.pop()
        x = by[m]
        a, b = side(x, 1), side(x, 2)
        if not a or not b:
            out = None
            break
        out[m] = dict(m=m, r=x["r"], a=a, b=b, final=x.get("p") == 1)
        need += [s[1] for s in (a, b) if s[0] == "w"]
    seeds = sorted(s[1] for x in (out or {}).values() for s in (x["a"], x["b"]) if s[0] == "s")
    if not out or seeds != list(range(1, nplay + 1)):
        chart = seven_team_chart(B) if nplay == 7 else None
        if chart:
            S.log("winners bracket is behind the standings: using the 7-team seed chart")
            out = chart
        elif nplay == 6:
            S.log("winners bracket not filled in yet: using the standard 6-team bracket")
            out = {1: dict(m=1, r=1, a=("s", 4), b=("s", 5), final=False), 2: dict(m=2, r=1, a=("s", 3), b=("s", 6), final=False),
                   3: dict(m=3, r=2, a=("s", 1), b=("w", 1), final=False), 4: dict(m=4, r=2, a=("s", 2), b=("w", 2), final=False),
                   5: dict(m=5, r=3, a=("w", 3), b=("w", 4), final=True)}
        else:
            raise SystemExit("could not read the winners bracket from Sleeper")
    ms = sorted(out.values(), key=lambda x: (x["r"], x["m"]))
    r1 = {s[1] for x in ms if x["r"] == 1 for s in (x["a"], x["b"]) if s[0] == "s"}
    return ms, nplay - len(r1)


def history_last(last, reg_end):
    """Last completed week that still had a regular-season week ahead of it.

    Week reg_end is the last regular-season week. The week after it is the playoff
    bracket, not a full slate, so the odds history stops one week earlier.
    In-season callers pass last < reg_end, and this returns last unchanged.
    """
    return min(int(last), int(reg_end) - 1)


def full_slate(matchups, n_teams):
    """True when matchups pair every team once. A playoff week does not."""
    need = int(n_teams) // 2
    if need <= 0:
        return False
    by = {}
    for m in matchups or []:
        if m.get("matchup_id") is None or m.get("roster_id") is None:
            continue
        by.setdefault(m["matchup_id"], []).append(m["roster_id"])
    return sum(1 for v in by.values() if len(v) == 2) == need


def regular_season_over(cur, pstart, reg_end, matchups_by_week, n_teams):
    """True when the next week is a playoff week, or no regular-season slate remains.

    cur is the week after the last completed one. This does not look up a week that
    is not already in matchups_by_week, so week 15 is not a KeyError when the regular
    season ended at week 14 and only weeks 1-14 were loaded. When this is false,
    main() runs the in-season model unchanged.
    """
    cur, pstart, reg_end = int(cur), int(pstart), int(reg_end)
    if cur >= pstart or cur > reg_end:
        return True
    # Earlier than the last regular-season week, keep the in-season model even
    # if a future week has not been posted yet. An empty week 1 is not a finished season.
    if cur < reg_end:
        return False
    if cur not in matchups_by_week:
        return False
    return not full_slate(matchups_by_week[cur], n_teams)


def _final_game(raw):
    """(winner, loser) roster ids if the winners-bracket final has been played.

    Sleeper leaves w empty until that game ends. None means the title is not known.
    """
    fins = [x for x in raw or [] if x.get("p") == 1]
    if len(fins) != 1:
        return None
    g = fins[0]
    if g.get("w") in (None, ""):
        return None
    try:
        winner = int(g["w"])
    except (TypeError, ValueError):
        return None
    loser = None
    if g.get("l") not in (None, ""):
        try:
            loser = int(g["l"])
        except (TypeError, ValueError):
            loser = None
    return winner, loser


def bracket_champion(raw):
    """Roster id that won the final, or None if that game has no winner."""
    game = _final_game(raw)
    return None if game is None else game[0]


def bracket_finalists(raw):
    """(winner, loser) of the final, or None if it has not been played."""
    return _final_game(raw)


def allplay_rate(ppg, sd, rids):
    """Chance each team's completed-week average beats a random opponent's.

    Same normal comparison the in-season model uses for a future week, applied to
    points already scored. sd is the observed week-to-week spread. A zero spread
    makes a higher average a sure win and an equal average 50/50.
    """
    rids = list(rids)
    others = len(rids) - 1
    out = {}
    for r in rids:
        if others <= 0:
            out[r] = 0.0
            continue
        total = 0.0
        for o in rids:
            if o == r:
                continue
            diff = ppg[r] - ppg[o]
            if sd <= 0:
                total += 1.0 if diff > 0 else 0.5 if diff == 0 else 0.0
            else:
                total += phi(diff / (sd * math.sqrt(2)))
        out[r] = 100.0 * total / others
    return out


def final_power_rows(team, rec, ppg, sd, clin, champ, finalists, nplay, reg_end):
    """Rows after the regular season, from the weeks that were played.

    Rank is points per game over those weeks. The in-season blend of projected
    playoff odds, first place, and title is not applied: there is no remaining
    regular-season week to simulate.

    playoff, bye, and first are 100 or 0 from clin (playoff_clinch with no games
    left). title is 100 or 0 when champ won the winners bracket. A team still
    alive for the title, with no champion yet, gets title None rather than a
    made-up percent. An eliminated team's title is 0. The championship-game
    rate (final) is 100 or 0 only when finalists is known, otherwise None.

    left is empty and sos is None. There is no remaining schedule, so those are
    omitted rather than filled with a zero that would look like a strength.
    """
    rids = list(team)
    ap = allplay_rate(ppg, sd, rids)
    n = len(rids)
    rows = []
    for r in rids:
        t, R = team[r], rec[r]
        made = bool(clin[r]["clinch"])
        seed = clin[r]["best_rank"]
        if champ is not None:
            title = 100.0 if r == champ else 0.0
        elif clin[r]["elim"]:
            title = 0.0
        else:
            title = None
        reached = (100.0 if r in finalists else 0.0) if finalists else None
        seeds = [0.0] * nplay
        if made and seed:
            seeds[seed - 1] = 100.0
        finish = [0.0] * n
        if seed:
            finish[seed - 1] = 100.0
        rows.append(dict(
            rid=r, name=t["name"], user=t["user"],
            w=R["w"], l=R["l"], t=R["t"], pf=round(R["pf"], 1), pa=round(R["pa"], 1),
            ppg=round(ppg[r], 1), proj=None, strength=round(ppg[r], 1), ap=round(ap[r], 1),
            pwins=round(R["w"] + 0.5 * R["t"], 2), games=reg_end,
            playoff=100.0 if made else 0.0, first=100.0 if seed == 1 else 0.0,
            bye=100.0 if clin[r]["bye_clinch"] else 0.0,
            clinch=made, elim=bool(clin[r]["elim"]),
            bye_clinch=bool(clin[r]["bye_clinch"]), bye_elim=bool(clin[r]["bye_elim"]),
            scenario="", bye_scenario="", out_if=clin[r]["out_if"],
            summary="Clinched" if made else ("Eliminated" if clin[r]["elim"] else ""),
            detail=[], sections=[], root_for=[],
            best_rank=seed, worst_rank=clin[r]["worst_rank"], final=reached,
            po_neutral=100.0 if made else 0.0, first_neutral=100.0 if seed == 1 else 0.0,
            title=title, seeds=seeds, finish=finish, avgfin=float(seed) if seed else None,
            wk=None, left=[], sos=None, opp_w=None, opp_l=None, inj_cost=0.0, inj_sd=0.0,
        ))
    rows.sort(key=lambda x: (-ppg[x["rid"]], -ap[x["rid"]], x["rid"]))
    for i, x in enumerate(rows):
        x["rank"] = i + 1
        x["str_rank"] = i + 1
        x["power"] = x["ap"]
        x["sos_rank"] = None
    return rows


def postseason_outlook(season, key, played, week, pstart, end, slots, fpts, team, rids, P, sched, LT, sd, lg_ppg, live_week):
    """Team means for playoff weeks, using only weeks through `played`.

    live_week, when set, is the in-progress playoff week: finished and in-game
    starters keep real points, and only the rest is projected. A reconstruction
    of an earlier point leaves live_week empty so later scores are not used.
    """
    done, live, left = game_states(sched, season, live_week) if live_week else (set(), set(), {})
    proj = {w: {e["player_id"]: e for e in S.sleeper_projections(season, w, "regular") if e.get("player_id")}
            for w in range(week, end + 1)}
    pg = {}
    for w in range(1, played + 1):
        for e in S.sleeper_stats(season, w, "regular"):
            st_ = e.get("stats") or {}
            if e.get("player_id") and st_.get("gp"):
                t = pg.setdefault(e["player_id"], [0, 0.0])
                t[0] += 1
                t[1] += fpts(st_)

    def ppts(pid, w):
        e = proj[w].get(pid)
        if not e:
            return 0.0
        lt = LT.get(pid)
        if lt and (lt["back"] == "season" or w < lt["back"]["week"]):
            return 0.0
        if live_week and w == live_week and PC.ruled_out(pid, (P.get(pid) or {}).get("injury_status"), key):
            return 0.0
        return max(0.0, fpts(e.get("stats") or {}))

    def val(pid, w):
        b = ppts(pid, w)
        if b <= 0:
            return 0.0
        g = pg.get(pid)
        wt = blend_w(g[0]) if g else 0.0
        return wt * max(0.0, g[1] / g[0]) + (1 - wt) * b if wt else b

    def pos(pid):
        return (P.get(pid) or {}).get("position") or ""

    raw = {w: {} for w in range(week, end + 1)}
    live_out = None
    future = [w for w in range(week, end + 1) if w != live_week]
    cw = {w: {r: [c for c in ((val(p, w), pos(p), p) for p in team[r]["players"]) if c[0] > 0] for r in rids} for w in future}
    rost = {p for r in rids for p in team[r]["players"]}
    fa = {w: INJ.fa_floor([(val(p, w), pos(p), p) for p in proj[w]], rost) for w in future} if future else {}
    PT, vw = None, 0.0
    if future:
        E, PT, vw = inj_model(slots, cw, future, fa, rids, 20261215 + week)
        for r in rids:
            for w in future:
                raw[w][r] = E[w][r]
    if live_week:
        rows = get("/v1/league/%s/matchups/%s" % (LG.BY_KEY[key]["id"], live_week))
        live_out = live_week_outlook(slots, rows, team, rids, P, proj[live_week], fpts, LT, key, live_week, done, live, left, pg)
        live_out["week"] = live_week
        live_out["rows"] = rows
        for r in rids:
            raw[live_week][r] = live_out["mu"][r]
    scale_w = future or [week]
    k = lg_ppg / (sum(raw[w][r] for w in scale_w for r in rids) / (len(scale_w) * len(rids)))
    mu = {w: {r: k * raw[w][r] for r in rids} for w in range(week, end + 1)}
    B = beta_t(played)
    for w in future:
        lw = sum(mu[w].values()) / len(rids)
        for r in rids:
            mu[w][r] = lw + B * (mu[w][r] - lw)
    if live_week:
        raw_str = {r: mu[future[0]][r] for r in rids} if future else {r: raw[live_week][r] for r in rids}
        lg_f = sum(raw_str.values()) / len(rids)
        for r in rids:
            rs = k * live_out["rem"][r] * ((lg_f + B * (raw_str[r] - lg_f)) / raw_str[r] if raw_str[r] else 1.0)
            live_out["rem"][r] = rs
            live_out["mu"][r] = live_out["locked"][r] + rs
            live_out["frac"][r] = rs / live_out["mu"][r] if live_out["mu"][r] else 1.0
            mu[live_week][r] = live_out["mu"][r]
    sd_e = math.sqrt(max(sd ** 2 - k * k * vw, 1e-6))
    return dict(mu=mu, inj=PT, k=k, sd=sd_e, live=live_out, beta=B)


def playoff_weeks_done(pstart, end, matchups_of, sched, season, P):
    """Last playoff week that is already decided, or pstart-1 if none are."""
    last = pstart - 1
    team_of = S.team_lookup([], P)
    for w in range(pstart, end + 1):
        scores = S.sleeper_scores(season, w)
        try:
            rows = matchups_of(w)
        except Exception:  # noqa: BLE001
            break
        if S.week_decided(sched, w, scores, rows, team_of):
            last = w
            continue
        break
    return last


def finish_regular_season(lg, league_id, key, out, L, season, played, cur, pstart, reg_end, nplay, slots, fpts, Sc, team, rids, rec, recs, ppg, sd, M, pairs, sched, P, sims):
    """Write the postseason snapshot.

    The in-season writer in main() is not used here. That writer indexes the next
    week's regular-season matchups and simulates every regular-season week still
    on the schedule. Both are gone once the regular season is over, and it stays
    in main() for weeks that are still in season.
    """
    order = sorted(rids, key=lambda r: (-(rec[r]["w"] + 0.5 * rec[r]["t"]), -rec[r]["pf"], -rec[r].get("pa", 0.0)))
    BR, nbye = bracket(league_id, order, nplay)
    end = pstart + max(x["r"] for x in BR) - 1
    raw = get("/v1/league/%s/winners_bracket" % league_id) or []
    raw_consol = get("/v1/league/%s/losers_bracket" % league_id) or []
    consol_mode = consolation_mode(raw_consol)
    CB = consolation_chart(raw_consol, order, nplay)
    champ = bracket_champion(raw)
    clin = playoff_clinch(rec, rids, [], nplay, nbye, 0)
    rows = final_power_rows(team, rec, ppg, sd, clin, champ, bracket_finalists(raw), nplay, reg_end)
    seeds = order[:nplay]
    field = set(seeds)

    drafts = get("/v1/league/%s/drafts" % league_id)
    picks = get("/v1/draft/%s/picks" % drafts[0]["draft_id"])
    sproj = DP.season_projections(season)
    adp = LG.adp_key(Sc)
    post_dev, pre_dev, keep = DP.values(sproj, picks, slots, fpts, lineup, adp, len(rids))
    PV = DP.player_values(sproj, fpts, adp)
    dc = DP.rosters(PV, picks)
    allw = list(range(1, reg_end + 1))
    E0, PT0, vw0 = inj_model(slots, {w: dc for w in allw}, allw, INJ.fa_floor([(q["v"], q["pos"], pid) for pid, q in PV.items()], {p["player_id"] for p in picks}), rids, 999)
    e0 = {r: sum(E0[w][r] for w in allw) / len(allw) for r in rids}
    m0 = sum(e0.values()) / len(rids)
    inj_dev = {r: e0[r] - m0 for r in rids}
    for x in rows:
        x["keepers"] = keep.get(x["rid"], [])
        x["draft_dev"], x["keeper_dev"], x["draft_inj_dev"] = round(post_dev[x["rid"]], 1), round(pre_dev[x["rid"]], 1), round(inj_dev[x["rid"]], 1)
        # No regular-season week remains, so there is no future injury cost.
        x["inj_cost"], x["inj_sd"] = 0.0, 0.0
    LT = PC.long_term(key)
    hist = []
    # Odds through the last week that still had a regular-season game ahead.
    # Week `played` itself is appended below as the actual field, not a simulation.
    hist_through = history_last(played, reg_end)
    if not os.environ.get("FH_POWER_NO_HISTORY") and hist_through >= 0:
        hist = history(season, hist_through, reg_end, nplay, slots, fpts, rids, M, pairs, sched, LT, P, sd, sims, (inj_dev, pre_dev, PT0, vw0), nbye,
                       bracket=BR, pstart=pstart, end=end, consol=CB, mode=consol_mode)
    by_r = {x["rid"]: x for x in rows}
    lg_ppg = sum(ppg.values()) / len(rids)
    matchups_of = lambda w: get("/v1/league/%s/matchups/%s" % (league_id, w))
    play_M = {w: matchups_of(w) for w in range(pstart, end + 1)}
    done_play = playoff_weeks_done(pstart, end, matchups_of, sched, season, P)
    live_week = None if done_play >= end or champ is not None else done_play + 1
    TK = tau_k(played, sd) if sd > 0 else (TAU0 if TAU0 > 0 else 0.0)

    consol_seeds = order[nplay:]

    def point_rates(through_reg, through_play, live_w, seed):
        """Championship, reach-the-final, and last-place percents using results through the given weeks."""
        look = None
        if champ is not None and through_play >= end:
            title = {r: 100.0 if r == champ else 0.0 for r in rids}
            finalists = bracket_finalists(raw)
            reach = {r: 100.0 if finalists and r in finalists else 0.0 for r in rids}
        else:
            decided = decided_bracket_games(raw, play_M, pstart, sched, season, P, through_play, current_week=live_w)
            lost = set()
            for mid, winner in decided.items():
                game = next((x for x in title_path(raw) if x["m"] == mid), None)
                sides = match_sides(game, decided) if game else None
                if sides:
                    lost.add(sides[0] if winner == sides[1] else sides[1])
            alive = {r for r in field if r not in lost}
            if champ is not None:
                title = {r: 100.0 if r == champ else 0.0 for r in rids}
                finalists = bracket_finalists(raw)
                reach = {r: 100.0 if finalists and r in finalists else 0.0 for r in rids}
            else:
                look = postseason_outlook(season, key, through_reg if through_play < pstart else max(through_reg, through_play),
                                          live_w or (through_play + 1), pstart, end, slots, fpts, team, rids, P, sched, LT, sd, lg_ppg, live_w)
                rates = bracket_rates_known(BR, raw, seeds, look["mu"], pstart, sims, seed, look["inj"], look["k"], look["sd"], TK,
                                            live=look["live"], decided=decided)
                title = fill_title(rids, rates["title"], alive)
                reach = fill_title(rids, rates["reach"], set(rids))
                # A team already out of the winners bracket cannot still reach the final,
                # unless it is already one of the two finalists.
                final_game = next((x for x in raw if x.get("p") == 1), None)
                final_sides = match_sides(final_game, decided) if final_game else None
                for r in rids:
                    if r not in field:
                        reach[r] = 0.0
                    elif r in lost and not (final_sides and r in final_sides):
                        reach[r] = 0.0
                    elif final_sides and r in final_sides:
                        reach[r] = 100.0
        last = {r: 0.0 for r in rids}
        if CB and consol_seeds:
            decided_c = decided_consolation_games(raw_consol, play_M, pstart, sched, season, P, through_play, current_week=live_w)
            won_c, lost_c, ready = {}, {}, True
            for x in sorted(raw_consol, key=lambda g: (g.get("r") or 0, g.get("m") or 0)):
                if x["m"] not in decided_c:
                    ready = False
                    break
                sides = consolation_sides(x, won_c, lost_c)
                if not sides:
                    ready = False
                    break
                won_c[x["m"]] = decided_c[x["m"]]
                lost_c[x["m"]] = sides[0] if decided_c[x["m"]] == sides[1] else sides[1]
            if ready and len(decided_c) == len(raw_consol):
                last_r = last_place_team(CB, won_c, lost_c, consol_seeds, nplay, len(rids), consol_mode)
                if last_r is not None:
                    last[last_r] = 100.0
            else:
                if look is None:
                    look = postseason_outlook(season, key, through_reg if through_play < pstart else max(through_reg, through_play),
                                              live_w or (through_play + 1), pstart, end, slots, fpts, team, rids, P, sched, LT, sd, lg_ppg, live_w)
                field_last = last_odds_known(CB, raw_consol, consol_seeds, look["mu"], pstart, sims, seed + 17, look["inj"], look["k"], look["sd"], TK,
                                             nplay, len(rids), consol_mode, live=look["live"], decided=decided_c)
                last = fill_last(rids, field_last)
        return title, reach, last

    # After the last regular-season week the field is known. Title odds use the
    # playoff projections, not any score from the playoff week that followed.
    if champ is not None:
        title_after_reg = {r: 100.0 if r == champ else 0.0 for r in rids}
        finalists = bracket_finalists(raw)
        reach_after_reg = {r: 100.0 if finalists and r in finalists else 0.0 for r in rids}
        _, _, last_after_reg = point_rates(played, pstart - 1, None, 1500)
    else:
        title_after_reg, reach_after_reg, last_after_reg = point_rates(played, pstart - 1, None, 1500)
    hist.append(dict(week=played, live=False, final=True,
                     po={r: by_r[r]["playoff"] for r in rids}, bye={r: by_r[r]["bye"] for r in rids},
                     title=title_after_reg, reach=reach_after_reg, last=last_after_reg))
    latest_title, latest_reach, latest_last = title_after_reg, reach_after_reg, last_after_reg
    latest_live = None
    for w in range(pstart, done_play + 1):
        latest_title, latest_reach, latest_last = point_rates(played, w, None, 1600 + w)
        hist.append(dict(week=w, live=False,
                         po={r: by_r[r]["playoff"] for r in rids}, bye={r: by_r[r]["bye"] for r in rids},
                         title=latest_title, reach=latest_reach, last=latest_last))
    if live_week and live_week <= end and champ is None:
        latest_title, latest_reach, latest_last = point_rates(played, live_week - 1, live_week, 1700 + live_week)
        latest_live = live_week
        hist.append(dict(week=live_week, live=True,
                         po={r: by_r[r]["playoff"] for r in rids}, bye={r: by_r[r]["bye"] for r in rids},
                         title=latest_title, reach=latest_reach, last=latest_last))
    lost_now = bracket_losers(raw)
    alive_now = title_alive(rids, field, raw)
    if live_week:
        decided_now = decided_bracket_games(raw, play_M, pstart, sched, season, P, live_week - 1, current_week=live_week)
        for mid, winner in decided_now.items():
            game = next((x for x in title_path(raw) if x["m"] == mid), None)
            sides = match_sides(game, decided_now) if game else None
            if sides:
                lost_now.add(sides[0] if winner == sides[1] else sides[1])
        alive_now = {r for r in field if r not in lost_now}
        if champ is not None:
            alive_now = {champ}
    for x in rows:
        x["title"] = latest_title[x["rid"]]
        x["reach"] = latest_reach[x["rid"]]
        x["last"] = latest_last[x["rid"]]
        x["title_elim"] = x["rid"] not in alive_now
    if latest_live:
        look_now = postseason_outlook(season, key, max(played, done_play), latest_live, pstart, end, slots, fpts, team, rids, P, sched, LT, sd, lg_ppg, latest_live)
        for x in rows:
            x["wk"] = dict(locked=round(look_now["live"]["locked"][x["rid"]], 1), mu=round(look_now["live"]["mu"][x["rid"]], 1))
    now = datetime.datetime.now(datetime.timezone.utc)

    def sdesc(x):
        return "seed %d" % x[1] if x[0] == "s" else "W%d" % x[1]
    B = beta_t(played)
    TK = tau_k(played, sd) if sd > 0 else (TAU0 if TAU0 > 0 else 0.0)
    data = dict(key=key, title=lg["name"], league=L["name"], nteams=len(rids), nbye=nbye, scoring=LG.adp_key(Sc).replace("adp_", ""),
                final=True,
                last_place=len(rids), last_rule=last_place_rule(len(rids), nplay, consol_mode), consol_mode=consol_mode,
                bracket=[dict(r=x["r"], m=x["m"], a=sdesc(x["a"]), b=sdesc(x["b"]), final=x["final"]) for x in BR],
                cal=dict(source=CAL["source"], n=CAL["n"], seasons=CAL["seasons"], beta_c=BETA_C, pre_slope=PRE_SLOPE, sig_draft=SIG_DRAFT, v_inj=V_INJ),
                keepers_n=sum(len(v) for v in keep.values()),
                hist=hist, recs=recs, season=season, asof=now.strftime("%Y-%m-%dT%H:%M:%SZ"), last=played, cur=cur, reg_end=reg_end, pstart=pstart, end=end,
                finished_games=[],
                sims=sims, sd=round(sd, 1), k=None, g0=G0, w_now=round(blend_w(played), 2), tau0=TAU0, tau_now=round(TK, 1), tau_pre=round(tau_pre(), 1), beta0=BETA0, sd_noise=round(sd, 1), npath=NPATH, inj_hazard=INJ.HAZARD, beta_now=round(B, 2), draft_type=drafts[0].get("type"), pw=PW, nplay=nplay,
                locked_games=[],
                stake=None,
                teams=rows)
    with open(out, "w") as f:
        f.write("/* Static snapshot generated by tools/power.py. The daily update and the rankings workflow both rewrite it. */\n")
        f.write("window.POWER=window.POWER||{};\nwindow.POWER[%s]=" % json.dumps(key) + json.dumps(data, separators=(",", ":"), ensure_ascii=False) + ";\n")
    S.log("wrote %s (regular season complete after week %d; playoff odds are the final standings, title %s)" % (
        out, played, "decided" if champ is not None else "simulated from the winners bracket"))
    S.log("clinch: %s | out: %s | bye: %s" % (
        ", ".join(x["name"] for x in rows if x["clinch"]) or "none",
        ", ".join(x["name"] for x in rows if x["elim"]) or "none",
        ", ".join(x["name"] for x in rows if x["bye_clinch"]) or "none"))


def main(lg, sims=10000):
    LEAGUE, KEY = lg["id"], lg["key"]
    OUT = PC.out_path(KEY, "power")
    set_cal(KEY)
    L = get("/v1/league/%s" % LEAGUE)
    season, st = L["season"], L["settings"]
    last = int(st.get("last_scored_leg") or 0)
    pstart = int(st.get("playoff_week_start") or 15)
    reg_end = pstart - 1
    # last_scored_leg is the default. A later week counts once the games (or every
    # starter) are actually done, whether or not /state/nfl has moved.
    P = S.sleeper_players(CACHE)
    def matchups_of(w):
        return get("/v1/league/%s/matchups/%s" % (LEAGUE, w))
    last, sched = S.completed_leg(str(season), last, reg_end, matchups_of, P)
    cur = last + 1
    nplay = int(st.get("playoff_teams") or 6)
    if st.get("playoff_round_type") not in (0, None):
        raise SystemExit("bracket model assumes one week per playoff round")
    Sc = L["scoring_settings"]
    slots = [x for x in L["roster_positions"] if x not in ("BN", "IR", "TAXI")]

    def fpts(s):
        return sum(Sc[k] * v for k, v in s.items() if k in Sc and Sc[k] and isinstance(v, (int, float)))

    users = {u["user_id"]: u for u in get("/v1/league/%s/users" % LEAGUE)}
    rosters = get("/v1/league/%s/rosters" % LEAGUE)
    team = {}
    for r in rosters:
        u = users.get(r["owner_id"]) or {}
        team[r["roster_id"]] = dict(rid=r["roster_id"], user=u.get("display_name") or "Team %s" % r["roster_id"],
                                    name=((u.get("metadata") or {}).get("team_name") or u.get("display_name") or "Team %s" % r["roster_id"]).strip(),
                                    players=sorted(set((r.get("players") or []) + (r.get("reserve") or []))))
    rids = sorted(team)
    M = {w: get("/v1/league/%s/matchups/%s" % (LEAGUE, w)) for w in range(1, reg_end + 1)}

    def pairs(w):
        by = {}
        for m in M[w]:
            if m.get("matchup_id") is not None:
                by.setdefault(m["matchup_id"], []).append(m["roster_id"])
        out = [tuple(v) for v in by.values() if len(v) == 2]
        if len(out) != len(rids) // 2:
            raise SystemExit("week %d schedule is incomplete" % w)
        return out

    # ---------------- season so far
    # Cap at the last regular-season week. last_scored_leg can sit on a playoff
    # week, and M is only loaded through reg_end. While last <= reg_end this is last.
    played = min(last, reg_end)
    rec = {r: dict(w=0, l=0, t=0, pf=0.0, pa=0.0, scores=[]) for r in rids}
    recs = {}
    for w in range(1, played + 1):
        pts = {m["roster_id"]: m.get("points") or 0.0 for m in M[w]}
        for a, b in pairs(w):
            for x, y in ((a, b), (b, a)):
                rec[x]["pf"] += pts[x]; rec[x]["pa"] += pts[y]; rec[x]["scores"].append(pts[x])
                rec[x]["w" if pts[x] > pts[y] else "l" if pts[x] < pts[y] else "t"] += 1
        for r in rids:   # record after each completed week (chart labels / hover; same counts as tools/records.py)
            recs.setdefault(str(r), []).append([rec[r]["w"], rec[r]["l"], rec[r]["t"]])
    ppg = {r: rec[r]["pf"] / played for r in rids}
    lg_ppg = sum(ppg.values()) / len(rids)
    res = [s - ppg[r] for r in rids for s in rec[r]["scores"]]
    sd = math.sqrt(sum(x * x for x in res) / (len(res) - len(rids)))
    if regular_season_over(cur, pstart, reg_end, M, len(rids)):
        # The block below indexes M[cur] and simulates every regular-season week
        # still on the schedule. Week cur is the playoff week once the regular
        # season is over, and that lookup is the KeyError. This return leaves
        # that block in place for an in-season week.
        finish_regular_season(lg, LEAGUE, KEY, OUT, L, season, played, cur, pstart, reg_end, nplay, slots, fpts, Sc, team, rids, rec, recs, ppg, sd, M, pairs, sched, P, sims)
        return
    # Open week: a head-to-head whose starters are all done is already a result.
    # Points-per-game and the scoring spread above stay on fully completed weeks.
    finished = []
    if cur <= reg_end:
        team_of = S.team_lookup([], P)
        cur_scores = S.sleeper_scores(season, cur)
        pts = {m["roster_id"]: float(m.get("points") or 0.0) for m in M[cur]}
        for a, b in S.finished_matchups(M[cur], team_of, cur, sched, cur_scores):
            fold_result(rec, a, b, pts)
            finished.append((a, b))
    order_now = sorted(rids, key=lambda r: (-(rec[r]["w"] + .5 * rec[r]["t"]), -rec[r]["pf"]))
    BR, nbye = bracket(LEAGUE, order_now, nplay)
    raw_consol = get("/v1/league/%s/losers_bracket" % LEAGUE) or []
    consol_mode = consolation_mode(raw_consol)
    CB = consolation_chart(raw_consol, order_now, nplay)
    end = pstart + max(x["r"] for x in BR) - 1

    # ---------------- projections (current rosters, injuries applied)
    done = {(g["week"], tm) for g in sched if g.get("status") == "complete" for tm in (g["home"], g["away"])}
    # Sleeper marks a running game "in_game" (not "in_progress"); the scores feed adds the game clock
    live = {(g["week"], tm) for g in sched if g.get("status") in ("in_game", "in_progress") for tm in (g["home"], g["away"])}
    left = {}   # (week, team) -> share of the game still to play, for games under way
    sw = S.sleeper_state()
    live_wk = str(sw.get("season")) == str(season) and sw.get("season_type") == "regular" and int(sw.get("week") or 0) == cur
    if live_wk:
        for g in S.sleeper_scores(season, cur):
            md = g.get("metadata") or {}
            tms = [md.get("home_team"), md.get("away_team")]
            if g.get("status") == "complete" or md.get("is_over"):
                done |= {(cur, t) for t in tms if t}; live -= {(cur, t) for t in tms}
            elif g.get("status") in ("in_game", "in_progress") or md.get("is_in_progress"):
                live |= {(cur, t) for t in tms if t}
                left.update({(cur, t): game_left(md) for t in tms if t})
    for x in live:
        left.setdefault(x, 0.5)   # running game with no clock in the feed: assume half is left
    LT = PC.long_term(KEY)
    proj = {}
    for w in range(cur, end + 1):
        proj[w] = {e["player_id"]: e for e in S.sleeper_projections(season, w, "regular") if e.get("player_id")}

    def ppts(pid, w):
        e = proj[w].get(pid)
        if not e:
            return 0.0
        lt = LT.get(pid)
        if lt and (lt["back"] == "season" or w < lt["back"]["week"]):
            return 0.0
        if w == cur and PC.ruled_out(pid, (P.get(pid) or {}).get("injury_status"), KEY):
            return 0.0
        return max(0.0, fpts(e.get("stats") or {}))

    # 2026 points per game played, per player (league scoring)
    pg = {}
    for w in range(1, last + 1):
        for e in S.sleeper_stats(season, w, "regular"):
            st_ = e.get("stats") or {}
            if e.get("player_id") and st_.get("gp"):
                t = pg.setdefault(e["player_id"], [0, 0.0]); t[0] += 1; t[1] += fpts(st_)

    def val(pid, w):
        b = ppts(pid, w)
        if b <= 0:          # no projection (bye / Sleeper has him out), LONG_TERM out, or ruled out this week
            return 0.0
        g = pg.get(pid)
        wt = blend_w(g[0]) if g else 0.0
        return wt * max(0.0, g[1] / g[0]) + (1 - wt) * b if wt else b

    def pos(pid):
        return (P.get(pid) or {}).get("position") or ""

    def nfl(pid, w):
        e = proj[w].get(pid) or {}
        return e.get("team") or (P.get(pid) or {}).get("team")

    raw = {w: {} for w in range(cur, end + 1)}
    locked, rem = {}, {}
    mcur = {m["roster_id"]: m for m in M[cur]}
    allf = list(range(cur + 1, end + 1))
    cw = {w: {r: [c for c in ((val(p, w), pos(p), p) for p in team[r]["players"]) if c[0] > 0] for r in rids} for w in allf}
    rost = {p for r in rids for p in team[r]["players"]}
    fa = {w: INJ.fa_floor([(val(p, w), pos(p), p) for p in proj[w]], rost) for w in allf}
    healthy = {w: {r: lineup(slots, cw[w][r])[0] for r in rids} for w in allf}
    E, PT, vw = inj_model(slots, cw, allf, fa, rids, 20261102)
    for r in rids:
        for w in allf:
            raw[w][r] = E[w][r]
        # this week: lock starters whose game is final (or live), refill the rest from players yet to play
        m = mcur[r]
        sp = dict(zip(m.get("starters") or [], m.get("starters_points") or []))
        sp.update({p: v for p, v in (m.get("players_points") or {}).items() if v is not None})
        lk, free, lv = 0.0, list(slots), 0.0
        for i, pid in enumerate(m.get("starters") or []):
            g = (cur, nfl(pid, cur))
            if pid and pid != "0" and (g in done or g in live):
                lk += sp.get(pid) or 0.0          # points so far (final once his game is over)
                if g in live and g not in done:   # game under way: the rest of his projection, scaled by time left
                    lv += val(pid, cur) * left.get(g, 0.5)
                free.remove(slots[i])
        avail = [(val(p, cur), pos(p), p) for p in team[r]["players"]
                 if (cur, nfl(p, cur)) not in done and (cur, nfl(p, cur)) not in live]
        locked[r] = lk
        rem[r] = lineup(free, avail)[0] + lv
        raw[cur][r] = lk + rem[r]
    fut = [w for w in range(cur + 1, reg_end + 1)]
    # The last regular-season week has no week after it. Scale off the playoff
    # projections (still full lineups) and treat this week as the strength week.
    scale_w = fut or allf or [cur]
    proj_w = fut or [cur]
    k = lg_ppg / (sum(raw[w][r] for w in scale_w for r in rids) / (len(scale_w) * len(rids)))
    mu = {w: {} for w in range(cur, end + 1)}
    for w in range(cur, end + 1):
        for r in rids:
            mu[w][r] = k * raw[w][r]
    # Bayesian shrink of each team's edge (see BETA0 / beta_t): future weeks toward that week's league mean
    B = beta_t(last)
    raw_str = {r: sum(mu[w][r] for w in fut) / len(fut) for r in rids} if fut else {r: mu[cur][r] for r in rids}
    for w in range(cur + 1, end + 1):
        lw = sum(mu[w].values()) / len(rids)
        for r in rids:
            mu[w][r] = lw + B * (mu[w][r] - lw)
    lg_f = sum(raw_str.values()) / len(rids)
    frac = {}
    for r in rids:  # in-progress week: real points already banked, less noise left; the rest shrunk like the team's future weeks
        rs = k * rem[r] * ((lg_f + B * (raw_str[r] - lg_f)) / raw_str[r] if raw_str[r] else 1.0)
        mu[cur][r] = locked[r] + rs
        frac[r] = rs / mu[cur][r] if mu[cur][r] else 1.0
    if fut:
        strength = {r: sum(mu[w][r] for w in fut) / len(fut) for r in rids}
        inj_cost = {r: k * sum(healthy[w][r] - E[w][r] for w in fut) / len(fut) for r in rids}
        inj_sd = {r: k * math.sqrt(INJ.path_var(PT[r], fut)[1]) for r in rids}
        ap = {r: 100 * sum(phi((mu[w][r] - mu[w][o]) / (sd * math.sqrt(2))) for w in fut for o in rids if o != r) / (len(fut) * (len(rids) - 1)) for r in rids}
    else:
        strength = {r: mu[cur][r] for r in rids}
        inj_cost = {r: 0.0 for r in rids}
        inj_sd = {r: 0.0 for r in rids}
        ap = {r: 100 * sum(phi((strength[r] - strength[o]) / (sd * math.sqrt(2))) for o in rids if o != r) / (len(rids) - 1) for r in rids}
    sd_e = math.sqrt(sd ** 2 - k * k * vw)   # weekly noise left once injuries are simulated explicitly

    # ---------------- schedule left (a finished head-to-head is already in the record)
    PR = {w: pairs(w) for w in range(cur, reg_end + 1)}
    if cur in PR and finished:
        PR[cur] = drop_pairs(PR[cur], finished)
    sched_left = {r: [] for r in rids}
    for w, pairs_w in PR.items():
        for a, b in pairs_w:
            sched_left[a].append((w, b)); sched_left[b].append((w, a))

    # ---------------- Monte Carlo
    weeks_left = (reg_end - cur + 1) if cur <= reg_end else 0
    remain = [pair for w in range(cur, reg_end + 1) for pair in PR[w]] if cur <= reg_end else []
    clin = playoff_clinch(rec, rids, remain, nplay, nbye, weeks_left)
    paths = SC.breakdown(rec, rids, remain, nplay, nbye, {r: team[r]["name"] for r in rids}) if weeks_left <= 2 else {r: dict(summary="", detail=[]) for r in rids}
    TK = tau_k(last, sd)

    def simulate(rng, pairfn, n, playoffs, sink=None):
        irng = random.Random(rng.random())   # injury-path picks on their own stream
        seedc = {r: [0] * nplay for r in rids}
        finc = {r: [0] * len(rids) for r in rids}
        title, final, wins_sum = {r: 0 for r in rids}, {r: 0 for r in rids}, {r: 0.0 for r in rids}
        lastc = {r: 0 for r in rids}
        crng = random.Random(20261219)
        for _ in range(n):
            W = {r: rec[r]["w"] + 0.5 * rec[r]["t"] for r in rids}
            F = {r: rec[r]["pf"] for r in rids}
            off = {r: rng.gauss(0, TK) if TK else 0.0 for r in rids}
            ip = {r: PT[r][irng.randrange(len(PT[r]))] for r in rids}
            drawn = {}
            for w in range(cur, reg_end + 1):
                sc = {r: rng.gauss(mu[w][r] + (off[r] + k * ip[r][w] if w > cur else frac[r] * off[r]), sd_e * (math.sqrt(frac[r]) if w == cur else 1)) for r in rids}
                if sink is not None:
                    drawn[w] = sc
                for a, b in pairfn(w):
                    F[a] += sc[a]; F[b] += sc[b]
                    if sc[a] > sc[b]: W[a] += 1
                    elif sc[b] > sc[a]: W[b] += 1
                    else: W[a] += .5; W[b] += .5
            if sink is not None:
                sink.append(drawn)
            order = sorted(rids, key=lambda r: (-W[r], -F[r]))
            for i, r in enumerate(order):
                finc[r][i] += 1; wins_sum[r] += W[r]
                if i < nplay: seedc[r][i] += 1
            if not playoffs:
                continue
            s_ = order[:nplay]

            def g(a, b, w):
                x, y = rng.gauss(mu[w][a] + off[a] + k * ip[a][w], sd_e), rng.gauss(mu[w][b] + off[b] + k * ip[b][w], sd_e)
                return a if x >= y else b
            # Sleeper's winners bracket (fixed, no reseeding), read from the league (see bracket())
            won = {}
            for x in BR:
                a, b = (s_[sd_[1] - 1] if sd_[0] == "s" else won[sd_[1]] for sd_ in (x["a"], x["b"]))
                won[x["m"]] = g(a, b, pstart + x["r"] - 1)
                if x["final"]:
                    final[a] += 1; final[b] += 1
                    title[won[x["m"]]] += 1
            if CB:
                consol = order[nplay:]

                def cg(a, b, w, _m):
                    x, y = crng.gauss(mu[w][a] + off[a] + k * ip[a][w], sd_e), crng.gauss(mu[w][b] + off[b] + k * ip[b][w], sd_e)
                    return a if x >= y else b
                # Consolation scores use their own stream so championship draws stay unchanged.
                cwon, clost = play_consolation(CB, consol, pstart, cg)
                last_r = last_place_team(CB, cwon, clost, consol, nplay, len(rids), consol_mode)
                if last_r is not None:
                    lastc[last_r] += 1
        return seedc, finc, title, final, wins_sum, lastc
    stake_draws = []
    seedc, finc, title, final, wins_sum, lastc = simulate(random.Random(20261031), lambda w: PR[w], sims, True, stake_draws)

    # same model on a neutral schedule (random opponents every remaining week) -> schedule effect
    nrng = random.Random(7)

    def rand_pairs(w):
        o = rids[:]; nrng.shuffle(o)
        return [(o[i], o[i + 1]) for i in range(0, len(o), 2)]
    nseed = simulate(random.Random(20261101), rand_pairs, sims, False)[0]
    rows = []
    for r in rids:
        t, R = team[r], rec[r]
        po = sum(seedc[r]) / sims * 100
        rows.append(dict(rid=r, name=t["name"], user=t["user"], w=R["w"], l=R["l"], t=R["t"], pf=round(R["pf"], 1), pa=round(R["pa"], 1),
                         ppg=round(ppg[r], 1), proj=round(sum(lineup(slots, [(ppts(p, w), pos(p), p) for p in team[r]["players"]])[0] for w in proj_w) / len(proj_w), 1), strength=round(strength[r], 1), ap=round(ap[r], 1),
                         pwins=round(wins_sum[r] / sims, 2), games=reg_end,
                         playoff=round(po, 1), first=round(seedc[r][0] / sims * 100, 1), bye=round(sum(seedc[r][:nbye]) / sims * 100, 1),
                         clinch=clin[r]["clinch"], elim=clin[r]["elim"], bye_clinch=clin[r]["bye_clinch"], bye_elim=clin[r]["bye_elim"],
                         scenario=clin[r]["scenario"], bye_scenario=clin[r]["bye_scenario"], out_if=clin[r]["out_if"],
                         summary=paths[r]["summary"], detail=paths[r]["detail"],
                         sections=paths[r]["sections"], root_for=paths[r]["root_for"],
                         best_rank=clin[r]["best_rank"], worst_rank=clin[r]["worst_rank"],
                         final=round(final[r] / sims * 100, 1), reach=round(final[r] / sims * 100, 1),
                         last=round(lastc[r] / sims * 100, 1),
                         po_neutral=round(sum(nseed[r]) / sims * 100, 1), first_neutral=round(nseed[r][0] / sims * 100, 1), title=round(title[r] / sims * 100, 1),
                         seeds=[round(c / sims * 100, 1) for c in seedc[r]], finish=[round(c / sims * 100, 1) for c in finc[r]],
                         avgfin=round(sum((i + 1) * c for i, c in enumerate(finc[r])) / sims, 2),
                         wk=dict(locked=round(locked[r], 1), mu=round(mu[cur][r], 1)),
                         left=[dict(week=w, opp=o, mu=round(mu[w][o], 1)) for w, o in sched_left[r]]))
    for x in rows:
        x["power"] = round(PW["strength"] * x["ap"] + PW["playoff"] * x["playoff"] + PW["first"] * x["first"] + PW["title"] * x["title"], 1)
        opp = [l["mu"] for l in x["left"]]
        x["sos"] = round(sum(opp) / len(opp), 1)
        ow = sum(rec[l["opp"]]["w"] + .5 * rec[l["opp"]]["t"] for l in x["left"])
        x["opp_w"], x["opp_l"] = ow, sum(last for _ in x["left"]) - ow
    rows.sort(key=lambda x: (-x["power"], -x["ap"]))
    for i, x in enumerate(rows):
        x["rank"] = i + 1
    for i, x in enumerate(sorted(rows, key=lambda x: x["sos"])):
        x["sos_rank"] = i + 1
    for i, x in enumerate(sorted(rows, key=lambda x: -x["strength"])):
        x["str_rank"] = i + 1
    # draft-value prior (keepers, post-draft value)
    drafts = get("/v1/league/%s/drafts" % LEAGUE)
    picks = get("/v1/draft/%s/picks" % drafts[0]["draft_id"])
    sproj = DP.season_projections(season)
    adp = LG.adp_key(Sc)
    post_dev, pre_dev, keep = DP.values(sproj, picks, slots, fpts, lineup, adp, len(rids))
    PV = DP.player_values(sproj, fpts, adp)
    dc = DP.rosters(PV, picks)
    allw = list(range(1, reg_end + 1))
    E0, PT0, vw0 = inj_model(slots, {w: dc for w in allw}, allw, INJ.fa_floor([(q["v"], q["pos"], pid) for pid, q in PV.items()], {p["player_id"] for p in picks}), rids, 999)
    e0 = {r: sum(E0[w][r] for w in allw) / len(allw) for r in rids}
    m0 = sum(e0.values()) / len(rids)
    inj_dev = {r: e0[r] - m0 for r in rids}
    for x in rows:
        x["keepers"] = keep.get(x["rid"], [])
        x["draft_dev"], x["keeper_dev"], x["draft_inj_dev"] = round(post_dev[x["rid"]], 1), round(pre_dev[x["rid"]], 1), round(inj_dev[x["rid"]], 1)
        x["inj_cost"], x["inj_sd"] = round(inj_cost[x["rid"]], 1), round(inj_sd[x["rid"]], 1)
    hist = [] if os.environ.get("FH_POWER_NO_HISTORY") else history(season, last, reg_end, nplay, slots, fpts, rids, M, pairs, sched, LT, P, sd, sims, (inj_dev, pre_dev, PT0, vw0), nbye,
                                                                   bracket=BR, pstart=pstart, end=end, consol=CB, mode=consol_mode)
    by_r = {x["rid"]: x for x in rows}
    live_row = dict(week=cur, live=True, po={r: by_r[r]["playoff"] for r in rids}, bye={r: by_r[r]["bye"] for r in rids},
                    title={r: by_r[r]["title"] for r in rids}, reach={r: by_r[r]["reach"] for r in rids},
                    last={r: by_r[r]["last"] for r in rids})
    if cur <= reg_end:
        live_row["st"] = {r: by_r[r]["strength"] for r in rids}
    hist.append(live_row)
    stake = stake_odds(stake_draws, rec, rids, PR, nplay, cur) if cur <= reg_end else None
    rooted = root_odds(stake_draws, rec, rids, PR, nplay, cur) if cur <= reg_end else None
    if rooted:
        short = {r: SC.short_name(team[r]["name"]) for r in rids}
        by_row = {x["rid"]: x for x in rows}
        for r in rids:
            by_row[r]["root_for"] = SC.pick_root(r, rooted, short)
    now = datetime.datetime.now(datetime.timezone.utc)
    def sdesc(x):
        return "seed %d" % x[1] if x[0] == "s" else "W%d" % x[1]
    data = dict(key=KEY, title=lg["name"], league=L["name"], nteams=len(rids), nbye=nbye, scoring=LG.adp_key(Sc).replace("adp_", ""),
                last_place=len(rids), last_rule=last_place_rule(len(rids), nplay, consol_mode), consol_mode=consol_mode,
                bracket=[dict(r=x["r"], m=x["m"], a=sdesc(x["a"]), b=sdesc(x["b"]), final=x["final"]) for x in BR],
                cal=dict(source=CAL["source"], n=CAL["n"], seasons=CAL["seasons"], beta_c=BETA_C, pre_slope=PRE_SLOPE, sig_draft=SIG_DRAFT, v_inj=V_INJ),
                keepers_n=sum(len(v) for v in keep.values()),
                hist=hist, recs=recs, season=season, asof=now.strftime("%Y-%m-%dT%H:%M:%SZ"), last=last, cur=cur, reg_end=reg_end, pstart=pstart, end=end,
                finished_games=[[a, b] for a, b in finished],
                sims=sims, sd=round(sd, 1), k=round(k, 3), g0=G0, w_now=round(blend_w(last), 2), tau0=TAU0, tau_now=round(TK, 1), tau_pre=round(tau_pre(), 1), beta0=BETA0, sd_noise=round(sd_e, 1), npath=NPATH, inj_hazard=INJ.HAZARD, beta_now=round(B, 2), draft_type=drafts[0].get("type"), pw=PW, nplay=nplay,
                locked_games=sorted({tm for (w, tm) in done | live if w == cur}),
                stake=({str(r): stake[r] for r in stake} if stake else None),
                teams=rows)
    with open(OUT, "w") as f:
        f.write("/* Static snapshot generated by tools/power.py. The daily update and the rankings workflow both rewrite it. */\n")
        f.write("window.POWER=window.POWER||{};\nwindow.POWER[%s]=" % json.dumps(KEY) + json.dumps(data, separators=(",", ":"), ensure_ascii=False) + ";\n")
    S.log("wrote %s (weeks %d-%d left, %d sims, sd %.1f -> %.1f with injuries, k %.3f, tau %.1f)" % (OUT, cur, reg_end, sims, sd, sd_e, k, TK))
    S.log("clinch: %s | out: %s | bye: %s" % (
        ", ".join(x["name"] for x in rows if x["clinch"]) or "none",
        ", ".join(x["name"] for x in rows if x["elim"]) or "none",
        ", ".join(x["name"] for x in rows if x["bye_clinch"]) or "none"))


if __name__ == "__main__":
    args = sys.argv[1:]
    for lg in LG.pick(args):
        main(lg, int(args[0]) if args else 10000)
