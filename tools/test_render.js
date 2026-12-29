/* Renders the synthetic fixture through report-core.js. No production report is loaded. */
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const root = path.join(__dirname, "..");
const fixture = JSON.parse(fs.readFileSync(path.join(__dirname, "fixtures/synthetic_week.json"), "utf8"));

function el() {
  return {
    innerHTML: "", textContent: "", hidden: false, className: "", id: "", children: [], style: {},
    appendChild(c) { this.children.push(c); return c; },
    setAttribute() {}, getAttribute() { return null; }, insertBefore() {},
    parentNode: { insertBefore() {}, appendChild() {} },
  };
}
const ids = {};
const document = {
  body: { getAttribute() { return null; }, classList: { contains() { return false; } } },
  getElementById(id) { return ids[id] || (ids[id] = el()); },
  createElement(tag) { const e = el(); e.tag = tag; return e; },
};
const context = { document, console };
context.window = context;
vm.createContext(context);
vm.runInContext(fs.readFileSync(path.join(root, "report-core.js"), "utf8"), context, { filename: "report-core.js" });
context.REPORTS = fixture.REPORTS;
context.initReport("best");

function fail(msg) { console.error("RENDER FAIL: " + msg); process.exit(1); }
function has(id) { return (ids[id] && ids[id].innerHTML) || ""; }
const kick = has("best-t-kick"), starters = has("best-t-starters"), def = has("best-t-def"), qb = has("best-t-qb"), te = has("best-t-te");
const flex = has("best-t-flex"), waiver = has("best-t-waiver"), bench = has("best-t-bench");
if (!kick.includes(">Weather<") || !starters.includes(">Weather<") || !def.includes(">Weather<") || !flex.includes(">Weather<") || !qb.includes(">Weather<") || !te.includes(">Weather<")) fail("weather header missing");
if (!kick.includes(">Yahoo rank<") || !starters.includes(">Yahoo rank<") || !def.includes(">Yahoo rank<") || !flex.includes(">Yahoo rank<") || !qb.includes(">Yahoo rank<") || !te.includes(">Yahoo rank<") || !waiver.includes(">Yahoo rank<") || !bench.includes(">Yahoo rank<")) fail("Yahoo rank header missing");
if (!starters.includes(">11<") && !/pill[^>]*>11</.test(starters)) fail("starter Yahoo rank missing");
if (!waiver.includes(">35<") && !/pill[^>]*>35</.test(waiver)) fail("waiver Yahoo rank missing");
if (!/pill success">QB2</.test(qb) && !qb.includes(">QB2<")) fail("quarterback Yahoo rank missing");
if (!/pill success">TE2</.test(te) && !te.includes(">TE2<")) fail("tight end Yahoo rank missing");
if (!/pill success">K2</.test(kick) && !kick.includes(">K2<")) fail("kicker Yahoo rank missing");
if (!/pill success">DEF3</.test(def) && !def.includes(">DEF3<")) fail("defense Yahoo rank missing");
if (!bench.includes("\u2014")) fail("missing Yahoo rank should be a dash");
if (!qb.includes(">Pass yds line<") || !qb.includes(">Pass TD line<") || !qb.includes(">Rush yds line<") || !qb.includes(">Int line<") || !qb.includes(">Anytime TD (DK)<")) fail("quarterback prop columns missing");
if (!qb.includes(">275.5<") || !qb.includes(">1.5<") || !qb.includes(">0.5<") || !qb.includes(">-150<") || !qb.includes("+110 to +140")) fail("quarterback prop values missing");
if ((qb.match(/<tr>/g) || []).length !== 4) fail("quarterback table should be 1 header + 3 rows");
if (qb.indexOf("Quinn Sample") > qb.indexOf("River Sample") || qb.indexOf("River Sample") > qb.indexOf("Avery Sample")) fail("quarterbacks should be starter, bench, then free agents");
if (!qb.includes(">Starter<") || !qb.includes(">Bench<") || !qb.includes(">FA<")) fail("quarterback slot labels missing");
if (!/pill success">QB1</.test(qb)) fail("quarterback FP rank not colored");
if (!qb.includes(">Playoff SOS<") || !qb.includes("1.05") || !qb.includes("0.88")) fail("quarterback playoff SOS missing");
if (!qb.includes("(dome)") || !qb.includes(">Bye<")) fail("quarterback weather missing");
if (!te.includes(">Rec yds line<") || !te.includes(">Rec line<") || !te.includes(">Rush yds line<") || !te.includes(">Anytime TD (DK)<")) fail("tight end prop columns missing");
if (!te.includes(">68.5<") || !te.includes(">6.5<") || !te.includes(">-120<") || !te.includes(">32.5<") || !te.includes("+130 to +155")) fail("tight end prop values missing");
if ((te.match(/<tr>/g) || []).length !== 4) fail("tight end table should be 1 header + 3 rows");
if (te.indexOf("Harper Sample") > te.indexOf("Indigo Sample") || te.indexOf("Indigo Sample") > te.indexOf("Jules Sample")) fail("tight ends should be starter, bench, then free agents");
if (!te.includes(">Starter<") || !te.includes(">Bench<") || !te.includes(">FA<")) fail("tight end slot labels missing");
if (!/pill success">TE1</.test(te)) fail("tight end FP rank not colored");
if (!te.includes(">Playoff SOS<") || !te.includes("1.12") || !te.includes("0.94")) fail("tight end playoff SOS missing");
if (!te.includes("(dome)") || !te.includes(">Bye<")) fail("tight end weather missing");
if (te.includes("Pass yds line")) fail("tight end table picked up quarterback columns");
if (starters.includes("Pass yds line")) fail("starters table picked up quarterback columns");
if (!kick.includes(">FG made<") || !kick.includes(">Kicking pts<") || !kick.includes(">1.5<") || !kick.includes(">7.5<")) fail("kicker over/under columns missing");
if ((kick.match(/<tr>/g) || []).length !== 11) fail("kicker table should be 1 header + 10 rows");
if ((kick.match(/class="wx"/g) || []).length !== 10) fail("each kicker row needs a weather cell");
["(dome)", "(roof ?)", "(covered)", ">Bye<", "no obs", "(final)", "(kickoff)", "Madrid"].forEach(function (s) {
  if (!kick.includes(s)) fail("kicker table missing " + s);
});
if (!def.includes("no forecast") || !def.includes("(dome)")) fail("defense weather missing");
if (!waiver.includes("\u2014")) fail("waiver dash missing");
if (!starters.includes("Riley Sample") || !starters.includes("class=\"wx\"")) fail("starter weather cell missing");
if (kick.includes("odds") || starters.includes("playoff")) fail("weekly table picked up an odds chart");
if (!kick.includes(">Playoff SOS<") || !starters.includes(">Playoff SOS<") || !def.includes(">Playoff SOS<") || !flex.includes(">Playoff SOS<")) fail("playoff SOS column missing");
if (!starters.includes("1.25") || !def.includes("1.10") || !kick.includes("0.90")) fail("playoff SOS value missing");
if (!kick.includes(">\u2014<")) fail("missing playoff SOS should be a dash");
if (has("best-t-keep").includes(">Playoff SOS<")) fail("keeper table picked up playoff SOS");
const trade = has("best-t-trade"), faab = has("best-t-faab");
if (!trade.includes("Drew Sample") || !trade.includes("RB22") || !trade.includes("Reese Sample")) fail("trade targets missing");
if (trade.includes("Odds through") || trade.includes("repodds")) fail("trade section picked up an odds chart");
if (!faab.includes("FAAB left") || !faab.includes(">29<") || !faab.includes("(you)")) fail("waiver budget missing");
if (faab.includes("Odds through")) fail("waiver section picked up an odds chart");
const lineup = ids["best-lineup"];
if (!lineup || lineup.textContent.indexOf("Lineup optimal") < 0 || lineup.className.indexOf("success") < 0) fail("lineup banner missing");
if (!/pill success">K1</.test(kick)) fail("kicker FP rank not colored");
if (kick.includes("WaiverTarget")) fail("unexpected name");
if ((bench.match(/<tr>/g) || []).length < 2) fail("bench table missing");
function textOf(id) {
  const e = ids[id];
  if (!e) return "";
  const kids = (e.children || []).map(function (c) { return c.textContent || ""; }).join(" ");
  return (e.textContent || "") + " " + kids;
}
const keep = has("best-t-keep"), foot = textOf("best-keep-foot");
if (!keep.includes(">Cost<") || !keep.includes(">How<") || !keep.includes(">Years left<") || !keep.includes(">ROS<") || !keep.includes(">2026 pts<") || !keep.includes(">Value<")) fail("keeper columns missing");
if ((keep.match(/<tr>/g) || []).length !== 9) fail("keeper table should be 1 header + 8 rows");
if (!keep.includes("Quinn Sample") || !keep.includes("Rd 15") || !keep.includes("Waiver") || !keep.includes("WR3 (8)")) fail("keeper row missing");
if (!keep.includes(">Rd 15</td><td>2</td>")) fail("years left 2 missing");
if (!keep.includes(">Waiver</td><td>1</td>")) fail("years left 1 missing");
if (!keep.includes(">Rd 6</td><td>\u2014</td>")) fail("missing years left should be a dash");
if (!keep.includes("\u2014")) fail("keeper dash missing");
if (keep.includes("Jaxon Sample") || keep.includes("Morgan Sample") || keep.includes("Parker Sample") || keep.includes("(you)") || keep.includes(">You<") || keep.includes("Rd 1<") || keep.includes(">Rd 2<")) fail("keeper table leaked an ineligible name or a you label");
if (!keep.includes(">Rd 3<")) fail("3rd-round keeper missing");
if (foot.indexOf("Jaxon Sample") < 0 || foot.indexOf("North Sample") < 0) fail("two-year footnote missing");
if (foot.indexOf("Morgan Sample") < 0 || foot.indexOf("round 1") < 0 || foot.indexOf("Parker Sample") < 0 || foot.indexOf("round 2") < 0) fail("early-round footnote missing");
if (ids["best-keep-title"].textContent.indexOf("2027") < 0) fail("keeper title missing season");
if (keep.includes("odds")) fail("keeper table picked up an odds chart");
const saved = fixture.REPORTS.best.TES;
delete fixture.REPORTS.best.TES;
context.REPORTS = fixture.REPORTS;
if (!context.REDRAW || typeof context.REDRAW.best !== "function") fail("redraw hook missing");
context.REDRAW.best();
const teMissing = has("best-t-te");
if (!teMissing.includes(">Weather<") || !teMissing.includes(">Rec yds line<") || !teMissing.includes(">Yahoo rank<")) fail("missing TES should still draw the tight end table");
if ((teMissing.match(/<tr>/g) || []).length !== 1) fail("missing TES should draw a header and no rows");
if (teMissing.includes("Harper Sample") || teMissing.includes("Jules Sample")) fail("missing TES leaked a tight end row");
fixture.REPORTS.best.TES = saved;
const old = JSON.parse(JSON.stringify(fixture.REPORTS.best));
["STARTERS", "BENCH", "WAIVER", "DEFENSE", "KICKERS", "QBS", "TES"].forEach(function (g) {
  (old[g] || []).forEach(function (r) { delete r.yh; });
});
context.REPORTS = { best: old };
context.REDRAW.best();
const oldStar = has("best-t-starters"), oldQb = has("best-t-qb"), oldTe = has("best-t-te");
if (!oldStar.includes(">Yahoo rank<") || !oldQb.includes(">Yahoo rank<") || !oldTe.includes(">Yahoo rank<")) fail("older payload should still draw the Yahoo rank column");
if (!oldStar.includes("\u2014") || oldStar.includes(">11<") || /pill[^>]*>11</.test(oldStar)) fail("older payload without yh should show a dash");
if (oldQb.includes(">QB2<") || oldTe.includes(">TE2<")) fail("older payload leaked a Yahoo rank");
const partial = JSON.parse(JSON.stringify(fixture.REPORTS.best));
partial.META = partial.META || {};
partial.META.sources = Object.assign({}, partial.META.sources || {}, { yahoo_experts: 4 });
context.REPORTS = { best: partial };
context.REDRAW.best();
const partStar = has("best-t-starters"), partDef = has("best-t-def"), partKick = has("best-t-kick"), partQb = has("best-t-qb"), partTe = has("best-t-te"), partFlex = has("best-t-flex"), partBench = has("best-t-bench"), partWaiver = has("best-t-waiver");
if (!partStar.includes(">Yahoo (4/5)<") || !partDef.includes(">Yahoo (4/5)<") || !partKick.includes(">Yahoo (4/5)<") || !partQb.includes(">Yahoo (4/5)<") || !partTe.includes(">Yahoo (4/5)<") || !partFlex.includes(">Yahoo (4/5)<") || !partBench.includes(">Yahoo (4/5)<") || !partWaiver.includes(">Yahoo (4/5)<")) fail("partial Yahoo expert count should show in the table header");
if (partStar.includes(">Yahoo rank<") || partFlex.includes(">Yahoo rank<") || partKick.includes(">Yahoo rank<")) fail("partial Yahoo header should replace Yahoo rank");
console.log("render ok: 10 kickers, waiver QBs, waiver TEs, weather column, Yahoo rank, lineup banner, keeper table, playoff SOS, trades, waivers");
