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
T.forEach(function(t){h+='<th class="col" title="'+esc(t.name)+'"><span>'+esc(String(t.name).replace(/\u2019/g,"'"))+"</span></th>"});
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

function seedText(n){return n?n+" seed":""}
function who(side){
if(!side)return "\u2014";
var name=esc(side.name);
if(side.seed)name+=' <span class="seed">'+esc(seedText(side.seed))+"</span>";
if(side.current===false)name+=' <span class="seed">not in the league now</span>';
return name}

function countWord(n,one,many){return n+" "+(n===1?one:many)}
function recordLine(m){return m.wins+"-"+m.losses+" · "+countWord(m.titles,"title","titles")+" · "+countWord(m.finals,"final","finals")}
function pastLine(label,value){return '<div class="past-line"><span class="k">'+esc(label)+"</span> "+value+"</div>"}

function pastSection(P){
if(!P)return "";
var h='<section class="playoff-past"><h2>Past champions and playoff finishes</h2><p class="cap">'+esc(P.note||"")+"</p>";
if(P.empty||!(P.seasons||[]).length){
h+="</section>";
return h}
h+='<div class="scroll past-desk"><table class="past-finish"><thead><tr><th>Season</th><th>Champion</th><th>Runner-up</th><th>3rd place</th></tr></thead><tbody>';
(P.seasons||[]).forEach(function(s){
h+="<tr><td>"+esc(s.season)+"</td><td>"+who(s.champion)+"</td><td>"+who(s.runner_up)+"</td><td>"+who(s.third)+"</td></tr>";
});
h+='</tbody></table></div><div class="past-phone">';
(P.seasons||[]).forEach(function(s){
h+='<div class="past-item"><div class="past-when">'+esc(s.season)+"</div>";
h+=pastLine("Champion",who(s.champion))+pastLine("Runner-up",who(s.runner_up))+pastLine("3rd place",who(s.third));
h+="</div>";
});
h+="</div>";
h+='<h3 class="subh">Playoff record</h3><p class="cap">Playoff games, including the championship and the 3rd-place and 5th-place games. Managers are matched across seasons.</p>';
h+='<div class="scroll past-desk"><table class="past-record"><thead><tr><th>Team</th><th>Playoff record</th><th>Titles</th><th>Finals</th></tr></thead><tbody>';
(P.managers||[]).forEach(function(m){
h+="<tr><td class=\"nm\">"+esc(m.name)+"</td><td>"+m.wins+"-"+m.losses+"</td><td>"+m.titles+"</td><td>"+m.finals+"</td></tr>";
});
h+='</tbody></table></div><div class="past-phone">';
var played=[],idle=[];
(P.managers||[]).forEach(function(m){(m.wins||m.losses?played:idle).push(m)});
var shown=idle.length>1?played:(P.managers||[]);
shown.forEach(function(m){
h+='<div class="past-item"><div class="past-name">'+esc(m.name)+'</div><div class="past-line">'+esc(recordLine(m))+"</div></div>";
});
if(idle.length>1){
h+='<details class="h2h-none"><summary>'+idle.length+" teams have no past playoff games</summary><p>"+idle.map(function(m){return esc(m.name)}).join(", ")+"</p></details>";
}
h+="</div></section>";
return h}

function seedSection(P){
if(!P)return "";
var h='<section class="playoff-seeds"><h2>Seed history</h2>';
if(P.empty||!(P.seasons||[]).length){
h+='<p class="cap">'+esc(P.note||"This league is in its first season, so there is no past champion or seed history yet.")+"</p></section>";
return h}
var champs=(P.seasons||[]).filter(function(s){return s.champion&&s.champion.seed});
var bySeed={};
champs.forEach(function(s){bySeed[s.champion.seed]=(bySeed[s.champion.seed]||0)+1});
var bits=Object.keys(bySeed).sort(function(a,b){return a-b}).map(function(seed){
var n=bySeed[seed];
return "the "+seed+" seed "+(n===1?"once":n===2?"twice":n+" times");
});
var cap="Seeds are the regular-season order that year.";
if(bits.length)cap+=" Champions were "+bits.join(", ").replace(/, ([^,]*)$/, " and $1")+".";
var finals=(P.seasons||[]).filter(function(s){return s.runner_up&&s.runner_up.seed});
h+='<p class="cap">'+esc(cap)+"</p>";
h+='<div class="scroll past-desk"><table class="past-finish"><thead><tr><th>Season</th><th>Champion seed</th><th>Runner-up seed</th><th>Final</th></tr></thead><tbody>';
(P.seasons||[]).forEach(function(s){
var c=s.champion||{},r=s.runner_up||{};
h+="<tr><td>"+esc(s.season)+"</td><td>"+esc(c.seed?seedText(c.seed):"\u2014")+"</td><td>"+esc(r.seed?seedText(r.seed):"\u2014")+"</td><td>"+esc(c.name||"")+" beat "+esc(r.name||"")+"</td></tr>";
});
h+='</tbody></table></div><div class="past-phone">';
(P.seasons||[]).forEach(function(s){
var c=s.champion||{},r=s.runner_up||{};
h+='<div class="past-item"><div class="past-when">'+esc(s.season)+"</div>";
h+=pastLine("Champion seed",esc(c.seed?seedText(c.seed):"\u2014"))+pastLine("Runner-up seed",esc(r.seed?seedText(r.seed):"\u2014"));
h+=pastLine("Final",esc(c.name||"")+" beat "+esc(r.name||""))+"</div>";
});
h+="</div>";
var upsets=[];
(P.seasons||[]).forEach(function(s){(s.games||[]).forEach(function(g){if(g.upset)upsets.push({season:s.season,g:g})})});
h+='<h3 class="subh">Upsets</h3><p class="cap">An upset is a lower seed beating a higher seed in a playoff game, including the championship and placement games.</p>';
if(!upsets.length)h+='<p class="cap">No lower seed beat a higher seed in these playoffs.</p>';
else{
h+='<div class="scroll past-desk"><table class="past-upset"><thead><tr><th>When</th><th>Round</th><th>Result</th></tr></thead><tbody>';
upsets.forEach(function(u){
var g=u.g;
h+="<tr><td>"+esc(u.season)+" Week "+esc(g.week)+"</td><td>"+esc(g.round)+'</td><td class="result"><b>'+esc(g.winner.name)+"</b> ("+esc(seedText(g.winner.seed))+") beat "+esc(g.loser.name)+" ("+esc(seedText(g.loser.seed))+")</td></tr>";
});
h+='</tbody></table></div><div class="past-phone">';
upsets.forEach(function(u){
var g=u.g;
h+='<div class="past-item"><div class="past-when">'+esc(u.season)+" Week "+esc(g.week)+" · "+esc(g.round)+'</div><div class="past-result"><b>'+esc(g.winner.name)+"</b> ("+esc(seedText(g.winner.seed))+") beat "+esc(g.loser.name)+" ("+esc(seedText(g.loser.seed))+")</div></div>";
});
h+="</div>"}
h+="</section>";
return h}

function pct(v){if(typeof v!=="number"||!isFinite(v))return "\u2014";
if(v>=99.95)return ">99.9%";
if(v>0&&v<0.1)return "<0.1%";
return (Math.round(v*10)/10).toFixed(1)+"%"}
function outlookText(o){if(!o||typeof o.value!=="number")return "no rating";
var n=Math.round(o.value*100)/100;
return f2(n)+(n>1?" (easier)":n<1?" (harder)":" (average)")}
function starterLine(side){
var rows=(side&&side.starters&&side.starters.starters)||[];
if(!rows.length)return "Starter projections are not available.";
return rows.map(function(p){
var bit=esc(p.name)+(p.pos?" ("+esc(p.pos)+")":"");
if(typeof p.pts==="number"&&p.pts)bit+=" "+f2(p.pts)+" so far";
if(typeof p.proj==="number")bit+=", proj "+f2(p.proj);
return bit}).join("; ")}
function previewSection(P,league){
if(!P)return "";
var h='<section class="playoff-preview" id="playoff-preview"><h2>Matchup previews</h2>';
h+='<p class="cap">'+esc(P.note||"")+" "+esc(P.odds_note||"")+"</p>";
if(!P.started){h+="</section>";return h}
(P.games||[]).forEach(function(g){
h+='<article class="preview-game"><h3 class="subh">'+esc(g.round)+": "+esc(g.a.name)+" vs "+esc(g.b.name)+"</h3>";
if(g.live&&(typeof g.a.pts==="number"||typeof g.b.pts==="number"))
h+='<p class="preview-line"><span class="k">Score so far:</span> '+esc(g.a.name)+" "+f2(g.a.pts||0)+", "+esc(g.b.name)+" "+f2(g.b.pts||0)+"</p>";
if(g.decided&&g.winner)
h+='<p class="preview-line"><span class="k">Result:</span> '+esc(g.winner===g.a.rid?g.a.name:g.b.name)+" won</p>";
h+='<p class="preview-line"><span class="k">Title odds now:</span> '+esc(g.a.name)+" "+pct(g.a.title)+", "+esc(g.b.name)+" "+pct(g.b.title)+"</p>";
if(g.stake&&typeof g.stake.a_win==="number"){
h+='<p class="preview-line"><span class="k">If '+esc(g.a.name)+" wins:</span> "+esc(g.a.name)+" "+pct(g.stake.a_win)+", "+esc(g.b.name)+" "+pct(g.stake.b_loss)+"</p>";
h+='<p class="preview-line"><span class="k">If '+esc(g.b.name)+" wins:</span> "+esc(g.b.name)+" "+pct(g.stake.b_win)+", "+esc(g.a.name)+" "+pct(g.stake.a_loss)+"</p>";
}else if(g.stake&&g.stake.note)h+='<p class="preview-line"><span class="k">Title odds:</span> '+esc(g.stake.note)+"</p>";
var h2hNote=(g.h2h&&g.h2h.played)?(g.a.name+" is "+g.h2h.wins_a+"-"+g.h2h.wins_b+(g.h2h.ties?"-"+g.h2h.ties:"")+" against "+g.b.name+" in these playoffs."):((g.h2h&&g.h2h.note)||"These two teams have not met in the playoffs on record.");
h+='<p class="preview-line"><span class="k">Playoff meetings:</span> '+esc(h2hNote)+"</p>";
if(g.h2h&&g.h2h.games&&g.h2h.games.length){
h+='<ul class="preview-h2h">';
g.h2h.games.forEach(function(m){
var left=m.pts_a>m.pts_b?g.a.name:g.b.name;
h+="<li>"+esc(m.season)+" Week "+esc(m.week)+" "+esc(m.round)+": "+esc(left)+" "+f2(Math.max(m.pts_a,m.pts_b))+"\u2013"+f2(Math.min(m.pts_a,m.pts_b))+"</li>"});
h+="</ul>"}
h+='<p class="preview-line"><span class="k">Week '+esc(g.week)+" outlook:</span> "+esc(g.a.name)+" "+esc(outlookText(g.a.outlook))+", "+esc(g.b.name)+" "+esc(outlookText(g.b.outlook))+". Above 1.00 is easier.</p>";
h+='<p class="preview-line"><span class="k">'+esc(g.a.name)+" starters:</span> "+starterLine(g.a)+"</p>";
h+='<p class="preview-line"><span class="k">'+esc(g.b.name)+" starters:</span> "+starterLine(g.b)+"</p>";
h+="</article>"});
(P.unset||[]).forEach(function(u){h+='<p class="cap">'+esc(u.round)+": "+esc(u.note)+"</p>"});
if(P.byes&&P.byes.length){
h+='<p class="preview-line"><span class="k">Bye this round:</span> '+P.byes.map(function(t){
return esc(t.name)+" ("+pct(t.title)+" title odds)"}).join(", ")+".</p>"}
h+="</section>";
return h}
function starsSection(S){
if(!S)return "";
var h='<section class="playoff-stars" id="playoff-stars"><h2>Playoff stars</h2><p class="cap">'+esc(S.note||"")+"</p>";
if(S.games&&S.games.length){
h+='<div class="scroll"><table class="stars"><thead><tr><th>Player</th><th>Team</th><th>When</th><th>Points</th></tr></thead><tbody>';
S.games.forEach(function(r){
h+="<tr><td class=\"nm\">"+esc(r.name)+(r.pos?" ("+esc(r.pos)+")":"")+"</td><td>"+esc(r.team)+"</td><td>"+esc(r.season)+" Week "+esc(r.week)+" · "+esc(r.round)+"</td><td>"+f2(r.pts)+"</td></tr>"});
h+="</tbody></table></div>"}
if(S.title_runs&&S.title_runs.length){
h+='<h3 class="subh">Title-run leaders</h3><p class="cap">Starters who scored the most for that season\u2019s champion across the champion\u2019s playoff games.</p>';
h+='<div class="scroll"><table class="stars"><thead><tr><th>Season</th><th>Champion</th><th>Player</th><th>Playoff points</th></tr></thead><tbody>';
S.title_runs.forEach(function(run){
(run.leaders||[]).forEach(function(p,i){
h+="<tr><td>"+(i?"":esc(run.season))+"</td><td>"+(i?"":esc(run.team))+"</td><td class=\"nm\">"+esc(p.name)+(p.pos?" ("+esc(p.pos)+")":"")+"</td><td>"+f2(p.pts)+"</td></tr>"});
});
h+="</tbody></table></div>"}
h+="</section>";
return h}
function blunderSection(B){
if(!B)return "";
var h='<section class="playoff-blunders" id="playoff-blunders"><h2>Bench blunders</h2>';
h+='<h3 class="subh">Would have won with the best lineup</h3><p class="cap">'+esc(B.note_past||"")+"</p>";
if(B.past&&B.past.length){
h+='<div class="scroll"><table class="blunders"><thead><tr><th>When</th><th>Team</th><th>Opponent</th><th>Actual</th><th>Best lineup</th><th>Gap</th></tr></thead><tbody>';
B.past.forEach(function(r){
h+="<tr><td>"+esc(r.season)+" Week "+esc(r.week)+" · "+esc(r.round)+"</td><td class=\"nm\">"+esc(r.team)+"</td><td>"+esc(r.opp)+" "+f2(r.opp_pts)+"</td><td>"+f2(r.actual)+"</td><td>"+f2(r.opt)+"</td><td>"+f2(r.gap)+"</td></tr>"});
h+="</tbody></table></div>"}
else h+='<p class="cap">No completed playoff game on record flipped on the best legal lineup.</p>';
h+='<h3 class="subh">Points left on the bench</h3><p class="cap">'+esc(B.note_current||"")+"</p>";
if(B.current&&B.current.length){
h+='<div class="scroll"><table class="blunders"><thead><tr><th>When</th><th>Team</th><th>Opponent</th><th>Actual</th><th>Best lineup</th><th>Left on bench</th><th>Gap</th></tr></thead><tbody>';
B.current.forEach(function(r){
h+="<tr><td>"+esc(r.season)+" Week "+esc(r.week)+(r.live?" · in progress":"")+" · "+esc(r.round)+"</td><td class=\"nm\">"+esc(r.team)+"</td><td>"+esc(r.opp)+"</td><td>"+f2(r.actual)+"</td><td>"+f2(r.opt)+"</td><td>"+f2(r.left)+"</td><td>"+f2(r.gap)+"</td></tr>"});
h+="</tbody></table></div>"}
h+="</section>";
return h}
function cardsSection(D){
if(!D||!D.preview)return "";
var h='<section class="playoff-cards" id="playoff-cards"><h2>Shareable playoff cards</h2><p class="cap">Portrait cards for a group chat, drawn in this browser. Download a PNG or share it if the phone allows that.</p><div class="card-actions">';
(D.preview.games||[]).forEach(function(g,i){
h+='<button type="button" class="card-btn" data-card="game" data-i="'+i+'">Card: '+esc(g.a.name)+" vs "+esc(g.b.name)+"</button>"});
(D.odds||[]).forEach(function(t,i){
h+='<button type="button" class="card-btn" data-card="odds" data-i="'+i+'">Odds: '+esc(t.name)+"</button>"});
h+='</div><canvas id="playoff-card-canvas" class="card-canvas" width="1080" height="1350" hidden></canvas><p class="cap card-status" role="status"></p></section>';
return h}
function wrapText(ctx,text,x,y,max,lh,maxLines){
var words=String(text||"").split(" "),line="",n=0;
for(var i=0;i<words.length;i++){
var test=line?line+" "+words[i]:words[i];
if(ctx.measureText(test).width>max&&line){ctx.fillText(line,x,y);y+=lh;n++;line=words[i];if(n>=maxLines-1)break}
else line=test}
if(line&&n<maxLines)ctx.fillText(line,x,y);
return y+lh}
function drawCard(canvas,D,kind,i){
var ctx=canvas.getContext("2d"),W=1080,H=1350;
canvas.width=W;canvas.height=H;
ctx.fillStyle="#0f6b3f";ctx.fillRect(0,0,W,H);
ctx.fillStyle="#f5b800";ctx.fillRect(0,0,W,18);
ctx.fillStyle="#ffffff";
ctx.font="700 42px system-ui,sans-serif";
ctx.fillText(D.league||D.title||"Playoffs",64,90);
ctx.font="600 28px system-ui,sans-serif";
ctx.fillStyle="#d9f3e2";
var y=150;
if(kind==="game"){
var g=(D.preview.games||[])[i];
if(!g)return;
ctx.fillStyle="#ffffff";ctx.font="700 36px system-ui,sans-serif";
y=wrapText(ctx,g.round+" · Week "+g.week,64,y,952,44,2);
ctx.font="700 48px system-ui,sans-serif";
y=wrapText(ctx,g.a.name,64,y+10,952,56,2);
ctx.font="600 28px system-ui,sans-serif";ctx.fillStyle="#d9f3e2";
ctx.fillText("Title odds "+pct(g.a.title),64,y);y+=50;
ctx.fillStyle="#ffffff";ctx.font="700 48px system-ui,sans-serif";
y=wrapText(ctx,"vs "+g.b.name,64,y,952,56,2);
ctx.font="600 28px system-ui,sans-serif";ctx.fillStyle="#d9f3e2";
ctx.fillText("Title odds "+pct(g.b.title),64,y);y+=56;
ctx.fillStyle="#ffffff";ctx.font="500 28px system-ui,sans-serif";
if(g.stake&&typeof g.stake.a_win==="number"){
y=wrapText(ctx,"If "+g.a.name+" wins: "+pct(g.stake.a_win)+" / "+pct(g.stake.b_loss),64,y,952,36,2);
y=wrapText(ctx,"If "+g.b.name+" wins: "+pct(g.stake.b_win)+" / "+pct(g.stake.a_loss),64,y,952,36,2)}
var h2hCard=(g.h2h&&g.h2h.played)?(g.a.name+" is "+g.h2h.wins_a+"-"+g.h2h.wins_b+" against "+g.b.name+" in these playoffs."):((g.h2h&&g.h2h.note)||"");
y=wrapText(ctx,h2hCard,64,y+8,952,36,2);
y=wrapText(ctx,"Outlook: "+g.a.name+" "+outlookText(g.a.outlook)+"; "+g.b.name+" "+outlookText(g.b.outlook),64,y,952,36,3);
y=wrapText(ctx,g.a.name+": "+(((g.a.starters||{}).starters)||[]).map(function(p){return p.name+(typeof p.proj==="number"?" "+f2(p.proj):"")}).join(", "),64,y+8,952,36,3);
wrapText(ctx,g.b.name+": "+(((g.b.starters||{}).starters)||[]).map(function(p){return p.name+(typeof p.proj==="number"?" "+f2(p.proj):"")}).join(", "),64,y,952,36,3);
}else{
var t=(D.odds||[])[i];
if(!t)return;
ctx.fillStyle="#ffffff";ctx.font="700 52px system-ui,sans-serif";
y=wrapText(ctx,t.name,64,180,952,60,3);
ctx.font="700 72px system-ui,sans-serif";ctx.fillStyle="#f5b800";
ctx.fillText(pct(t.title),64,y+40);
ctx.fillStyle="#ffffff";ctx.font="500 32px system-ui,sans-serif";
ctx.fillText("chance to win the title",64,y+100);
}
ctx.fillStyle="#d9f3e2";ctx.font="500 24px system-ui,sans-serif";
ctx.fillText("Fantasy home base",64,H-56);
}
function downloadCard(canvas,name){
canvas.toBlob(function(blob){
if(!blob)return;
var a=document.createElement("a");
a.href=URL.createObjectURL(blob);a.download=name;a.click();
setTimeout(function(){URL.revokeObjectURL(a.href)},1000);
},"image/png")}
window.bindPlayoffCards=function(root,D){
if(!root||!D)return;
var canvas=root.querySelector("#playoff-card-canvas")||document.getElementById("playoff-card-canvas");
var status=root.querySelector(".card-status");
if(!canvas)return;
root.querySelectorAll(".card-btn").forEach(function(btn){
btn.onclick=function(){
var kind=btn.getAttribute("data-card"),i=+btn.getAttribute("data-i");
drawCard(canvas,D,kind,i);
canvas.hidden=false;
var fileName=((D.key||"playoff")+"-"+(kind==="game"?"matchup":"odds")+"-"+(i+1)+".png");
if(canvas.toBlob&&navigator.share&&navigator.canShare){
canvas.toBlob(function(blob){
var file=new File([blob],fileName,{type:"image/png"});
if(navigator.canShare({files:[file]})){
navigator.share({files:[file],title:D.league||"Playoff card"}).catch(function(){downloadCard(canvas,fileName)});
}else downloadCard(canvas,fileName);
},"image/png");
}else downloadCard(canvas,fileName);
if(status)status.textContent="Card ready. If it did not download, use the image below.";
}})}
window.buildPlayoffs=function(D){
if(!D)return "";
return previewSection(D.preview,D.league)+cardsSection(D)+historySection(D.history)+pastSection(D.past)+seedSection(D.past)+outlookSection(D.outlook)+starsSection(D.stars)+blunderSection(D.blunders);
};
})();
