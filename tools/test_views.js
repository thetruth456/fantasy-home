/* Renders synthetic power and luck snapshots. No league file is loaded. */
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const root = path.join(__dirname, "..");

function fail(msg) { console.error("VIEW FAIL: " + msg); process.exit(1); }
function load(file) {
  const context = { console, Date, Intl, JSON, Math, addEventListener() {}, innerWidth: 1200 };
  context.window = context;
  vm.createContext(context);
  vm.runInContext(fs.readFileSync(path.join(root, file), "utf8"), context, { filename: file });
  return context;
}

const power = load("power.js");
const luck = load("podcast.js");
const playoffs = load("playoffs.js");
["power.js", "podcast.js", "playoffs.js"].forEach(function (f) {
  const src = fs.readFileSync(path.join(root, f), "utf8");
  if (src.includes("kfelder")) fail(f + " names Kyle");
});

function team(rid, name, extra) {
  return Object.assign({
    rid: rid, name: name, user: "u" + rid, w: rid === 1 ? 6 : 4, l: rid === 1 ? 2 : 4, t: 0,
    playoff: rid === 1 ? 70 : 40, bye: 10, first: 8, title: 4, ap: 55, strength: rid === 1 ? 115 : 109,
    pf: 900, pwins: 8, games: 14, sos: 105, po_neutral: 48,
    left: [{ week: 10, opp: rid === 1 ? 2 : 1, mu: 100 }], avgfin: 4, rank: rid, power: 50,
  }, extra || {});
}
const base = {
  key: "best", title: "Best League", nbye: 2, nteams: 12, nplay: 6, last_place: 12, cur: 10, reg_end: 14, last: 9,
  sims: 1000, asof: "2026-11-15T00:00:00Z", g0: 7, pstart: 15, end: 17,
  pw: { strength: 0.4, playoff: 0.3, first: 0.15, title: 0.15 },
  beta0: 0.51, beta_now: 0.74, sd_noise: 12, tau_now: 4.2, keepers_n: 0,
  inj_hazard: { RB: 0.05 }, cal: { source: "own", n: 48, seasons: ["Best League 2025", "Best League 2022"] },
  recs: { "1": [[6, 2, 0]], "2": [[4, 4, 0]] },
  hist: [
    { week: 8, po: { "1": 40, "2": 60 }, bye: { "1": 10, "2": 20 }, title: { "1": 18, "2": 22 }, st: { "1": 100, "2": 120 } },
    { week: 9, po: { "1": 45, "2": 55 }, bye: { "1": 12, "2": 18 }, title: { "1": 20, "2": 19 }, st: { "1": 108, "2": 112 } },
    { week: 10, live: true, po: { "1": 70, "2": 40 }, bye: { "1": 10, "2": 10 }, title: { "1": 28, "2": 12 }, st: { "1": 115, "2": 109 } },
  ],
  stake: { "1": { opp: 2, win: 80.5, loss: 40.1 }, "2": { opp: 1, win: 55, loss: 20 } },
  teams: [team(1, "Free Aaron"), team(2, "Cooked")],
};
const html = power.buildPower(base);
if (html.indexOf("Odds through the season") < 0) fail("odds chart missing");
if (html.indexOf("Championship %") < 0) fail("championship toggle missing");
if (html.indexOf("Reach the final") < 0) fail("reach-the-final toggle missing");
if (html.indexOf("12th place") < 0) fail("last-place toggle missing");
if (html.indexOf("chance of finishing last") < 0) fail("last-place caption missing");
if (html.indexOf("Playoff %") < 0 || html.indexOf("Bye %") < 0) fail("playoff or bye toggle missing");
if (html.indexOf("Odds through the season") > html.indexOf("at stake this week")) fail("odds chart is no longer first");
if (html.indexOf("Methodology") > html.indexOf("at stake this week")) fail("stake table is not below the existing sections");
if (!html.includes("Free Aaron (6-2)")) fail("record-next-to-name missing");
if (!html.includes("80.5%") || !html.includes("40.1%")) fail("win and loss odds missing");
if (html.indexOf("at stake this week") > html.indexOf("Strength trend")) fail("trend should follow the stake table");
if (!html.includes("polyline") || !html.includes("115.0")) fail("strength sparkline missing");
if (html.includes("(you)") || html.includes('class="you"') || html.includes("kfelder")) fail("power page highlighted Kyle");
const over = power.buildPower(Object.assign({}, base, { cur: 15, reg_end: 14 }));
if (over.includes("at stake this week")) fail("stake table should hide after the regular season");
const noTrend = power.buildPower(Object.assign({}, base, { hist: base.hist.map(function (h) { const c = Object.assign({}, h); delete c.st; return c; }) }));
if (noTrend.includes("Strength trend")) fail("trend should hide without a series");

function luckTeam(rid, name) {
  return {
    rid: rid, name: name, user: "u" + rid, w: 6, l: 3, t: 0, pf: 800, pa: 700,
    apw: 40, apl: 20, apt: 0, xw: 4.5, luck: rid === 1 ? 1.5 : -0.4, idx: rid === 1 ? 1 : -0.2,
    cw: 1, cl: 0, dip: 1, top: 0, bottom: 0, inj_games: 2, inj_bill: rid === 1 ? 10 : 40,
    inj_early: 0, inj_games_so: 2, inj_bill_so: 10, inj_games_co: 0, inj_bill_co: 0,
    bye_gain: 5, bye_wins: 0, rank: rid,
  };
}
const luckHtml = luck.buildPodcast({
  title: "Best League", weeks: [1, 9], asof: "2026-11-15T00:00:00Z", close_margin: 10, cur: 10, end: 17,
  teams: [luckTeam(1, "Free Aaron"), luckTeam(2, "Cooked")],
  players: [], trades: [], games: [],
  swap: { "1": { "1": [6, 3, 0], "2": [5, 3, 0] }, "2": { "1": [4, 4, 0], "2": [6, 3, 0] } },
  allplay: { weeks: [1, 9], n: 9, rec: { "1": [60, 30, 0], "2": [40, 50, 0] } },
  bench: { "1": { left: 210.5, opt: 1000, actual: 900, gap: 100 }, "2": { left: 80, opt: 820, actual: 800, gap: 20 } },
});
if (luckHtml.indexOf("Methodology") > luckHtml.indexOf("Schedule swap")) fail("swap grid is not below the existing sections");
if (!luckHtml.includes("6-3") || !luckHtml.includes('class="own"')) fail("swap grid missing");
if (luckHtml.indexOf("Schedule swap") > luckHtml.indexOf("All-play record")) fail("all-play should follow the swap grid");
if (!luckHtml.includes("60-30") || !luckHtml.includes("Weeks 1–9")) fail("all-play record missing");
if (!luckHtml.includes("Bench points") || !luckHtml.includes("210.5") || !luckHtml.includes("100.0")) fail("bench gap missing");
if (luckHtml.includes("(you)") || luckHtml.includes('class="you"') || luckHtml.includes("kfelder")) fail("luck page highlighted Kyle");
if (luckHtml.includes("Odds through")) fail("luck page picked up the odds chart");
if (html.includes("guaranteed spot") || html.includes("Eliminated")) fail("early-season page showed a clinch legend");
if (html.includes("Playoff picture")) fail("picture showed before the enumeration");
if (!html.includes("70.0%")) fail("playoff percent missing");
if (!html.includes("Projected finish")) fail("in-season page lost Projected finish");
if (html.includes("Final standing")) fail("in-season page used the final-standing heading");
if (!html.includes("Where each team finished across the simulations")) fail("projected-finish caption missing");

const decided = power.buildPower(Object.assign({}, base, {
  cur: 13, reg_end: 14, last: 12,
  teams: [
    team(1, "Free Aaron", { playoff: 100, bye: 100, clinch: true, bye_clinch: true, elim: false, bye_elim: false, scenario: "", bye_scenario: "" }),
    team(2, "Cooked", { playoff: 0, bye: 0, clinch: false, bye_clinch: false, elim: true, bye_elim: true, scenario: "", bye_scenario: "" }),
  ],
}));
if (!decided.includes("\u2713") || !decided.includes('title="Clinched (guaranteed spot)"')) fail("clinched check missing");
if (!decided.includes('title="Bye clinched (guaranteed bye)"')) fail("bye clinch tooltip missing");
if (!decided.includes('class="elim" title="Mathematically eliminated">\u2717 Eliminated') || decided.includes(">0.0%")) fail("eliminated team still shows 0.0%");
if (!decided.includes("\u2717 Eliminated")) fail("eliminated mark missing");
if (!decided.includes("The line under a team is what still has to happen.")) fail("legend missing");
if (decided.includes("(you)") || decided.includes("kfelder")) fail("clinch view highlighted a user");
var pic = decided.slice(decided.indexOf("Playoff picture"), decided.indexOf("The headlines"));
if (pic.indexOf("Playoff picture") < 0 || decided.indexOf("Odds through the season") > decided.indexOf("Playoff picture")) fail("picture is not after the odds");
if (!pic.includes("<td>1</td><td>Free Aaron (6-2)</td>")) fail("picture is not in standing order");
if (!pic.includes("Bye clinched") || !pic.includes("Out if") || !pic.includes("\u2717 Eliminated")) fail("picture columns missing");
if (pic.indexOf("Free Aaron (6-2)") > pic.indexOf("Cooked (4-4)")) fail("leader is not the first row");

const alive = power.buildPower(Object.assign({}, base, {
  cur: 13, reg_end: 14, last: 12,
  teams: [
    team(1, "Free Aaron", { playoff: 99.6, bye: 40, clinch: false, bye_clinch: false, elim: false, bye_elim: false, scenario: "In with 1 win", bye_scenario: "", out_if: "Out if they lose 1 and get no help" }),
    team(2, "Cooked", { playoff: 0, bye: 0.04, clinch: false, bye_clinch: false, elim: false, bye_elim: false, scenario: "Needs 1 win plus help", bye_scenario: "Needs to win out and lots of help" }),
  ],
}));
if (!alive.includes("99.6%")) fail("table lost the one-decimal playoff percent");
if (alive.includes("&gt;99.9%") || alive.includes(">99.9%") || alive.includes("100% \u2713") || alive.includes(">100%</tspan>")) fail("99.6% was shown as locked");
if (alive.includes('title="Clinched (guaranteed spot)"')) fail("a non-clinched team got a check");
if (!alive.includes("&lt;0.1%") && !alive.includes("<0.1%")) fail("live 0% team was not shown as <0.1%");
if (alive.includes(">0.0%") || alive.includes("\u2717 Eliminated")) fail("live team was shown as 0.0% or eliminated");
if (!alive.includes("In with 1 win") || !alive.includes("Needs 1 win plus help")) fail("scenario line missing");
if (!alive.includes("Out if they lose 1 and get no help") || !alive.includes(">Alive<")) fail("picture missed the alive row");
if (!alive.includes("Needs to win out and lots of help")) fail("bye scenario missing");
const pathHtml = power.buildPower(Object.assign({}, base, {
  cur: 14, reg_end: 14, last: 13,
  teams: [
    team(1, "Independent", { playoff: 70, bye: 10, clinch: false, bye_clinch: false, elim: false, bye_elim: false,
      scenario: "Needs 1 win plus tiebreak help", out_if: "Out if they lose 1 and lose tiebreaks",
      summary: "In with a win", detail: ["In with a win. The shortest miss is if Omarion beats CeeDees.", "If they lose: needs at least one of Omarion (vs CeeDees) to lose."] }),
    team(2, "Cooked", { playoff: 40, bye: 0, clinch: false, bye_clinch: false, elim: false, bye_elim: false, scenario: "Needs 1 win plus help" }),
  ],
}));
var pathPic = pathHtml.slice(pathHtml.indexOf("Playoff picture"), pathHtml.indexOf("The headlines"));
if (!pathPic.includes("<details>") || !pathPic.includes("<summary>In with a win</summary>")) fail("path does not expand");
if (!pathPic.includes("Omarion beats CeeDees") || !pathPic.includes("powerRow")) fail("path detail missing");
if (pathPic.includes("(you)")) fail("path view highlighted a user");
if (!pathPic.includes("Needs 1 win plus tiebreak help") && !pathPic.includes("Out if they lose 1")) fail("old scenario fields dropped from the page");
const scan = power.buildPower(Object.assign({}, base, {
  cur: 14, reg_end: 14, last: 13,
  teams: [
    team(1, "Independent", { playoff: 70, bye: 10, summary: "In with a win",
      sections: [
        { label: "With a win", status: "In", mode: "any", hint: "Any one avoids the shortest miss",
          needs: [{ for: 2, over: 10, for_name: "CeeDees", over_name: "Omarion" }],
          gaps: [{ rid: 10, name: "Omarion", gap: 25 }, { rid: 9, name: "Chuba", gap: -10 }],
          note: "Not a clinch." },
        { label: "With a loss", status: "Needs help", mode: "any", hint: "Any one", needs: [], gaps: [], note: "" },
        { label: "Bye", status: "Needs help", mode: "all", hint: "All of these",
          needs: [{ for: 3, over: 4, for_name: "Robbie", over_name: "Hoosier" }], gaps: [], note: "" }
      ],
      root_for: [{ for_name: "Robbie", over_name: "Hoosier", po: 71.2, other: 40 }]
    }),
    team(2, "Cooked", { playoff: 40 }),
  ],
}));
if (!scan.includes("<b>CeeDees</b> over Omarion")) fail("root team is not marked");
if (!scan.includes('class="pill success">In') || !scan.includes('class="pill warning">Needs help')) fail("status chip missing");
if (!scan.includes('class="gap up">+25 Omarion') || !scan.includes('class="gap dn">')) fail("points gap chips missing");
if (!scan.includes("Not a clinch.") || !scan.includes("Root for") || !scan.includes("71.2%")) fail("likelihood or root percent missing");
if (scan.includes("(you)") || scan.includes("kfelder")) fail("scan view highlighted a user");

const done = power.buildPower(Object.assign({}, base, {
  cur: 15, reg_end: 14, last: 14, final: true, stake: null, pstart: 15, end: 17,
  hist: [
    { week: 13, po: { "1": 80, "2": 20 }, bye: { "1": 40, "2": 5 }, title: { "1": 24, "2": 3 }, st: { "1": 110, "2": 100 } },
    { week: 14, live: false, final: true, po: { "1": 100, "2": 0 }, bye: { "1": 100, "2": 0 }, title: { "1": 31, "2": 0 } },
    { week: 15, live: true, po: { "1": 100, "2": 0 }, bye: { "1": 100, "2": 0 }, title: { "1": 34.5, "2": 0 } },
  ],
  teams: [
    team(1, "Free Aaron", { playoff: 100, bye: 100, first: 100, title: 34.5, title_elim: false, clinch: true, bye_clinch: true, elim: false, bye_elim: false, left: [], sos: null, po_neutral: 100, strength: 120, ap: 62, w: 8, l: 6, t: 0, pf: 1400 }),
    team(2, "Cooked", { playoff: 0, bye: 0, first: 0, title: 0, title_elim: true, clinch: false, bye_clinch: false, elim: true, bye_elim: true, left: [], sos: null, po_neutral: 0, strength: 99, ap: 38, w: 4, l: 10, t: 0, pf: 1100 }),
  ],
}));
if (done.includes("at stake this week")) fail("final snapshot still has a stake table");
if (done.includes("Remaining schedule")) fail("final snapshot still has a remaining schedule");
if (done.includes("Schedule left")) fail("final snapshot still has a schedule headline");
if (done.includes("in progress")) fail("final snapshot still says a week is in progress");
if (done.includes("Bubble:")) fail("final snapshot still has a bubble");
if (!done.includes("after week 14")) fail("final snapshot is not labeled with the last regular-season week");
if (!done.includes("Playoff and bye rates after week 14")) fail("odds chart does not say the field is final");
if (!done.includes("Championship %")) fail("final snapshot lost the championship toggle");
if (!done.includes("Reach the final")) fail("final snapshot lost the reach-the-final toggle");
if (!done.includes("34.5% to win it all")) fail("simulated title odds missing after the regular season");
if (done.includes("title not decided")) fail("title stayed blank after championship odds were filled");
if (done.indexOf("W15*") < 0) fail("championship series did not extend into the playoff week");
if (!done.includes("The regular season is over, so the standing is final.")) fail("playoff picture is not marked final");
if (!done.includes("Eliminated")) fail("eliminated team missing");
if (done.includes("(you)") || done.includes("kfelder") || done.includes('class="you"')) fail("final snapshot highlighted Kyle");
if (done.includes("Final standing")) fail("final snapshot still has the Final standing section");
if (done.includes("Final regular-season standing. The bar is the playoff field")) fail("final snapshot still has the standing-bar caption");
if (done.includes("Projected finish")) fail("final snapshot showed Projected finish");
if (done.indexOf("Power rankings") < 0 || done.indexOf("Methodology") < 0) fail("final snapshot lost a surrounding section");
if (done.indexOf("Power rankings") > done.indexOf("Methodology")) fail("methodology is not after the power rankings table");
if (done.includes("Bye (seed") || done.includes('class="bars stk"')) fail("final snapshot still has the standing bars");

const hist = playoffs.buildPlayoffs({
  history: {
    seasons: ["2025", "2024"],
    empty: false,
    note: "Winners-bracket playoff games from 2024–2025, matched by Sleeper user id. Names are the current teams.",
    teams: [{ rid: 1, name: "MarshawnLynchPleaseSaveMe" }, { rid: 2, name: "Cooked" }],
    pairs: [{
      uid_a: "a", uid_b: "b", rid_a: 1, rid_b: 2, name_a: "MarshawnLynchPleaseSaveMe", name_b: "Cooked",
      wins_a: 1, wins_b: 1, ties: 0,
      games: [
        { season: "2024", week: 15, round: "Round 1", pts_a: 101.25, pts_b: 99 },
        { season: "2025", week: 17, round: "Championship", pts_a: 110, pts_b: 120.5 },
      ],
    }],
  },
  outlook: {
    weeks: [15, 16, 17], used: "starters", baseline_weeks: [1, 14],
    note: "Playoff SOS is Weeks 15-17 opponent fantasy points allowed to that position, divided by the league average of the same number. Above 1.00 is easier. Each team number averages the current starters.",
    teams: [
      { rid: 1, name: "MarshawnLynchPleaseSaveMe", weeks: { "15": 1.12, "16": 0.91, "17": 1.00 }, overall: 1.02 },
      { rid: 2, name: "Cooked", weeks: { "15": 0.88, "16": 0.95, "17": 1.2 }, overall: 1.01 },
    ],
  },
});
if (!hist.includes("Head-to-head playoff history") || !hist.includes("Playoff schedule outlook")) fail("playoff sections missing");
if (!hist.includes("from 2024–2025")) fail("covered seasons missing");
if (!hist.includes("1-1") || !hist.includes("2025 Week 17") || !hist.includes("Championship")) fail("playoff record or game missing");
if (!hist.includes("101.25") || !hist.includes("120.50")) fail("playoff scores missing");
if (!hist.includes("<b>Cooked</b> beat MarshawnLynchPleaseSaveMe <span class=\"score\">120.50–110.00</span>")) fail("championship result did not name the winner first");
if (!hist.includes("<b>MarshawnLynchPleaseSaveMe</b> beat Cooked <span class=\"score\">101.25–99.00</span>")) fail("round 1 result did not name the winner first");
if (hist.includes("MarshawnLyn…") || hist.includes("CeeDees Sea")) fail("history grid truncated a team name");
if (!hist.includes('title="MarshawnLynchPleaseSaveMe"') || !hist.includes(">MarshawnLynchPleaseSaveMe</span>")) fail("history grid hid the full team name");
if (!hist.includes('class="h2h-phone"') || !hist.includes('<span class="rec">1-1</span> vs Cooked') || !hist.includes('<span class="rec">1-1</span> vs MarshawnLynchPleaseSaveMe')) fail("phone history did not list each team's opponents");
const quietHist = playoffs.buildPlayoffs({
  history: {
    seasons: ["2025"], empty: false,
    teams: [{ rid: 1, name: "Alpha" }, { rid: 2, name: "Beta" }, { rid: 3, name: "Quiet Team" }],
    pairs: [{ rid_a: 1, rid_b: 2, name_a: "Alpha", name_b: "Beta", wins_a: 1, wins_b: 0, ties: 0,
      games: [{ season: "2025", week: 16, round: "Round 2", pts_a: 110, pts_b: 90 }] }],
  },
  outlook: { weeks: [15, 16, 17], used: "starters", teams: [{ rid: 1, name: "Alpha", weeks: { "15": 1.1 }, overall: 1.1 }] },
});
if (quietHist.indexOf('h2h-team-name">Alpha') > quietHist.indexOf("no playoff games against current teams")) fail("phone history did not put teams with meetings first");
if (!quietHist.includes("1 team has no playoff games against current teams") || !quietHist.includes("Quiet Team")) fail("phone history did not summarize teams with no meetings");
if (!hist.includes('data-k="Week 15"') || !hist.includes('data-k="Overall"')) fail("outlook week labels missing for the phone layout");
if (!hist.includes("1.12") || !hist.includes("easier than average")) fail("team playoff outlook missing");
if (!hist.includes('pill success">1.12') || !hist.includes('pill danger">0.91') || !hist.includes('pill warning">1.00')) fail("outlook colors do not follow the 1.00 line");
if (hist.includes("Sleeper user id") || hist.includes("Playoff SOS") || hist.includes("Baseline weeks") || hist.includes("Seasons covered:")) fail("playoff captions still use internal wording");
if (hist.includes("(you)") || hist.includes("kfelder") || hist.includes('class="you"')) fail("playoff view highlighted Kyle");
const emptyHist = playoffs.buildPlayoffs({
  history: { seasons: [], empty: true, note: "This league has no previous season on Sleeper, so there is no playoff history yet.", teams: [], pairs: [] },
  outlook: { weeks: [15, 16, 17], used: "starters", teams: [{ rid: 1, name: "Free Aaron", weeks: {}, overall: null }] },
});
if (!emptyHist.includes("first season")) fail("empty history was not stated");
if (emptyHist.includes("Nothing earlier is on Sleeper") || emptyHist.includes("no previous season on Sleeper")) fail("empty history repeated itself or used internal wording");
if (emptyHist.includes("1-0") || emptyHist.includes("Championship")) fail("empty history invented a game");
const pastHtml = playoffs.buildPlayoffs({
  history: { seasons: [], empty: true, teams: [], pairs: [] },
  past: { empty: true, seasons: [], managers: [], note: "This league is in its first season, so there is no past champion or seed history yet." },
  outlook: { weeks: [15, 16, 17], used: "starters", teams: [{ rid: 1, name: "Free Aaron", weeks: {}, overall: null }] },
});
if (!pastHtml.includes("no past champion or seed history")) fail("first-season league invented a champion");
const champHtml = playoffs.buildPlayoffs({
  history: { seasons: ["2025"], empty: true, teams: [], pairs: [] },
  past: {
    empty: false,
    note: "Champion, runner-up, and 3rd place from each earlier season.",
    seasons: [{ season: "2025", champion: { name: "THE Independent Variable", seed: 1, current: true }, runner_up: { name: "Hoosier Daddy", seed: 6, current: true }, third: { name: "Super Omarion Bros", seed: 2, current: true },
      games: [{ round: "Championship", week: 17, upset: true, winner: { name: "THE Independent Variable", seed: 1 }, loser: { name: "Hoosier Daddy", seed: 6 } }] }],
    managers: [
      { name: "THE Independent Variable", wins: 3, losses: 0, titles: 1, finals: 1 },
      { name: "Quiet Team", wins: 0, losses: 0, titles: 0, finals: 0 },
      { name: "Also Quiet", wins: 0, losses: 0, titles: 0, finals: 0 },
    ],
  },
  outlook: { weeks: [15, 16, 17], used: "starters", teams: [{ rid: 1, name: "Free Aaron", weeks: {}, overall: null }] },
});
if (!champHtml.includes("Past champions and playoff finishes") || !champHtml.includes("Seed history")) fail("past champions or seed history missing");
if (!champHtml.includes("THE Independent Variable") || !champHtml.includes("6 seed")) fail("2025 champion or 6-seed finalist missing");
if (!champHtml.includes("3-0")) fail("manager playoff record missing");
if (!champHtml.includes("3-0 · 1 title · 1 final")) fail("phone playoff record is not one compact line");
if (!champHtml.includes("2 teams have no past playoff games") || !champHtml.includes("Quiet Team") || !champHtml.includes("Also Quiet")) fail("phone playoff record did not collapse teams with no games");
if (!champHtml.includes('class="past-when">2025') || !champHtml.includes('class="k">Champion</span>')) fail("phone champions are not compact labeled rows");
if (!champHtml.includes("2025 Week 17 · Championship")) fail("phone upset is missing the compact when line");
if (!champHtml.includes("including the championship and placement games")) fail("upset caption still says winners bracket only");
if (champHtml.includes("Winners-bracket games only")) fail("playoff record caption still says winners-bracket only");
if (champHtml.includes("(you)") || champHtml.includes("kfelder")) fail("past champions highlighted Kyle");
const feat = playoffs.buildPlayoffs({
  key: "best", league: "Best League",
  preview: {
    started: true, week: 15, round: 1, live: true, note: "Week 15 is under way. Scores are points so far.",
    odds_note: "Championship odds are the same percentages as Power Rankings.",
    games: [{
      round: "Round 1", week: 15, live: true, decided: false, title_path: true,
      a: { rid: 10, name: "Super Omarion Bros", pts: 41, title: 20.7, outlook: { week: 15, value: 0.96 },
        starters: { starters: [{ name: "Chase Brown", pos: "RB", proj: 16.2, pts: 12.1 }] } },
      b: { rid: 9, name: "Chuba Wubba Hubba", pts: 0, title: 9.8, outlook: { week: 15, value: 1.0 },
        starters: { starters: [{ name: "Caleb Williams", pos: "QB", proj: 18.4, pts: 0 }] } },
      h2h: { played: 1, wins_a: 1, wins_b: 0, ties: 0, note: "Playoff meetings: 1-0.", games: [{ season: "2024", week: 15, round: "Round 1", pts_a: 121.44, pts_b: 98.58 }] },
      stake: { a_win: 34.1, a_loss: 0, b_win: 18.2, b_loss: 0 },
    }],
    byes: [{ rid: 2, name: "CeeDees Seattle Backs", title: 23.8 }],
    unset: [],
  },
  odds: [{ rid: 2, name: "CeeDees Seattle Backs", title: 23.8 }],
  stars: {
    note: "Biggest starter scores in completed playoff games from 2022–2025, using Sleeper player points.",
    games: [{ name: "Example Back", pos: "RB", team: "Cooked", season: "2024", week: 16, round: "Round 2", pts: 32.4 }],
    title_runs: [{ season: "2025", team: "Hoosier Daddy", leaders: [{ name: "Example Back", pos: "RB", pts: 61.2 }] }],
  },
  blunders: {
    note_past: "Playoff games a team lost, but would have won with its best legal lineup that week.",
    note_current: "Points left on the bench in 2026 playoff games, Week 15 still in progress.",
    past: [{ season: "2024", week: 16, round: "Round 2", team: "Cooked", opp: "Free Aaron", opp_pts: 110, actual: 101.2, opt: 118.4, gap: 17.2 }],
    current: [{ season: "2026", week: 15, round: "Round 1", live: true, team: "Cooked", opp: "Free Aaron", actual: 24.7, opt: 30.1, left: 8.2, gap: 5.4 }],
  },
  history: { seasons: [], empty: true, teams: [], pairs: [] },
  outlook: { weeks: [15, 16, 17], used: "starters", teams: [{ rid: 1, name: "Free Aaron", weeks: {}, overall: null }] },
});
if (!feat.includes("Matchup previews") || !feat.includes("Playoff stars") || !feat.includes("Bench blunders") || !feat.includes("Shareable playoff cards")) fail("new playoff sections missing");
if (!feat.includes("If Super Omarion Bros wins") || !feat.includes("34.1%") || !feat.includes("18.2%")) fail("title-odds stakes missing");
if (!feat.includes("Bye this round") || !feat.includes("CeeDees Seattle Backs")) fail("bye teams missing");
if (!feat.includes("Chase Brown") || !feat.includes("Super Omarion Bros is 1-0 against Chuba Wubba Hubba")) fail("preview starters or head-to-head missing");
if (!feat.includes("32.40") || !feat.includes("Title-run leaders")) fail("playoff stars missing");
if (!feat.includes("Would have won with the best lineup") || !feat.includes("Week 15 still in progress") || !feat.includes("in progress")) fail("bench blunders missing or unlabeled");
if (!feat.includes("Card: Super Omarion Bros vs Chuba Wubba Hubba") || !feat.includes("Odds: CeeDees Seattle Backs")) fail("share card buttons missing");
if (feat.includes("(you)") || feat.includes("kfelder") || feat.includes('class="you"')) fail("new playoff sections highlighted Kyle");
if (feat.includes("Final standing")) fail("playoff view restored Final standing");
const soon = playoffs.buildPlayoffs({
  preview: { started: false, note: "The playoffs have not started. Round 1 begins in Week 15.", games: [], byes: [], unset: [] },
  history: { seasons: [], empty: true, teams: [], pairs: [] },
});
if (!soon.includes("have not started")) fail("preseason preview did not say the round has not started");
console.log("views ok: stake, trend, swap, all-play, bench, clinch, playoffs");
