/* "Podcast: Power Rankings", one league per data file (<key>-power-data.js, tools/power.py --league KEY).
   Rendered by initPodcast in podcast.js. The hourly update and "Refresh everything" do not touch it.
   Refresh on this tab runs the rankings workflow for all four leagues. */
(function(){
function esc(s){return String(s==null?"":s).replace(/[&<>"]/g,function(c){return{"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;"}[c]})}
function f1(v){return (Math.round(v*10)/10).toFixed(1)}
function pc(v){return v>=99.95?">99.9%":v>0&&v<0.1?"<0.1%":f1(v)+"%"}
function pill(t,c){return '<span class="pill '+c+'">'+t+'</span>'}
function tiers(vals,good){var idx=vals.map(function(v,i){return i}).sort(function(a,b){return good?vals[b]-vals[a]:vals[a]-vals[b]});
var n=vals.length,out=[];idx.forEach(function(i,r){out[i]=r<Math.round(n/3)?"success":r<Math.round(2*n/3)?"warning":"danger"});
vals.forEach(function(v,i){vals.forEach(function(w,j){if(v===w&&rk(out[j])<rk(out[i]))out[i]=out[j]})});return out}
function rk(c){return c==="success"?0:c==="warning"?1:2}
/* fixed cut-offs for probabilities so 0% never shows green */
function ptier(v,hi,lo){return v>=hi?"success":v>=lo?"warning":"danger"}
function rec(w,l,t){return w+"-"+l+(t?"-"+t:"")}
function ord(n){return n+(n%100>10&&n%100<14?'th':['th','st','nd','rd'][n%10]||'th')}
function ptTime(iso){try{return new Intl.DateTimeFormat("en-US",{timeZone:"America/Los_Angeles",month:"short",day:"numeric",hour:"numeric",minute:"2-digit"}).format(new Date(iso))+" PT"}catch(e){return iso}}
/* exact clinch flags from tools/power.py; the percentage beside them is still the simulation */
function spotOf(t,k){if(k==="title"){var v=t.title==null?0:+t.title||0;return{clin:v>=99.95,elim:!!t.title_elim||(t.title===0&&!!t.elim),v:v,scen:""}}if(k==="reach"){var rv=t.reach==null?(t.final==null?0:+t.final||0):+t.reach||0;return{clin:rv>=99.95,elim:rv===0&&!!t.title_elim,v:rv,scen:""}}if(k==="last"){var lv=t.last==null?0:+t.last||0;return{clin:false,elim:false,v:lv,scen:""}}var bye=k==="bye";return{clin:!!(bye?t.bye_clinch:t.clinch),elim:!!(bye?t.bye_elim:t.elim),v:+(bye?t.bye:t.playoff)||0,scen:bye?t.bye_scenario:t.scenario}}
function spotText(t,k,precise){var f=spotOf(t,k),v=f.v,s;
if(k==="last"&&!(v>0))return "0%";
if(f.elim)return "\u2717 Eliminated";
if(!(v>0)||Math.round(v*10)/10===0)s="<0.1%";
else if(v>=99.95)s=f.clin?"100%":">99.9%";
else if(!precise&&!f.clin&&Math.round(v)>=100)s=pc(v);
else s=precise?pc(v):(v>0&&v<0.5?"<1%":Math.round(v)+"%");
return f.clin?s+" \u2713":s}
function spotHTML(t,k,precise){var f=spotOf(t,k);
if(k==="last"&&!(f.v>0))return "0%";
if(f.elim)return '<span class="elim" title="Mathematically eliminated">\u2717 Eliminated</span>';
var s=spotText(t,k,precise).replace(/[<>]/g,function(c){return c==="<"? "&lt;":"&gt;"});
if(f.clin)s=s.replace(" \u2713",' <span class="ck" title="'+(k==="bye"?"Bye clinched (guaranteed bye)":"Clinched (guaranteed spot)")+'">\u2713</span>');
return s}
function spotLine(t,k){var f=spotOf(t,k);return f.scen&&!f.clin&&!f.elim?'<span class="sc v-'+k+'">'+esc(f.scen)+'</span>':""}

/* ---- odds over time (Power Rankings tab, and a compact copy at the top of the weekly report: opt.compact) */
function oddsChart(D,opt){opt=opt||{};var cp=!!opt.compact,T=D.teams,h=[],KEY=D.key||"best",TITLE=D.title||"Best League",NB=D.nbye==null?2:D.nbye;
if(!(D.hist&&D.hist.length>1))return "";
var COL=["#1f77b4","#d62728","#2ca02c","#ff7f0e","#9467bd","#17becf","#8c564b","#e7298a","#222222","#a6a600","#7f7f7f","#00876c","#b15928","#6a3d9a"],DASH=[0,0,0,0,0,0,"9 5","9 5","9 5","9 5","9 5","9 5","9 5","9 5"];
window.powerOdds=function(b,k){var box=b.closest(".odds");box.setAttribute("data-k",k);[].forEach.call(box.querySelectorAll(".seg button"),function(x){x.setAttribute("aria-pressed",x===b)})};
function oddsDim(box){var f=box.getAttribute("data-f")||"";box.classList.toggle("foc",!!f);[].forEach.call(box.querySelectorAll("[data-r]"),function(x){var m=f&&x.getAttribute("data-r")!==f;x.classList.toggle("dim",!!m);x.classList.toggle("on",!!f&&!m)})}
window.powerFocus=function(el,rid){var box=el.closest(".odds"),on=box.getAttribute("data-f")===String(rid);box.setAttribute("data-f",on?"":String(rid));oddsDim(box)};
var H=D.hist,n=H.length;
function xl(h,mob){return h.live?"W"+h.week+"*":h.week<0?(mob?"Pre":"Pre-draft"):h.week===0?"Pre":"W"+h.week}
var SH=[[/^chuba/i,"Chuba"],[/independent/i,"Indep. Variable"],[/^hoosier/i,"Hoosier"],[/omarion/i,"Omarion"],[/^jahsif/i,"Jahsif"],[/^ka13/i,"KA13"],[/^cooked/i,"Cooked"],[/^buck/i,"Buck Love"],[/^lil bro/i,"Lil bro"],[/^robbie/i,"Robbie"],[/^ceedees/i,"CeeDees"],[/^marshawn/i,"Marshawn"]];
function short0(nm){if(KEY==="best")for(var i=0;i<SH.length;i++)if(SH[i][0].test(nm))return SH[i][1];
var w=String(nm).replace(/[^\w\s'\u2019.$&-]/g," ").trim().split(/\s+/).filter(Boolean);if(!w.length)return String(nm).slice(0,12);
if(/^the$/i.test(w[0])&&w.length>1)w.shift();var s=w[0];if(s.length<5&&w[1])s+=" "+w[1];return s}
var SHN={},SHC={};T.forEach(function(t){var k=short0(t.name);SHC[k]=(SHC[k]||0)+1});
T.forEach(function(t){var k=short0(t.name);SHN[t.rid]=SHC[k]>1?String(t.name):k});
function short(nm){for(var i=0;i<T.length;i++)if(T[i].name===nm)return SHN[T[i].rid];return short0(nm)}
function shortM(nm){return short(nm)}
/* records: D.recs[rid][w-1] = [W,L,T] after completed week w (tools/records.py / power.py); the label uses the current record */
var RC=D.recs||{},LAST=D.last==null?D.cur-1:D.last;
function rtx(a){return a?a[0]+"-"+a[1]+(a[2]?"-"+a[2]:""):""}
function recNow(t){return rtx([t.w,t.l,t.t])}
function recAt(rid,h){if(h.week<=0)return "";var a=RC[rid],w=h.live?LAST:Math.min(h.week,LAST);return a&&w>0?rtx(a[w-1]):""}
var fin=D.finished_games&&D.finished_games.length;
var recNote=D.final?'Records are through week '+LAST+', the last regular-season week.':LAST<D.cur?'Records are through week '+LAST+' (week '+D.cur+' in progress'+(fin?', with finished games already in the record':'')+').':'Records are through week '+LAST+'.';
var order=T.slice().sort(function(a,b){return b.playoff-a.playoff||b.bye-a.bye}),ci={},cd={};order.forEach(function(t,i){ci[t.rid]=COL[i%COL.length];cd[t.rid]=DASH[i%DASH.length]});
function svg(k,mob,cp){/* mobile: two-line end labels (name, then record and odds) so they stay readable without eating the plot width */
var W=mob?400:cp?1200:1000,fs=mob?12:14,gap=Math.round(fs*(mob?3.2:1.4)),Ht=mob?Math.max(cp?460:560,14+24+T.length*gap+8):cp?330:430,lw=mob?196:304,ml=mob?34:44,mr=lw,mt=14,mb=mob?24:30,cw=W-ml-mr,ch=Ht-mt-mb;
function X(i){return ml+cw*i/(n-1)}function Y(v){return mt+ch*(1-v/100)}
var g='<svg class="oc oc-'+k+'" viewBox="0 0 '+W+' '+Ht+'" style="font-size:'+fs+'px" role="img" aria-label="'+(k==="po"?"Playoff":k==="bye"?"Bye":k==="title"?"Championship":k==="reach"?"Reach the final":"Last place")+' odds by week">';
[0,25,50,75,100].forEach(function(v){g+='<line class="gl" x1="'+ml+'" x2="'+(W-mr)+'" y1="'+Y(v)+'" y2="'+Y(v)+'"/><text class="ax" x="'+(ml-6)+'" y="'+(Y(v)+4)+'" text-anchor="end">'+v+'%</text>'});
H.forEach(function(h,i){if(mob&&n>8&&i!==n-1&&(i%3||i>=n-2))return;if(!mob&&n>12&&h.week===0)return;var l=xl(h,mob);g+='<text class="ax" x="'+(i===0?X(i)+2:X(i))+'" y="'+(Ht-8)+'" text-anchor="'+(i===0?"start":"middle")+'">'+l+'</text>'});
/* end labels with collision avoidance */
var L=order.map(function(t){var hv=H[n-1][k]&&(H[n-1][k][t.rid]!=null?H[n-1][k][t.rid]:H[n-1][k][String(t.rid)]);var y=Y(+hv||0);return{t:t,y0:y,y:y}}).sort(function(a,b){return a.y0-b.y0||b.t.playoff-a.t.playoff});
var lo=mt+fs*(mob?0.9:0.4),hi=mt+ch-(mob?fs*0.6:0);L.forEach(function(l,i){l.y=Math.max(l.y0,i?L[i-1].y+gap:lo)});
for(var i=L.length-1;i>=0;i--){var mx=i===L.length-1?hi:L[i+1].y-gap;if(L[i].y>mx)L[i].y=mx}
var ly={};L.forEach(function(l){ly[l.t.rid]=l});
order.slice().reverse().forEach(function(t){var pts=H.map(function(h,i){var hv=h[k]&&(h[k][t.rid]!=null?h[k][t.rid]:h[k][String(t.rid)]);return X(i).toFixed(1)+","+Y(+hv||0).toFixed(1)}).join(" "),l=ly[t.rid],xe=X(n-1),lx=xe+(mob?18:34);
g+='<g data-r="'+t.rid+'" style="color:'+ci[t.rid]+'" onclick="powerFocus(this,'+t.rid+')"><polyline class="ln" points="'+pts+'"'+(cd[t.rid]?' stroke-dasharray="'+cd[t.rid]+'"':'')+'/><polyline class="hit" points="'+pts+'"><title>'+esc(t.name)+' ('+recNow(t)+')</title></polyline>';
H.forEach(function(h,i){var hv=h[k]&&(h[k][t.rid]!=null?h[k][t.rid]:h[k][String(t.rid)]);hv=+hv||0;g+='<circle cx="'+X(i).toFixed(1)+'" cy="'+Y(hv).toFixed(1)+'"><title>'+esc(t.name)+', '+xl(h)+': '+pc(hv)+(function(r){return r?' (record '+r+(h.live?', week '+h.week+' in progress':' after week '+Math.min(h.week,LAST))+')':''})(recAt(t.rid,h))+(h.live&&t.wk?'; week '+h.week+' so far '+f1(t.wk.locked)+' pts, projected '+f1(t.wk.mu):'')+'</title></circle>'});
var elim=(k==="po"&&t.elim)||(k==="bye"&&t.bye_elim)||((k==="title"||k==="reach")&&(t.title_elim||t.elim));
var tip=esc(t.name)+' ('+recNow(t)+')';
if(k==="po"&&t.clinch)tip+=". Clinched (guaranteed spot)";
else if(k==="bye"&&t.bye_clinch)tip+=". Bye clinched (guaranteed bye)";
else if(k==="title"&&t.title>=99.95)tip+=". Champion";
else if(elim)tip+=". Mathematically eliminated";
else if(k==="po"&&t.scenario)tip+=". "+esc(t.scenario);
else if(k==="bye"&&t.bye_scenario)tip+=". "+esc(t.bye_scenario);
g+='<path class="ld" d="M'+(xe+5)+' '+l.y0.toFixed(1)+'L'+(lx-4)+' '+l.y.toFixed(1)+'"/><text class="lb" x="'+lx+'" y="'+(l.y+fs*(mob?-0.15:0.36)).toFixed(1)+'">'+esc(mob?shortM(t.name):short(t.name))+(mob?'<tspan class="l2" x="'+lx+'" dy="1.15em">':' ')+'<tspan class="rc">('+recNow(t)+')</tspan> <tspan class="lv'+(elim?' elim':'')+'">'+esc(spotText(t,k,false))+'</tspan>'+(mob?'</tspan>':'')+'<title>'+tip+'</title></text></g>'});
return g+'</svg>'}
/* one builder per league (several leagues can be on one page); the resize handler redraws each chart with its own */
var OB=window.__oddsB=window.__oddsB||{};OB[KEY]=function(mob,cp){return svg("po",mob,cp)+(NB?svg("bye",mob,cp):"")+svg("title",mob,cp)+svg("reach",mob,cp)+svg("last",mob,cp)};
function isMob(){return (window.innerWidth||1000)<700}
if(!window.__oddsRz){window.__oddsRz=1;window.addEventListener("resize",function(){var m=isMob();[].forEach.call(document.querySelectorAll(".odds .ocw"),function(w){var b=window.__oddsB[w.getAttribute("data-key")];if(w.getAttribute("data-m")!==String(m)&&b){w.setAttribute("data-m",String(m));w.innerHTML=b(m,w.getAttribute("data-c")==="1");oddsDim(w.closest(".odds"))}})})}
var hz=D.inj_hazard||{},CA=D.cal||{source:"own",seasons:["Best League 2025","Best League 2022"]};
var SEAS=(CA.seasons||[]).map(function(x){return +String(x).slice(-4)}),calTxt=CA.source==="own"?esc(TITLE)+' '+Math.min.apply(null,SEAS)+'\u2013'+String(Math.max.apply(null,SEAS)).slice(2):CA.n+' past team-seasons from '+(function(){var u=[];(CA.seasons||[]).forEach(function(x){var q=String(x).replace(/\s*\d{4}$/,"");if(u.indexOf(q)<0)u.push(q)});return esc(u.length<3?u.join(" and "):u.slice(0,-1).join(", ")+" and "+u[u.length-1])})()+'; ' +esc(TITLE)+' has '+(CA.seasons&&CA.seasons.some(function(x){return x.indexOf(TITLE)===0})?'too few of its own':'no earlier seasons on Sleeper');
var noKeep=D.keepers_n===0;
var meth=cp?'':'<h3 class="mh">How the odds are built</h3><ul class="meth">'+
'<li><b>Pre-draft:</b> '+(noKeep?'no keepers this season, so everyone starts level ('+Math.round(100*D.nplay/D.nteams)+'%).':'everyone starts level; keepers add how much better they are than what their pick usually gets.')+'</li>'+
'<li><b>After the draft:</b> each drafted roster\u2019s projected value, but only '+D.beta0+' of its edge over average counts (how much draft edges held up in '+calTxt+').</li>'+
'<li><b>Each week:</b> real points per game blend in with projections, and the roster edge is trusted more ('+D.beta_now+' now).</li>'+
(D.final?'':(LAST<D.cur?'<li><b>Week '+D.cur+' (in progress):</b> points already scored count; players whose game is over keep their real points, players in a game under way keep their points so far plus the rest of their projection scaled by the game time left, and only players still to play are simulated.</li>':''))+(D.final?'<li><b>Regular season:</b> weeks 1\u2013'+D.reg_end+' are complete. The field is the standings. Championship odds keep going through the winners bracket.</li>':'<li><b>Rest of season:</b> simulated '+D.sims.toLocaleString("en-US")+' times; every score varies by \u00b1'+f1(D.sd_noise)+' pts, plus a hidden boost or drag per team (\u00b1'+f1(D.tau_now)+' now).</li>')+
'<li><b>Championship:</b> each point uses only what was known then, then plays Sleeper\u2019s fixed winners bracket. A decided playoff game uses the real result. The current playoff week counts finished starters at their real points and unfinished starters with the remaining projection. A team out of that bracket is 0. The champion is 100.</li>'+
'<li><b>Reach the final:</b> the same winners-bracket games as Championship %. A team that wins the title also reached the final, so its reach-the-final chance is at least its championship chance. The two finalists\u2019 chances add up to 200%.</li>'+
'<li><b>Last place:</b> '+(D.last_rule?esc(D.last_rule):("The chance of finishing last, "+(D.last_place||D.nteams||T.length)+"th in this league."))+'</li>'+
'<li><b>Injuries:</b> in each simulated week a healthy player can start missing games (about '+Math.round(100*(hz.RB||0))+'% chance per game at QB/RB/WR/TE, from Sleeper game logs 2021\u201325) for 1 game up to the rest of the season; the best lineup re-forms from the bench or waivers, so depth matters.</li></ul>';
if(D.final){var capFinal='Each point reruns the simulation with only what was known after that week. Playoff and bye rates after week '+D.reg_end+' are the final field. Championship odds, the chance of reaching the final, and the chance of finishing last continue through the playoff weeks'+(D.cur?' (W'+D.cur+(H[n-1]&&H[n-1].live?'*':'')+' = now)':'')+'. '+recNote;
if(cp)h.push('<section class="odds repodds" data-k="po"><h2>Playoff odds through the season</h2><p class="cap">'+capFinal+(opt.link?' Method on the <a href="'+esc(opt.link)+'">Power Rankings</a> tab.':'')+'</p>');
else h.push('<section class="odds" data-k="po"><h2>Odds through the season</h2><p class="cap">'+capFinal+'</p>');
}else if(cp)h.push('<section class="odds repodds" data-k="po"><h2>Playoff odds through the season</h2><p class="cap">Each point is the Power Rankings simulation rerun with only what was known after that week (W'+D.cur+'* = now). Tap a team to spotlight it'+(opt.link?'; method on the <a href="'+esc(opt.link)+'">Power Rankings</a> tab':'')+'. '+recNote+'</p>');
else h.push('<section class="odds" data-k="po"><h2>Odds through the season</h2><p class="cap">Each point reruns the simulation with only what was known after that week. Pre-draft = '+(noKeep?'before the draft':'keepers only')+'; Pre = after the draft; W'+D.cur+'* = now (week '+D.cur+' in progress). Hover or tap a team to spotlight it. Last place is the chance of finishing last. '+recNote+'</p>');
var lastLabel=(D.last_place||D.nteams||T.length);
h.push('<div class="seg"><button type="button" aria-pressed="true" onclick="powerOdds(this,\'po\')">Playoff %</button>'+(NB?'<button type="button" aria-pressed="false" onclick="powerOdds(this,\'bye\')">Bye %</button>':'')+'<button type="button" aria-pressed="false" onclick="powerOdds(this,\'title\')">Championship %</button><button type="button" aria-pressed="false" onclick="powerOdds(this,\'reach\')">Reach the final</button><button type="button" aria-pressed="false" onclick="powerOdds(this,\'last\')">'+lastLabel+(lastLabel%100>10&&lastLabel%100<14?"th":["th","st","nd","rd"][lastLabel%10]||"th")+' place</button></div>');
h.push('<div class="ocw" data-key="'+esc(KEY)+'" data-m="'+isMob()+'" data-c="'+(cp?1:0)+'">'+OB[KEY](isMob(),cp)+'</div><div class="ol">');
order.forEach(function(t){h.push('<button type="button" data-r="'+t.rid+'" onclick="powerFocus(this,'+t.rid+')"><span class="top"><svg width="26" height="8"><line x1="1" y1="4" x2="25" y2="4" stroke="'+ci[t.rid]+'" stroke-width="4"'+(cd[t.rid]?' stroke-dasharray="7 3"':'')+'/></svg><span class="nm">'+esc(short(t.name))+'</span><span class="rc">('+recNow(t)+')</span><b class="v-po'+(t.elim?' elim':'')+'">'+spotHTML(t,"po",false)+'</b><b class="v-bye'+(t.bye_elim?' elim':'')+'">'+spotHTML(t,"bye",false)+'</b><b class="v-title'+((t.title_elim||t.elim)?' elim':'')+'">'+(t.title==null?"\u2014":spotHTML(t,"title",false))+'</b><b class="v-reach'+((t.title_elim||t.elim)?' elim':'')+'">'+(t.reach==null&&t.final==null?"\u2014":spotHTML(t,"reach",false))+'</b><b class="v-last">'+(t.last==null?"\u2014":spotHTML(t,"last",false))+'</b></span>'+spotLine(t,"po")+spotLine(t,"bye")+'</button>')});
var anySpot=T.some(function(t){return t.clinch||t.elim||t.bye_clinch||t.bye_elim||t.scenario||t.bye_scenario});
h.push('</div>'+(anySpot?'<p class="lgnd"><span class="ck">\u2713</span> Clinched (guaranteed spot). <span class="elim">\u2717</span> Mathematically eliminated. A bye check is a guaranteed bye, and a bye \u2717 means that bye is out of reach. The line under a team is what still has to happen.</p>':'')+meth+'</section>')
return h.join("")}
window.buildPowerOdds=function(D,opt){return D?oddsChart(D,opt):""};
/* Ben's (podcast co-host) rankings, keyed by Sleeper roster_id: Best League only */
var BEN={4:1,10:2,2:3,8:4,11:5,12:6,6:7,1:8,3:9,5:10,9:11,7:12};
function rng(a,b){return a===b?String(a):a+"\u2013"+b}
function stakeOf(D,t){var s=D.stake&&(D.stake[t.rid]!=null?D.stake[t.rid]:D.stake[String(t.rid)]);return s||null}
function named(t){return esc(t.name)+" ("+rec(t.w,t.l,t.t)+")"}
function stakeSection(D,T,by){if(!D.stake||D.cur>D.reg_end)return "";
var rows=T.map(function(t){var s=stakeOf(D,t);return s?{t:t,s:s}:null}).filter(Boolean);if(!rows.length)return "";
rows.sort(function(a,b){return (b.s.win-b.s.loss)-(a.s.win-a.s.loss)||b.t.playoff-a.t.playoff});
function sg(v){var r=Math.round(v*10)/10;return (r>0?"+":r<0?"\u2212":"")+Math.abs(r).toFixed(1)}
var h='<section><h2>What\u2019s at stake this week</h2><p class="cap">Playoff odds if this week\u2019s result is assigned as a win or a loss. Each team still scores its simulated points; only the win and the loss change. The rest of the draws are the same ones behind the chart. Week '+D.cur+'.</p>';
h+='<div class="scroll"><table><thead><tr><th>Team</th><th>Opponent</th><th>If win</th><th>If loss</th><th>Swing</th></tr></thead><tbody>';
rows.forEach(function(x){var opp=by[x.s.opp];
h+='<tr><td>'+named(x.t)+'</td><td>'+(opp?named(opp):"\u2014")+'</td><td>'+pc(x.s.win)+'</td><td>'+pc(x.s.loss)+'</td><td>'+sg(x.s.win-x.s.loss)+'</td></tr>'});
return h+"</tbody></table></div></section>"}
function stAt(h,rid){if(!h.st)return null;var v=h.st[rid];return v==null?h.st[String(rid)]:v}
function trendSection(D,T){var H=(D.hist||[]).filter(function(h){return h.st});if(H.length<2)return "";
var vals=[];H.forEach(function(h){T.forEach(function(t){var v=stAt(h,t.rid);if(typeof v==="number")vals.push(v)})});
if(vals.length<2)return "";
var lo=Math.min.apply(null,vals),hi=Math.max.apply(null,vals);if(hi===lo){lo-=1;hi+=1}
function spark(t){var pts=H.map(function(h){return stAt(h,t.rid)});
var W=120,Ht=28,p=[],lab=[];pts.forEach(function(v,i){if(typeof v!=="number")return;var x=H.length===1?0:i/(H.length-1)*W;var y=Ht-((v-lo)/(hi-lo))*Ht;p.push(x.toFixed(1)+","+y.toFixed(1));lab.push((H[i].live?"W"+H[i].week+"*":"W"+H[i].week)+" "+f1(v))});
return '<svg class="spark" width="120" height="28" viewBox="0 0 120 28" role="img" aria-label="'+esc(lab.join(", "))+'"><polyline points="'+p.join(" ")+'"/></svg>'}
var rows=T.map(function(t){var nums=H.map(function(h){return stAt(h,t.rid)}).filter(function(v){return typeof v==="number"});
return {t:t,now:nums.length?nums[nums.length-1]:null,chg:nums.length>1?nums[nums.length-1]-nums[0]:null}});
rows.sort(function(a,b){return (b.chg==null?-1e9:b.chg)-(a.chg==null?-1e9:a.chg)});
function sg(v){if(v==null)return "\u2014";var r=Math.round(v*10)/10;return (r>0?"+":r<0?"\u2212":"")+Math.abs(r).toFixed(1)}
var h='<section><h2>Strength trend</h2><p class="cap">'+(D.final?'Projected points per week for the rest of the regular season after each completed week that still had a game ahead. It stops there. The ranking table is the points actually scored.':'Projected points per week for the rest of the regular season after each completed week. The last point is the current strength, '+(D.cur>=D.reg_end?'which is this week, the last one left.':'which leaves the in-progress week out of that average.')+' The scale is the same for every team, so a rising line is a roster getting stronger.')+'</p>';
h+='<div class="scroll"><table><thead><tr><th>Team</th><th>Trend</th><th>Now</th><th>Since week '+H[0].week+'</th></tr></thead><tbody>';
rows.forEach(function(x){h+='<tr><td>'+named(x.t)+'</td><td>'+spark(x.t)+'</td><td>'+(x.now==null?"\u2014":f1(x.now))+'</td><td>'+sg(x.chg)+'</td></tr>'});
return h+"</tbody></table></div></section>"}
window.buildPower=function(D){
var KEY=D.key||"best",TITLE=D.title||"Best League",HASBEN=KEY==="best",NB=D.nbye==null?2:D.nbye;
var T=D.teams,by={};T.forEach(function(t){by[t.rid]=t});
function who(t){return '<b>'+esc(t.name)+'</b> <span class="mgr">'+esc(t.user)+'</span>'}
function pr(t){var w=Math.round(t.pwins);return w+"-"+(t.games-w)}
var maxF=Math.max.apply(null,T.map(function(t){return t.first})),nMax=T.filter(function(x){return x.first===maxF}).length;
function note(t){
 if(t.elim)return "Eliminated";
 if(t.clinch)return t.first===maxF?"Clinched; "+(nMax>1?"co-favorite":"favorite")+" for 1st":"Clinched";
 if(t.playoff>=90)return t.first===maxF?"Near-lock; "+(nMax>1?"co-favorite":"favorite")+" for 1st":"Near-lock for the playoffs";
 if(t.ap<45&&t.w>=4)return "Record ahead of the roster";
 if(t.playoff>=60)return "Likely in";
 if(t.playoff>=25)return "Bubble";
 if(t.ap>=45)return "Better than "+rec(t.w,t.l,t.t)+"; needs a run";
 if(t.playoff>=5)return "Long shot";
 return "Playing spoiler"}
var h=[];
h.push('<h1>'+esc(TITLE)+' power rankings'+(D.final?' after week '+D.reg_end:': Week '+D.cur)+'</h1>');
h.push('<p class="asof">Snapshot as of '+esc(ptTime(D.asof))+'.'+(window.PODCAST_STANDALONE?'':' Use Refresh to regenerate all four leagues. The scheduled update also rewrites this view.')+'</p>');

/* ---- odds through the season first (chart, toggle, legend, then how the odds are built) */
h.push(oddsChart(D));

/* ---- exact playoff picture, one row per team in the current standing */
h.push((function(){
 var on=T.some(function(t){return t.clinch||t.elim||t.bye_clinch||t.scenario||t.out_if||t.summary||(t.detail&&t.detail.length)||(t.sections&&t.sections.length)});
 if(!on) return "";
 var rows=T.slice().sort(function(a,b){var aw=a.w+.5*(a.t||0),bw=b.w+.5*(b.t||0);return bw-aw||(b.pf||0)-(a.pf||0)||(b.pa||0)-(a.pa||0)||a.rid-b.rid});
 function foe(t){var g=(t.left||[]).filter(function(x){return x.week===D.cur})[0];return g&&by[g.opp]?esc(by[g.opp].name):""}
 var wk=rows.some(foe);
 function status(t){if(t.bye_clinch)return "Bye clinched";if(t.clinch)return "Clinched";if(t.elim)return '<span class="elim">Eliminated</span>';return "Alive"}
 function chip(st){var c=st==="Clinched"||st==="In"?"success":st==="Out"?"danger":"warning";return '<span class="pill '+c+'">'+esc(st)+'</span>'}
 function gapsHTML(gaps){if(!gaps||!gaps.length)return "";return '<div class="gaps">'+gaps.map(function(g){var up=g.gap>=0;return '<span class="gap '+(up?"up":"dn")+'">'+(up?"+":"\u2212")+Math.abs(g.gap)+" "+esc(g.name)+'</span>'}).join("")+'</div>'}
 function pathBody(t){
  if(t.sections&&t.sections.length){
   var h="";
   t.sections.forEach(function(sec){
    h+='<div class="sec"><div class="sech"><span>'+esc(sec.label)+'</span>'+chip(sec.status)+'</div>';
    if(sec.hint)h+='<p class="mode">'+esc(sec.hint)+'</p>';
    if(sec.needs&&sec.needs.length)h+='<ul class="needs">'+sec.needs.map(function(n){return '<li><b>'+esc(n.for_name)+'</b> over '+esc(n.over_name)+'</li>'}).join("")+'</ul>';
    h+=gapsHTML(sec.gaps);
    if(sec.note)h+='<p class="like">'+esc(sec.note)+'</p>';
    h+='</div>';
   });
   if(t.root_for&&t.root_for.length){
    h+='<div class="sec"><div class="sech"><span>Root for</span></div><ul class="needs">'+t.root_for.map(function(r){return '<li><b>'+esc(r.for_name)+'</b> over '+esc(r.over_name)+' <span class="rp">'+pc(r.po)+'</span> <span class="ro">'+pc(r.other)+' if not</span></li>'}).join("")+'</ul></div>';
   }
   return '<div class="path">'+h+'</div>';
  }
  if(t.detail&&t.detail.length)return '<div class="path">'+t.detail.map(function(s){return "<p>"+esc(s)+"</p>"}).join("")+'</div>';
  return "";
 }
 function make(t){
  var body=pathBody(t);
  if(body){
   var sum=t.summary||t.scenario||(t.clinch?"Clinched":t.elim?"Eliminated":"Alive");
   return '<details><summary>'+esc(sum)+'</summary>'+body+'</details>';
  }
  if(t.clinch)return "Clinched";if(t.elim)return "\u2014";return t.scenario?esc(t.scenario):"\u2014";
 }
 window.powerRow=function(tr,ev){var d=tr.querySelector("details");if(!d)return;if(ev&&ev.target&&ev.target.closest&&ev.target.closest("summary,a"))return;d.open=!d.open};
 function miss(t){if(t.out_if)return esc(t.out_if);if(t.clinch)return "Clinched";if(t.elim)return "Eliminated";return "\u2014"}
 var cap=D.cur<=D.reg_end?"Weeks "+D.cur+"\u2013"+D.reg_end+" are not decided yet, including this week. A tie on wins can still go either way, because points for can change.":"The regular season is over, so the standing is final.";
 var s='<section class="pic"><h2>Playoff picture</h2><p class="cap">'+cap+'</p><div class="scroll"><table><thead><tr><th>Seed</th><th>Team</th><th>Playoff %</th><th>Status</th><th>To make playoffs</th><th>Out if</th>'+(wk?"<th>This week</th>":"")+'</tr></thead><tbody>';
 rows.forEach(function(t,i){s+='<tr onclick="powerRow(this,event)"><td>'+(i+1)+'</td><td>'+esc(t.name)+' ('+rec(t.w,t.l,t.t)+')</td><td class="po">'+spotHTML(t,"po",true)+'</td><td>'+status(t)+'</td><td class="pic">'+make(t)+'</td><td class="pic">'+miss(t)+'</td>'+(wk?"<td>"+(foe(t)||"\u2014")+"</td>":"")+"</tr>"});
 return s+'</tbody></table></div><p class="lgnd"><span class="ck">\u2713</span> Clinched (guaranteed spot). <span class="elim">\u2717</span> Mathematically eliminated. Bye clinched has the bye locked up too. Alive is everyone else. Out if is the fewest losses that can miss, and it names tiebreaks or other results when the miss needs them.</p></section>';
})());

/* ---- headlines */
var top=T[0],byAp=T.slice().sort(function(a,b){return b.ap-a.ap}),bySos=T.slice().sort(function(a,b){return a.sos-b.sos});
var hole=byAp.filter(function(t){return t.playoff<30})[0];
var bub=T.slice().sort(function(a,b){return Math.abs(a.playoff-50)-Math.abs(b.playoff-50)})[0];
h.push('<section class="quick"><h2>The headlines</h2><ul>');
function spotPhrase(t){return t.elim?"eliminated":spotText(t,"po",true)}
h.push('<li>No. 1: '+who(top)+', '+rec(top.w,top.l,top.t)+', '+(top.elim?"eliminated from the playoffs":spotPhrase(top)+" to make the playoffs")+', '+(top.title==null?"title not decided":pc(top.title)+" to win it all")+'.</li>');
if(hole)h.push('<li>Best roster in a hole: '+who(hole)+', '+ord(byAp.indexOf(hole)+1)+' in strength but '+rec(hole.w,hole.l,hole.t)+': '+(hole.elim?"eliminated":spotPhrase(hole)+" playoff odds")+'.</li>');
if(!D.final)h.push('<li>Bubble: '+who(bub)+', '+spotPhrase(bub)+'.</li>');
function se(t){return t.playoff-t.po_neutral}
function sg(v){var r=Math.round(v*10)/10;return (r>0?"+":r<0?"\u2212":"")+Math.abs(r).toFixed(1)}
if(!D.final&&T.some(function(t){return t.left&&t.left.length})){var e0=bySos[0],e1=bySos[bySos.length-1];
h.push('<li>Schedule left: easiest for '+who(e0)+' ('+sg(se(e0))+' playoff pts), hardest for '+who(e1)+' ('+sg(se(e1))+').</li>');}
h.push('</ul></section>');

/* ---- power table */
var tS=tiers(T.map(function(t){return t.strength}),true);
var pw=D.pw;
var span=D.cur<D.reg_end?'weeks '+(D.cur+1)+'\u2013'+D.reg_end:'week '+D.cur+', the last regular-season week';
h.push('<section><h2>Power rankings</h2><p class="cap">'+(D.final?'Ranked by regular-season strength only: points per game over weeks 1\u2013'+D.reg_end+', which is also the chance that week beat a random opponent. Playoff, bye, and 1st-place rates are the final standings. Title odds simulate the remaining winners-bracket games.':('Ranked by a blend of team strength ('+Math.round(pw.strength*100)+'%: chance to beat a random league opponent each week, '+span+'), playoff odds ('+Math.round(pw.playoff*100)+'%), odds of finishing 1st ('+Math.round(pw.first*100)+'%) and title odds ('+Math.round(pw.title*100)+'%). Odds come from '+D.sims.toLocaleString("en-US")+' simulated seasons.'))+(HASBEN?' Ben\u2019s rank is Ben\u2019s own list.':'')+'</p>');
h.push('<div class="scroll"><table><thead><tr><th>Rank</th>'+(HASBEN?'<th>Ben\u2019s rank</th>':'')+'<th>Team</th><th>Manager</th><th>Record</th><th>Points for</th><th>Strength (pts/wk)</th><th>'+(D.final?'Final record':'Proj. record')+'</th><th>Playoff %</th><th>1st place %</th><th>Title %</th><th>Note</th></tr></thead><tbody>');
T.forEach(function(t,i){var po=t.elim?spotHTML(t,"po",true):pill(spotHTML(t,"po",true),ptier(t.playoff,67,33));
h.push('<tr><td>'+t.rank+'</td>'+(HASBEN?'<td>'+(BEN[t.rid]||'\u2013')+'</td>':'')+'<td>'+esc(t.name)+'</td><td>'+esc(t.user)+'</td><td>'+rec(t.w,t.l,t.t)+'</td><td>'+f1(t.pf)+'</td><td>'+pill(f1(t.strength),tS[i])+'</td><td>'+(D.final?rec(t.w,t.l,t.t):pr(t))+'</td><td class="po">'+po+spotLine(t,"po")+'</td><td>'+pill(pc(t.first),ptier(t.first,20,5))+'</td><td>'+(t.title==null?'\u2014':pill(pc(t.title),ptier(t.title,15,5)))+'</td><td class="nt">'+note(t)+'</td></tr>')});
h.push('</tbody></table></div></section>');


/* ---- projected finish */
h.push('<section><h2>'+(D.final?'Final standing':'Projected finish')+'</h2><p class="cap">'+(D.final?'Final regular-season standing. The bar is the playoff field from that standing, not a simulation.':'Where each team finished across the simulations. The number is the average final standing.')+'</p>');
h.push('<div class="lg">'+(NB?'<span><i class="success"></i>Bye (seed '+rng(1,NB)+')</span>':'')+'<span><i class="warning"></i>Playoffs (seed '+rng(NB+1,D.nplay)+')</span><span><i></i>Out</span></div><div class="bars stk">');
T.forEach(function(t){var by_=t.bye,p3=t.playoff-t.bye,out=100-t.playoff;
h.push('<div class="bar" title="'+esc(t.name)+': bye '+esc(spotText(t,"bye",true))+', playoffs '+esc(spotText(t,"po",true))+(t.scenario?". "+t.scenario:"")+'"><span class="bl">'+esc(t.name)+'</span><span class="bt"><span class="bf success" style="width:'+by_.toFixed(1)+'%"></span><span class="bf warning" style="width:'+p3.toFixed(1)+'%"></span><span class="bf danger" style="width:'+out.toFixed(1)+'%"></span></span><span class="bv">'+ord(Math.round(t.avgfin))+'</span></div>')});
h.push('</div></section>');

/* ---- schedule (nothing left once the regular season is over) */
if(!D.final&&T.some(function(t){return t.left&&t.left.length})){
var tO=tiers(bySos.map(function(t){return t.sos}),false);
h.push('<section><h2>Remaining schedule: easiest to hardest</h2><p class="cap">'+(D.cur>=D.reg_end?'Week '+D.cur:'Weeks '+D.cur+'\u2013'+D.reg_end)+'. Opponent strength = each opponent\u2019s projected points in the week they meet. Schedule effect = playoff % on the real schedule minus playoff % with random opponents each week.</p>');
h.push('<div class="scroll"><table><thead><tr><th>Rank</th><th>Team</th><th>Record</th><th>Opp. strength (pts/wk)</th><th>Opp. record</th><th>Schedule effect (playoff pts)</th><th>Toughest game left</th></tr></thead><tbody>');
bySos.forEach(function(t,i){var hard=t.left.slice().sort(function(a,b){return b.mu-a.mu})[0];
h.push('<tr><td>'+(i+1)+'</td><td>'+esc(t.name)+'</td><td>'+rec(t.w,t.l,t.t)+'</td><td>'+pill(f1(t.sos),tO[i])+'</td><td>'+t.opp_w+'-'+t.opp_l+'</td><td>'+pill(sg(se(t)),se(t)>=1?"success":se(t)<=-1?"danger":"warning")+'</td><td>Week '+hard.week+' vs '+esc(by[hard.opp].name)+'</td></tr>')});
h.push('</tbody></table></div></section>');
}

/* ---- methodology */
h.push('<section><h2>Methodology</h2><ul class="meth">'+
'<li><b>Strength:</b> each player = his points per game this season, weighted by games played (gp \u00f7 (gp + '+D.g0+'), so 50% at '+D.g0+' games), plus his Sleeper projection that week for the rest; a team = its best lineup from the current roster, so points from players now hurt, traded or dropped don\u2019t count. Byes, this week\u2019s Out/IR tags and long-term injuries count as zero.</li>'+
'<li><b>Standings:</b> wins, then points for. Top '+D.nplay+' of '+(D.nteams||T.length)+' make it; '+(NB?(NB>1?'seeds ':'seed ')+rng(1,NB)+' '+(NB>1?'get':'gets')+' a bye; ':'')+'Sleeper\u2019s fixed bracket (no reseeding)'+(D.bracket?': '+D.bracket.filter(function(x){return x.r===1}).map(function(x){return [x.a,x.b].map(function(v){return +v.replace("seed ","")}).sort(function(p,q){return p-q}).join("v")}).join(", ")+' in round 1':'')+'; title odds simulate weeks '+D.pstart+'\u2013'+D.end+'.</li>'+
'<li><b>Odds and simulation:</b> '+(D.final?'Weeks 1\u2013'+D.reg_end+' are complete, so the playoff field is the standings. Championship odds still simulate the remaining bracket games. Earlier chart points are the simulation from when those games remained.':'see the bullets above the odds chart. Week '+D.cur+' keeps points already scored.')+'</li>'+
'<li><b>Caveat:</b> projections and injury timelines are estimates; future trades aren\u2019t modeled and waiver pickups only fill in for injuries. Data: Sleeper.</li></ul></section>');
h.push(stakeSection(D,T,by));
h.push(trendSection(D,T));
return h.join("");
};
})();
