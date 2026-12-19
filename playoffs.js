/* Playoff history and team playoff SOS, one league per data file
   (<key>-playoff-data.js, tools/playoffs.py). Rendered under Power Rankings. */
(function(){
function esc(s){return String(s==null?"":s).replace(/[&<>"]/g,function(c){return{"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;"}[c]})}
function f2(v){return (Math.round(v*100)/100).toFixed(2)}
function pill(t,c){return '<span class="pill '+c+'">'+t+'</span>'}
function tiers(vals,good){var idx=vals.map(function(v,i){return i}).sort(function(a,b){return good?vals[b]-vals[a]:vals[a]-vals[b]});
var n=vals.length,out=[];idx.forEach(function(i,r){out[i]=r<Math.round(n/3)?"success":r<Math.round(2*n/3)?"warning":"danger"});
vals.forEach(function(v,i){vals.forEach(function(w,j){if(v===w&&rk(out[j])<rk(out[i]))out[i]=out[j]})});return out}
function rk(c){return c==="success"?0:c==="warning"?1:2}
function rec(w,l,t){return w+"-"+l+(t?"-"+t:"")}
function shortName(nm){var s=String(nm||"");return s.length>12?s.slice(0,11)+"\u2026":s}
function seasonsText(seasons){if(!seasons||!seasons.length)return "";
var a=seasons.slice().sort();return a.length===1?a[0]:a[0]+"\u2013"+a[a.length-1]}
function sosCell(v,tier){if(typeof v!=="number"||!isFinite(v))return "\u2014";return pill(f2(v),tier)}

function historySection(H){
if(!H)return "";
var T=H.teams||[],pairs=H.pairs||[],byRid={},byUid={};
T.forEach(function(t){byRid[t.rid]=t});
(pairs||[]).forEach(function(p){byUid[p.uid_a]=p.rid_a;byUid[p.uid_b]=p.rid_b});
var h='<section><h2>Head-to-head playoff history</h2><p class="cap">'+esc(H.note||"")+(H.seasons&&H.seasons.length?" Seasons covered: "+esc(seasonsText(H.seasons))+".":"")+"</p>";
if(H.empty||!pairs.length){
if(H.seasons&&H.seasons.length)h+='<p class="cap">No current managers have met in those playoffs.</p>';
h+="</section>";
return h}
h+='<div class="scroll"><table class="grid"><thead><tr><th>Team</th>';
T.forEach(function(t){h+='<th title="'+esc(t.name)+'">'+esc(shortName(t.name))+"</th>"});
h+="</tr></thead><tbody>";
var recs={};
pairs.forEach(function(p){
recs[p.rid_a+"|"+p.rid_b]=rec(p.wins_a,p.wins_b,p.ties);
recs[p.rid_b+"|"+p.rid_a]=rec(p.wins_b,p.wins_a,p.ties);
});
T.forEach(function(row){
h+='<tr><td class="nm">'+esc(row.name)+"</td>";
T.forEach(function(col){
if(row.rid===col.rid){h+='<td class="own">\u2014</td>';return}
var cell=recs[row.rid+"|"+col.rid];
h+="<td>"+(cell||"\u2014")+"</td>";
});
h+="</tr>"});
h+="</tbody></table></div>";
h+='<div class="scroll mt"><table><thead><tr><th>Managers</th><th>Record</th><th>Games</th></tr></thead><tbody>';
pairs.forEach(function(p){
var games=(p.games||[]).map(function(g){
return esc(g.season)+" Week "+g.week+" "+esc(g.round)+" "+f2(g.pts_a)+"\u2013"+f2(g.pts_b);
}).join("; ");
h+="<tr><td>"+esc(p.name_a)+" vs "+esc(p.name_b)+"</td><td>"+rec(p.wins_a,p.wins_b,p.ties)+"</td><td class=\"games\">"+games+"</td></tr>";
});
h+="</tbody></table></div></section>";
return h}

function outlookSection(O){
if(!O||!O.teams||!O.teams.length)return "";
var weeks=O.weeks||[15,16,17],rows=O.teams;
var overall=rows.map(function(t){return typeof t.overall==="number"?t.overall:0});
var tO=tiers(overall,true);
var weekTiers={};
weeks.forEach(function(w){weekTiers[w]=tiers(rows.map(function(t){var v=t.weeks&&t.weeks[String(w)];return typeof v==="number"?v:0}),true)});
var base=(O.baseline_weeks&&O.baseline_weeks.length)?" Baseline weeks: "+O.baseline_weeks[0]+"\u2013"+O.baseline_weeks[O.baseline_weeks.length-1]+".":"";
var h='<section><h2>Playoff schedule outlook</h2><p class="cap">'+esc(O.note||"")+" Averaged over current "+esc(O.used||"starters")+"."+esc(base)+" Sorted easiest overall first.</p>";
h+='<div class="scroll"><table><thead><tr><th>Team</th>';
weeks.forEach(function(w){h+="<th>Week "+w+"</th>"});
h+="<th>Overall</th></tr></thead><tbody>";
rows.forEach(function(t,i){
h+="<tr><td>"+esc(t.name)+"</td>";
weeks.forEach(function(w){var v=t.weeks&&t.weeks[String(w)];h+="<td>"+(typeof v==="number"?sosCell(v,weekTiers[w][i]):"\u2014")+"</td>"});
h+="<td>"+(typeof t.overall==="number"?sosCell(t.overall,tO[i]):"\u2014")+"</td></tr>";
});
h+="</tbody></table></div></section>";
return h}

window.buildPlayoffs=function(D){
if(!D)return "";
return historySection(D.history)+outlookSection(D.outlook);
};
})();
