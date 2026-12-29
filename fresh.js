/* Cache-bust published weekly reports and power/luck snapshots.
   GitHub Pages serves Cache-Control: max-age=600, so a plain script tag can
   keep a copy that is up to 10 minutes old. Each page sets
   window.FH_FRESH_FILES to the data files it needs, in the same order the
   old script tags used. document.write inserts those tags immediately, so
   they still execute before podcast.js / lock.js's caller. The weekly
   reports stay encrypted; only the URL query changes.
   Revert: restore the plain <script src="*-report.js"> and
   <script src="*-data.js"> tags and delete this file. */
(function(){
var files=window.FH_FRESH_FILES||[],v=String(Date.now()),i;
for(i=0;i<files.length;i++){
document.write('<script src="'+files[i]+'?v='+v+'"><\/script>');
}
})();
