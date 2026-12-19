/* Playoff history and team playoff outlook, one league per data file
   (<key>-playoff-data.js, tools/playoffs.py). Rendered under Power Rankings. */
(function(){
function esc(s){return String(s==null?"":s).replace(/[&<>"]/g,function(c){return{"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;"}[c]})}
function f2(v){return (Math.round(v*100)/100).toFixed(2)}
function pill(t,c){return '<span class="pill '+c+'">'+t+'</span>'}
function rec(w,l,t){return w+"-"+l+(t?"-"+t:"")}
function seasonsText(seasons){if(!seasons||!seasons.length)return "";
var a=seasons.slice().sort();return a.length===1?a[0]:a[0]+"\u2013"+a[a.length-1]}
function sosTier(v){if(typeof v!=="number"||!isFinite(v))return "";
var n=Math.round(v*100)/100;return n>1?"success":n<1?"danger":"warning"}
function sosCell(v){if(typeof v!=="number"||!isFinite(v))return "\u2014";return pill(f2(v),sosTier(v))}

function historyCaption(H){
var seasons=H.seasons||[],pairs=H.pairs||[];
if(!seasons.length)return "This league is in its first season, so there is no playoff history yet.";
var span=seasonsText(seasons);
if(H.empty||!pairs.length)return "None of the current teams met in the "+span+" playoffs.";
var cap="Playoff games between current teams from "+span+", including the championship and the 3rd-place and 5th-place games. Names are the current team names.";
if(H.skipped&&H.skipped.length)cap+=" One earlier season could not be loaded.";
return cap}

function outlookCaption(O){
var used=O.used||"starters";
var who=used==="starters"?"current starters":"current starters, or the full roster when no starters are set";
var cap="Each number rates a team\u2019s "+who+" by the NFL opponents they face that week. It compares how many fantasy points those opponents have allowed to the same position this season with a typical NFL team. Above 1.00 is easier than average, 1.00 is average, and below 1.00 is harder. Overall averages Weeks 15\u201317. Teams are listed from the easiest overall slate to the hardest.";
var weeks=O.baseline_weeks||[];
if(weeks.length)cap+=" The comparison uses completed weeks "+weeks[0]+"\u2013"+weeks[weeks.length-1]+".";
cap+=" A starter with no NFL team is left out of that team\u2019s average.";
return cap}

function historySection(H){
if(!H)return "";
var T=H.teams||[],pairs=H.pairs||[];
var h='<section class="playoff-history"><h2>Head-to-head playoff history</h2><p class="cap">'+esc(historyCaption(H))+"</p>";
if(H.empty||!pairs.length){
h+="</section>";
return h}
h+='<p class="cap desk-only">Read across a row for that team\u2019s record against the team named at the top of the column. A dash means those two teams have not met in these playoffs.</p>';
h+='<p class="cap phone-only">Each team lists the current opponents it faced in these playoffs, with that team\u2019s record.</p>';
h+='<div class="scroll h2h-desk"><table class="grid h2h"><thead><tr><th class="row">Team</th>';
T.forEach(function(t){h+='<th class="col" title="'+esc(t.name)+'"><span>'+esc(t.name)+"</span></th>"});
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
h+='<div class="h2h-phone">';
var withGames=[],without=[];
T.forEach(function(row){
var opps=[];
T.forEach(function(col){
if(row.rid===col.rid)return;
var cell=recs[row.rid+"|"+col.rid];
if(cell)opps.push({name:col.name,rec:cell});
});
if(opps.length)withGames.push({name:row.name,opps:opps});
else without.push(row.name);
});
withGames.forEach(function(row){
h+='<div class="h2h-team"><div class="h2h-team-name">'+esc(row.name)+"</div><ul>";
row.opps.forEach(function(o){h+='<li><span class="rec">'+esc(o.rec)+"</span> vs "+esc(o.name)+"</li>"});
h+="</ul></div>"});
if(without.length){
h+='<details class="h2h-none"><summary>'+without.length+(without.length===1?" team has":" teams have")+" no playoff games against current teams</summary><p>"+without.map(esc).join(", ")+"</p></details>";
}
h+="</div>";
var games=[];
pairs.forEach(function(p){
(p.games||[]).forEach(function(g){
games.push({season:g.season,week:g.week,round:g.round,a:p.name_a,b:p.name_b,pa:g.pts_a,pb:g.pts_b});
})});
games.sort(function(x,y){return String(y.season).localeCompare(String(x.season))||(+y.week)-(+x.week)||String(x.a).localeCompare(String(y.a))});
h+='<div class="scroll mt"><table class="h2h-games"><thead><tr><th>When</th><th>Round</th><th>Result</th></tr></thead><tbody>';
games.forEach(function(g){
var result;
if(g.pa>g.pb)result="<b>"+esc(g.a)+"</b> beat "+esc(g.b)+' <span class="score">'+f2(g.pa)+"\u2013"+f2(g.pb)+"</span>";
else if(g.pb>g.pa)result="<b>"+esc(g.b)+"</b> beat "+esc(g.a)+' <span class="score">'+f2(g.pb)+"\u2013"+f2(g.pa)+"</span>";
else result=esc(g.a)+" tied "+esc(g.b)+' <span class="score">'+f2(g.pa)+"\u2013"+f2(g.pb)+"</span>";
h+="<tr><td>"+esc(g.season)+" Week "+esc(g.week)+"</td><td>"+esc(g.round)+'</td><td class="result">'+result+"</td></tr>";
});
h+="</tbody></table></div></section>";
return h}

function outlookSection(O){
if(!O||!O.teams||!O.teams.length)return "";
var weeks=O.weeks||[15,16,17],rows=O.teams;
var h='<section class="playoff-outlook"><h2>Playoff schedule outlook</h2><p class="cap">'+esc(outlookCaption(O))+"</p>";
h+='<div class="scroll"><table class="outlook"><thead><tr><th>Team</th>';
weeks.forEach(function(w){h+="<th>Week "+w+"</th>"});
h+="<th>Overall</th></tr></thead><tbody>";
rows.forEach(function(t){
h+='<tr><td class="nm">'+esc(t.name)+"</td>";
weeks.forEach(function(w){var v=t.weeks&&t.weeks[String(w)];h+='<td data-k="Week '+w+'">'+(typeof v==="number"?sosCell(v):"\u2014")+"</td>"});
h+='<td data-k="Overall">'+(typeof t.overall==="number"?sosCell(t.overall):"\u2014")+"</td></tr>";
});
h+="</tbody></table></div></section>";
return h}

window.buildPlayoffs=function(D){
if(!D)return "";
return historySection(D.history)+outlookSection(D.outlook);
};
})();
