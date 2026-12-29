/* Shared report renderer. Each league file sets window.REPORTS[key] = {STARTERS, BENCH, WAIVER, DEFENSE, KICKERS, QBS, TES, KEEPERS}; call initReport(key). KEEPERS is Best League and Oopsilons only. TES is optional on older payloads. */
(function(){
var COLS=["Slot","Player","Pos","Opponent","Prop-implied pts","Sleeper proj","FP rank","Yahoo rank","Status","Rush yds line","Rec yds line","Rec line","Anytime TD (DK)","Weather","Playoff SOS"];
var DCOLS=["Slot","Player","Pos","Opponent","Prop-implied pts","Sleeper proj","FP rank","Yahoo rank","Status","Opp implied total","Game total (O/U)","Spread","Weather","Playoff SOS"];
var KCOLS=["Slot","Player","Pos","Opponent","Prop-implied pts","Sleeper proj","FP rank","Yahoo rank","Status","FG made","Kicking pts","Weather","Playoff SOS"];
var QCOLS=["Slot","Player","Pos","Opponent","Prop-implied pts","Sleeper proj","FP rank","Yahoo rank","Status","Pass yds line","Pass TD line","Rush yds line","Int line","Anytime TD (DK)","Weather","Playoff SOS"];
var SLOT={BN:"Bench",WAIVER:"FA"};
var YH_HEAD="Yahoo rank";
function yhCols(cols){return cols.map(function(c){return c==="Yahoo rank"?YH_HEAD:c})}
function yhHead(M){var n=M&&M.sources&&M.sources.yahoo_experts;n=typeof n==="number"?n:parseInt(n,10);if(n>=1&&n<5)return "Yahoo ("+n+"/5)";return "Yahoo rank"}
function esc(s){return String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;")}
function pill(t,c){return '<span class="pill '+c+'">'+esc(t)+'</span>'}
function byPP(a,b){var x=(b.pp==null?-1:b.pp)-(a.pp==null?-1:a.pp);return x||b.pn-a.pn}
function tiersBy(items,val,asc){var r=items.filter(function(x){return val(x.p)!==null}).sort(function(a,b){return asc?val(a.p)-val(b.p):val(b.p)-val(a.p)});var n=r.length,m={};r.forEach(function(x,i){m[x.p.name]=i<n/3?"success":i<2*n/3?"warning":"danger"});return m}
function ppVal(p){return p.pp}
function fpVal(p){return /^\d+$/.test(String(p.fp))?parseInt(p.fp,10):null}
function yhVal(p){return /^\d+$/.test(String(p.yh||""))?parseInt(p.yh,10):null}
function rankCell(v,m,name){var t=v||"\u2014";return m&&m[name]?pill(t,m[name]):esc(t)}
function tiers(items){return tiersBy(items,ppVal,false)}
function statusCell(s){if(s==="Healthy")return pill(s,"success");if(s==="Questionable"||s==="Bye"||s==="Doubtful")return pill(s,"warning");if(s==="IR"||s==="Out"||s==="Suspended"||s==="PUP")return pill(s,"danger");if(s==="Played")return pill(s,"accent");return pill(s,"neutral")}
function projCell(p){if(p.pp===null)return esc(p.proj)+" (\u2014)";var d=Math.round((parseFloat(p.pp.toFixed(1))-p.pn)*10)/10;var x=d>0?"+"+d.toFixed(1):d<0?"-"+Math.abs(d).toFixed(1):"0.0";return esc(p.proj)+" ("+x+")"}
function wxCell(p){return esc(p.wx||"\u2014")}
function sosVal(p){return typeof p.sos==="number"&&isFinite(p.sos)?p.sos:null}
function sosCell(p,m){var v=sosVal(p);if(v===null)return "\u2014";var t=m&&m[p.name];var s=v.toFixed(2);return t?pill(s,t):esc(s)}
function tr(cells,cols){var w=cols.indexOf("Weather");return "<tr>"+cells.map(function(c,i){return "<td"+(i===w?' class="wx"':"")+">"+c+"</td>"}).join("")+"</tr>"}
function table(items){var tm=tiers(items),fm=tiersBy(items,fpVal,true),ym=tiersBy(items,yhVal,true),sm=tiersBy(items,sosVal,false);var h="<table><thead><tr>"+yhCols(COLS).map(function(c){return"<th>"+esc(c)+"</th>"}).join("")+"</tr></thead><tbody>";
items.forEach(function(it){var p=it.p,t=tm[p.name];var pp=(p.pp===null||!t)?"\u2014":pill(p.pp.toFixed(1),t);var td=p.atd==="\u2014"?"\u2014":p.atdr?p.atd+" ("+p.atdr+")":p.atd;
var cells=[esc(it.label),esc(p.name+" \u00b7 "+p.team),esc(p.pos),esc(p.opp),pp,projCell(p),rankCell(p.fp,fm,p.name),rankCell(p.yh,ym,p.name),statusCell(p.status),esc(p.rush),esc(p.rec),esc(p.recs),esc(td),wxCell(p),sosCell(p,sm)];
h+=tr(cells,COLS)});
return h+"</tbody></table>"}
function dfpVal(p){var m=/^DEF(\d+)$/.exec(String(p.fp));return m?parseInt(m[1],10):null}
function dyhVal(p){var m=/^DEF(\d+)$/.exec(String(p.yh||""));return m?parseInt(m[1],10):null}
function num1(v){return v==null?"\u2014":(Math.round(v*10)/10).toFixed(1)}
function spreadTxt(v){return v==null?"\u2014":v===0?"PK":(v>0?"+":"")+v}
function dtable(items){var tm=tiersBy(items,ppVal,false),fm=tiersBy(items,dfpVal,true),ym=tiersBy(items,dyhVal,true),sm=tiersBy(items,sosVal,false);var h="<table><thead><tr>"+yhCols(DCOLS).map(function(c){return"<th>"+esc(c)+"</th>"}).join("")+"</tr></thead><tbody>";
items.forEach(function(it){var p=it.p,t=tm[p.name];var pp=(p.pp==null||!t)?"\u2014":pill(p.pp.toFixed(1),t);
var cells=[esc(it.label),esc(p.name+" \u00b7 "+p.team),esc(p.pos),esc(p.opp),pp,projCell(p),rankCell(p.fp,fm,p.name),rankCell(p.yh,ym,p.name),statusCell(p.status),num1(p.opptot),num1(p.total),spreadTxt(p.spread),wxCell(p),sosCell(p,sm)];
h+=tr(cells,DCOLS)});
return h+"</tbody></table>"}
function kfpVal(p){var m=/^K(\d+)$/.exec(String(p.fp||""));return m?parseInt(m[1],10):null}
function kyhVal(p){var m=/^K(\d+)$/.exec(String(p.yh||""));return m?parseInt(m[1],10):null}
function ktable(items){var tm=tiersBy(items,ppVal,false),fm=tiersBy(items,kfpVal,true),ym=tiersBy(items,kyhVal,true),sm=tiersBy(items,sosVal,false);var h="<table><thead><tr>"+yhCols(KCOLS).map(function(c){return"<th>"+esc(c)+"</th>"}).join("")+"</tr></thead><tbody>";
items.forEach(function(it){var p=it.p,t=tm[p.name];var pp=(p.pp==null||!t)?"\u2014":pill(p.pp.toFixed(1),t);
var cells=[esc(it.label),esc(p.name+" \u00b7 "+p.team),esc(p.pos),esc(p.opp),pp,projCell(p),rankCell(p.fp,fm,p.name),rankCell(p.yh,ym,p.name),statusCell(p.status),esc(p.fg||"\u2014"),esc(p.kp||"\u2014"),wxCell(p),sosCell(p,sm)];
h+=tr(cells,KCOLS)});
return h+"</tbody></table>"}
function kickItems(rows){var L={K:"Starter",BN:"Bench",WAIVER:"FA"};return (rows||[]).map(function(p){return{p:p,label:L[p.slot]||p.slot}})}
function qfpVal(p){var m=/^QB(\d+)$/.exec(String(p.fp||""));return m?parseInt(m[1],10):null}
function qyhVal(p){var m=/^QB(\d+)$/.exec(String(p.yh||""));return m?parseInt(m[1],10):null}
function qtable(items){var tm=tiersBy(items,ppVal,false),fm=tiersBy(items,qfpVal,true),ym=tiersBy(items,qyhVal,true),sm=tiersBy(items,sosVal,false);var h="<table><thead><tr>"+yhCols(QCOLS).map(function(c){return"<th>"+esc(c)+"</th>"}).join("")+"</tr></thead><tbody>";
items.forEach(function(it){var p=it.p,t=tm[p.name];var pp=(p.pp==null||!t)?"\u2014":pill(p.pp.toFixed(1),t);var td=p.atd==="\u2014"||!p.atd?"\u2014":p.atdr?p.atd+" ("+p.atdr+")":p.atd;
var cells=[esc(it.label),esc(p.name+" \u00b7 "+p.team),esc(p.pos),esc(p.opp),pp,projCell(p),rankCell(p.fp,fm,p.name),rankCell(p.yh,ym,p.name),statusCell(p.status),esc(p.py||"\u2014"),esc(p.pt||"\u2014"),esc(p.rush||"\u2014"),esc(p.ints||"\u2014"),esc(td),wxCell(p),sosCell(p,sm)];
h+=tr(cells,QCOLS)});
return h+"</tbody></table>"}
function qbItems(rows){var L={QB:"Starter",BN:"Bench",WAIVER:"FA"};return (rows||[]).map(function(p){return{p:p,label:L[p.slot]||p.slot}})}
var TCOLS=["Slot","Player","Pos","Opponent","Prop-implied pts","Sleeper proj","FP rank","Yahoo rank","Status","Rush yds line","Rec yds line","Rec line","Anytime TD (DK)","Weather","Playoff SOS"];
function tfpVal(p){var m=/^TE(\d+)$/.exec(String(p.fp||""));return m?parseInt(m[1],10):null}
function tyhVal(p){var m=/^TE(\d+)$/.exec(String(p.yh||""));return m?parseInt(m[1],10):null}
function ttable(items){var tm=tiersBy(items,ppVal,false),fm=tiersBy(items,tfpVal,true),ym=tiersBy(items,tyhVal,true),sm=tiersBy(items,sosVal,false);var h="<table><thead><tr>"+yhCols(TCOLS).map(function(c){return"<th>"+esc(c)+"</th>"}).join("")+"</tr></thead><tbody>";
items.forEach(function(it){var p=it.p,t=tm[p.name];var pp=(p.pp==null||!t)?"\u2014":pill(p.pp.toFixed(1),t);var td=p.atd==="\u2014"||!p.atd?"\u2014":p.atdr?p.atd+" ("+p.atdr+")":p.atd;
var cells=[esc(it.label),esc(p.name+" \u00b7 "+p.team),esc(p.pos),esc(p.opp),pp,projCell(p),rankCell(p.fp,fm,p.name),rankCell(p.yh,ym,p.name),statusCell(p.status),esc(p.rush||"\u2014"),esc(p.rec||"\u2014"),esc(p.recs||"\u2014"),esc(td),wxCell(p),sosCell(p,sm)];
h+=tr(cells,TCOLS)});
return h+"</tbody></table>"}
function teItems(rows){var L={TE:"Starter",FLEX:"Starter",BN:"Bench",WAIVER:"FA"};return (rows||[]).map(function(p){return{p:p,label:L[p.slot]||p.slot}})}
var PCOLS=["#","Player","Pos","Owner","Cost","How","Years left","ROS","2026 pts","Value"];
function signed1(v){var n=Math.round(v*10)/10;if(n===0)n=0;return (n>0?"+":"")+n.toFixed(1)}
function ptsText(p){if(p.pts==null)return "\u2014";var t=(Math.round(p.pts*10)/10).toFixed(1);return p.prank?t+" \u00b7 "+p.prank:t}
function rosText(p){if(p.ros==null&&!p.prosr)return "\u2014";if(p.prosr&&p.ros!=null)return esc(p.prosr)+" ("+esc(p.ros)+")";if(p.prosr)return esc(p.prosr);return esc(p.ros)}
function yearsText(p){var n=p.years_left;if(n!==0&&n!==1&&n!==2)return "\u2014";return esc(n)}
function keepTable(rows){var n=rows.length,h="<table><thead><tr>"+PCOLS.map(function(c){return"<th>"+esc(c)+"</th>"}).join("")+"</tr></thead><tbody>";
rows.forEach(function(p,i){var band=i<n/3?"success":i<2*n/3?"warning":"danger";
var who=esc(p.nfl?p.name+" \u00b7 "+p.nfl:p.name);
var val=p.value==null?"\u2014":pill(signed1(p.value),band);
var cells=[esc(p.rk),who,esc(p.pos||"\u2014"),esc(p.owner||"\u2014"),esc(p.cost==null?"\u2014":p.cost),esc(p.how||"\u2014"),yearsText(p),rosText(p),ptsText(p),val];
h+="<tr>"+cells.map(function(c){return "<td>"+c+"</td>"}).join("")+"</tr>"});
return h+"</tbody></table>"}
function tradeHtml(M){var T=M&&M.trades;if(!T)return '<p class="cap">Trade targets are not in this snapshot.</p>';
if(!T.positions||!T.positions.length)return '<p class="cap">'+esc(T.note||"No thin position.")+'</p>';
var h='<p class="cap">'+esc(T.team||"Your team")+' is short where another team has a spare. Starter-quality is a '+esc(T.source||"rank")+' at or better than one player per starting slot across the league. Candidates are the extra players, not the ones that team needs to start.</p>';
T.positions.forEach(function(p){h+='<h3>'+esc(p.pos)+': '+p.have+' of '+p.need+'</h3>';
if(p.yours&&p.yours.length)h+='<p class="cap">Yours: '+p.yours.map(function(y){return esc(y.name)+(y.rank!=null?" "+esc(p.pos)+y.rank:"")+(y.startable?"":" (not starter-quality)")}).join(", ")+'</p>';
if(!p.teams||!p.teams.length){h+='<p class="cap">No other team has a spare starter-quality '+esc(p.pos)+'.</p>';return}
h+='<div class="scroll"><table><thead><tr><th>Team</th><th>Starter-quality</th><th>Candidates</th></tr></thead><tbody>';
p.teams.forEach(function(t){var c=(t.candidates||[]).map(function(x){return esc(x.name)+" ("+esc(p.pos)+x.rank+(x.nfl?", "+esc(x.nfl):"")+")"}).join(", ");
h+='<tr><td>'+esc(t.name)+'</td><td>'+t.have+'</td><td>'+(c||"\u2014")+'</td></tr>'});
h+='</tbody></table></div>'});
return h}
function faabHtml(M){var W=M&&M.waivers;if(!W||!W.rows)return '<p class="cap">Waiver standings are not in this snapshot.</p>';
if(W.mode==="faab"){var h='<p class="cap">FAAB left is the league budget ('+esc(W.budget)+') minus the budget already used. This is the number Sleeper reports.</p><div class="scroll"><table><thead><tr><th>Team</th><th>Manager</th><th>Used</th><th>Left</th></tr></thead><tbody>';
W.rows.forEach(function(r){h+='<tr'+(r.you?' class="you"':'')+'><td>'+esc(r.name)+(r.you?' (you)':'')+'</td><td>'+esc(r.user||"")+'</td><td>'+esc(r.used==null?"\u2014":r.used)+'</td><td>'+esc(r.remaining==null?"\u2014":r.remaining)+'</td></tr>'});
return h+'</tbody></table></div>'}
var h='<p class="cap">Waiver priority. 1 is the first claim. This league does not use FAAB.</p><div class="scroll"><table><thead><tr><th>Priority</th><th>Team</th><th>Manager</th></tr></thead><tbody>';
W.rows.forEach(function(r){h+='<tr'+(r.you?' class="you"':'')+'><td>'+esc(r.priority==null?"\u2014":r.priority)+'</td><td>'+esc(r.name)+(r.you?' (you)':'')+'</td><td>'+esc(r.user||"")+'</td></tr>'});
return h+'</tbody></table></div>'}
function defItems(rows){var L={DEF:"Starter",BN:"Bench",WAIVER:"FA"};var mine=rows.filter(function(p){return p.slot!=="WAIVER"}).sort(byPP),fa=rows.filter(function(p){return p.slot==="WAIVER"}).sort(byPP);
return mine.concat(fa).map(function(p){return{p:p,label:L[p.slot]||p.slot}})}
window.initReport=function(key){
function D(){return window.REPORTS[key]}
function $(id){return document.getElementById(key+"-"+id)}
function lab(s){return SLOT[s]||s}
var view="Flex candidates",sort="Prop-implied pts";
function flexItems(){var all=[],STARTERS=D().STARTERS,BENCH=D().BENCH,WAIVER=D().WAIVER;STARTERS.forEach(function(p){if(p.pos==="RB"||p.pos==="WR"||p.pos==="TE")all.push({it:{p:p,label:p.slot==="FLEX"?"Current FLEX":"Starter "+lab(p.slot)},cand:p.slot==="FLEX"})});
BENCH.forEach(function(p){if(p.pn>0)all.push({it:{p:p,label:"Bench"},cand:true})});
WAIVER.forEach(function(p){all.push({it:{p:p,label:"FA"},cand:true})});
var rows=all.filter(function(x){return view==="All skill players"||x.cand}).map(function(x){return x.it});
function k(x){return sort==="Sleeper proj"?x.p.pn:sort==="Rec line"?(parseFloat(x.p.recs)||-1):(x.p.pp==null?-1:x.p.pp)}
return rows.sort(function(a,b){return k(b)-k(a)})}
function seg(id,opts,get,set){var el=$(id);el.innerHTML="";opts.forEach(function(o){var b=document.createElement("button");b.type="button";b.textContent=o;b.setAttribute("aria-pressed",get()===o);b.onclick=function(){set(o);render()};el.appendChild(b)})}
function render(){
YH_HEAD=yhHead(D().META);
seg("seg-view",["Flex candidates","All skill players"],function(){return view},function(v){view=v});
seg("seg-sort",["Prop-implied pts","Sleeper proj","Rec line"],function(){return sort},function(v){sort=v});
$("t-flex").innerHTML=table(flexItems())}
function text(){var M=D().META;if(!M)return;
function set(id,t){var e=$(id);if(e)e.textContent=t}
function list(id,items){var e=$(id);if(!e)return;e.innerHTML="";items.forEach(function(t){var li=document.createElement("li");li.textContent=t;e.appendChild(li)})}
set("title",M.title);set("asof",M.asof);set("wcap",M.wcap);set("week","Week "+M.week+" (latest)");
var lu=$("lineup"),a=$("asof");if(!lu&&a&&M.lineup){lu=document.createElement("p");lu.id=key+"-lineup";a.parentNode.insertBefore(lu,a.nextSibling)}
if(lu){var L=M.lineup;if(!L){lu.hidden=true}else{lu.hidden=false;var bad=(L.swaps||[]).concat(L.issues||[]);lu.className="lineup "+(bad.length?"danger":"success");
lu.textContent=bad.length?"Lineup not optimal: "+bad.join("; ")+".":"Lineup optimal"}}
list("quick",M.quick||[]);list("notes",M.notes||[]);
var dl=$("setup");if(dl){dl.innerHTML="";(M.setup||[]).forEach(function(r){var dt=document.createElement("dt"),dd=document.createElement("dd");dt.textContent=r[0];if(r[2]){dd.innerHTML=pill(r[1],"accent")}else dd.textContent=r[1];dl.appendChild(dt);dl.appendChild(dd)})}
var ht=$("keep-title"),K=M.keepers||{};if(ht&&K.for_season)ht.textContent="Top keepers for "+K.for_season;
var foot=$("keep-foot");if(foot){foot.innerHTML="";var items=(K.notes||[]).slice();var inn=K.ineligible||[];
if(inn.length)items.push("Ineligible (kept in both of the previous two seasons): "+inn.map(function(p){return p.name+" ("+(p.pos||"\u2014")+", "+(p.owner||"\u2014")+")"}).join("; ")+".");
var early=K.early||[];
if(early.length)items.push("Ineligible (drafted in the 1st or 2nd round): "+early.map(function(p){return p.name+" ("+(p.pos||"\u2014")+", "+(p.owner||"\u2014")+", round "+p.round+")"}).join("; ")+".");
var src=M.sources||{};if(src.ros_asof)items.push("FantasyPros rest-of-season ranks as of "+src.ros_asof+".");
foot.hidden=!items.length;items.forEach(function(t){var li=document.createElement("li");li.textContent=t;foot.appendChild(li)})}
if(document.body.getAttribute("data-report")===key)document.title=M.title}
function draw(){var d=D(),STARTERS=d.STARTERS,BENCH=d.BENCH,WAIVER=d.WAIVER;YH_HEAD=yhHead(d.META);text();
$("t-starters").innerHTML=table(STARTERS.map(function(p){return{p:p,label:lab(p.slot)}}));
$("t-bench").innerHTML=table(BENCH.slice().sort(byPP).map(function(p){return{p:p,label:"Bench"}}));
$("t-waiver").innerHTML=table(WAIVER.slice().sort(byPP).map(function(p){return{p:p,label:"FA"}}));
var dt=$("t-def");if(dt)dt.innerHTML=dtable(defItems(d.DEFENSE||[]));
var kt=$("t-kick");if(kt)kt.innerHTML=ktable(kickItems(d.KICKERS||[]));
var qt=$("t-qb");if(qt)qt.innerHTML=qtable(qbItems(d.QBS||[]));
var tt=$("t-te");if(tt)tt.innerHTML=ttable(teItems(d.TES||[]));
var pk=$("t-keep");if(pk){var kr=d.KEEPERS||[];pk.innerHTML=kr.length?keepTable(kr):'<p class="cap">No keeper values this week.</p>'}
var tr=$("t-trade");if(tr)tr.innerHTML=tradeHtml(d.META);
var fb=$("t-faab");if(fb)fb.innerHTML=faabHtml(d.META);
render()}
window.REDRAW=window.REDRAW||{};window.REDRAW[key]=draw;
draw();
};
})();
