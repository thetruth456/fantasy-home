# Fantasy home base

Static site (plain HTML/CSS/JS, no build step, no external resources) at https://thetruth456.github.io/fantasy-home/ (repo `thetruth456/fantasy-home`). `.nojekyll` is included for GitHub Pages.

## How the data stays current

A GitHub Action runs `python tools/update.py` on a GitHub-hosted runner, rewrites the four `*-report.js` data files, and on the same gate regenerates the power, luck, and playoff snapshots. It commits each set to `main` only when that set changed. During NFL game windows the hourly clock is `.github/workflows/gameday-loop.yml` (the runner loops; it does not wait for GitHub to fire cron). `.github/workflows/update.yml` remains the backup cron and the Refresh everything button. Public-repo runners are free, so this costs nothing.

| What | Source | Where it ends up |
| --- | --- | --- |
| Current week, rosters, lineups, opponents, game state | Sleeper API | `STARTERS`, `BENCH` rows |
| Sleeper projections, re-scored to each league's settings | Sleeper API | `proj` / `pn` |
| Waiver list (about 10, at least 2 WR and 2 RB, at most 14) | Sleeper free agents ranked by prop-implied pts | `WAIVER` rows |
| Props and prop-implied pts (rush and receiving yards, receptions, and anytime-TD probability, using each league's own scoring settings) | Fieldwork | `pp` and the line columns |
| FP rank (flex rank for RB/WR/TE, position rank for QB/K/DEF, and TE position rank on the Waiver TEs table) | FantasyPros consensus | `fp` |
| Yahoo rank (same flex vs position convention as FP rank; half PPR for Best League, full PPR for the others) | Yahoo Sports consensus via FantasyPros partner API, five Yahoo Sports Fantasy analysts. Used once at least three of the five have published; the column header shows `Yahoo (4/5)` when fewer than five have published | `yh` |
| Game total and spread (Defense table) | ESPN scoreboard API (DraftKings lines) | `total`, `spread`, `opptot` on `DEFENSE` rows |
| Defense table: your DEF, then the next 8 best unrostered DEF by Sleeper projection | Sleeper, FantasyPros `dst`, ESPN | `DEFENSE` rows |
| Kicker table: your K, then the best available unrostered K, up to 10 | Sleeper projections scored with that league's kicking settings, PrizePicks FG-made and kicking-points over/unders, FantasyPros `k` | `KICKERS` rows |
| Waiver QBs: your QB, then every available unrostered QB Sleeper projects above zero (or who has a posted passing line) | Sleeper projections scored with that league's passing and rushing settings, Fieldwork pass yards / pass TDs / rush yards / interceptions / anytime TD, FantasyPros `qb` | `QBS` rows |
| Waiver TEs: your TE, then the 12 best available unrostered TEs by Sleeper projection | Sleeper projections scored with that league's settings (half PPR or full PPR, plus TE premium when the league has one), Fieldwork rush yards / rec yards / receptions / anytime TD, FantasyPros `half-point-ppr-te` or `ppr-te` | `TES` rows |
| Weather column on every player table | ESPN stadium and kickoff, Open-Meteo hourly forecast | `wx` on each row |
| Quick read, league setup, notes, "as of" line, titles | generated from the data above | `META` in each data file |

The pages hold no week-specific text: `report-core.js` fills the title, as-of line, quick read, setup, notes and week label from `window.REPORTS.<key>.META`, so a new week needs no HTML edit.

### Schedule and gate

Hourly refreshes during NFL game windows come from `.github/workflows/gameday-loop.yml`. GitHub's cron is not reliable enough to be that clock. The loop refreshes, sleeps until the earlier of 60 minutes after that refresh started and about 15 minutes before the next kickoff, and repeats. Before the job reaches 5 hours 30 minutes it dispatches a fresh run of itself with `GITHUB_TOKEN` and exits, so the chain continues. Between game days the loop does not exit: it sleeps until the next window start or pre-lock wake, still handing off before the job limit. A push to `main` that changes the workflow file, `workflow_dispatch`, and the backup crons below all kick it off. A kickstart exits immediately when a loop is already running. Only one loop job runs (`concurrency` group `gameday-loop`, `cancel-in-progress: false`).

Previous loop, for a revert: outside the window the job exited, and GitHub cron was the only restart. That missed first locks when cron was hours late (Thursday Dec 24 5:27 PM PT, Saturday Dec 26 3:43 PM PT, Monday Dec 28 5:54 PM PT). Restore the `inside` checks in `tools/gameday_gate.sh`, `tools/gameday_kickstart.sh`, and `tools/gameday_loop.sh`.

The game window is Pacific time (`America/Los_Angeles`), inclusive to the minute:

* Thursday 3:30 PM–9:00 PM (Thursday Night Football). The 3:30 PM start gives a kickstarted loop time to be running before a ~5:15 PM lock. Previous start, for a revert: 5:00 PM.
* Saturday 1:00 PM through Sunday 11:30 PM (Saturday games, the Sunday slate, and Sunday Night Football). SNF ends around 9:30 PM; 11:30 PM leaves room for a long game. This keeps the old Saturday 1:00 PM start and Sunday morning, and extends the rest of Sunday.
* Monday 3:30 PM–9:30 PM (Monday Night Football). Previous start, for a revert: 5:00 PM.

Inside that window the loop still refreshes hourly. It also shortens a sleep so a refresh starts about 15 minutes before each known kickoff (Sunday ~10:00 AM, ~1:05/1:25 PM and ~5:20 PM, Thursday/Monday ~5:15 PM, and Saturday games when present). Kickoff times come from the Sleeper scores feed, then the ESPN scoreboard, then a fixed fallback slate. A kickoff on another day still gets that pre-lock refresh, then hourly updates for about four hours. GitHub cron is not the pre-lock clock.

After this stay-alive loop is merged, the push trigger starts it even when no loop is running. If that run does not appear, use **Run workflow** on Game-day refresh loop or wait for the hourly backup cron.

Page loads cache-bust `*-report.js` and `*-data.js` with `fresh.js` (`?v=<timestamp>`), so GitHub Pages `max-age=600` cannot keep a copy from before that pre-lock publish. Script order is unchanged, and the weekly reports stay encrypted.

`tools/update.py` uses that same window. Inside it, every run rewrites weekly reports and power/luck. Outside it, a file set refreshes when the newest commit that touched it (the four `*-report.js` files, or the power/luck/playoff files, checked separately) is missing, older than about 20 hours, or not on today's Pacific date. A weekday therefore refreshes on the first run of that Pacific date, including a run around 3 AM PT. A same-day commit newer than about 20 hours skips. Saturday morning, Sunday after 11:30 PM, and Monday outside the night game stay on that staleness check. The hour of the run is not part of that decision.

Previous hourly window, for a revert: Saturday 1:00 PM PT through Sunday 10:59 AM PT only (`legacy_weekend_window` in `tools/gameday.py`). Thursday, Sunday afternoon and night, and Monday night were not hourly. Previous Thursday/Monday start: 5:00 PM PT, hourly sleeps only (`legacy_night_window`).

`.github/workflows/update.yml` still has cron `17 * * * *` (every hour at minute 17 UTC) plus `47 14 * * *` and `47 20 * * *` (about 6:47 AM and 12:47 PM PT in winter), and manual `workflow_dispatch`. Those runs still refresh on the gate above. A push to `main` that changes generator, page, or that workflow file skips the gate and refreshes immediately, so a merge does not wait for the next cron. The push path list is the code, HTML, CSS, and renderer files; generated `*-report.js` and `*-data.js` files are left out, and a push whose actor is `github-actions[bot]` is skipped, so the workflow's own data commits cannot start another run. A scheduled run also kickstarts the loop if it is not already going, including between game days. Previous kickstart, for a revert: only inside the window. `FORCE=true` (the workflow's `force` input, which the site button sets, and every qualifying code push) skips the gate. The Refresh everything button still dispatches `update.yml`. The Refresh button on Power Rankings and Luck still dispatches `.github/workflows/rankings.yml`.

Power rankings and luck (`tools/podcast.py --league all`, then `tools/power.py --league all`) run when their own gate says yes. The update.yml job timeout is 40 minutes. The loop hands off before 6 hours.

Because the gate uses local Pacific time, the Nov 1 DST change needs no edit. If nothing but timestamps would change, the weekly report is not rewritten and not committed (unless forced). Power and luck snapshots include an as-of time, so a run that regenerates them commits when that time changes.

### Failure handling

If one source fails, only that source keeps its previous values (for the same week) and the log says so (shown as warnings on the run page). If a source has no data for a new week yet, those cells show a dash instead of old numbers. If Sleeper itself is unreachable, nothing is changed and the run fails. One league failing does not stop the others from being committed. Nothing is ever fabricated. A failed weather fetch keeps the previous weather cells for the same week; a new week with no forecast shows a dash, `no forecast`, or `no obs` instead of last week's weather. Open-Meteo needs no API key. A failed PrizePicks fetch keeps the previous kicker lines for the same week.

### Defense table

Each league has a Defense table below the flex tiebreaker: your defenses (starter and bench), then the next 8 best unrostered DEF by Sleeper projection (`DEFENSE` in the data file, `<key>-t-def` in the page).

* Opp implied total = game total / 2 + this defense's own spread / 2 (spread is negative for the favorite). Game lines come from ESPN's public scoreboard (`site.api.espn.com`, DraftKings odds) through plain `urllib`.
* Prop-implied pts = Sleeper's projected DEF stat line scored with the league's settings, minus the points-allowed buckets, plus the expected points-allowed score for the opponent's implied total. The opponent's score is modelled as 14 scoring chances worth 7 (touchdown) or 3 (field goal), 77% of expected points from touchdowns, then scored with the league's own `pts_allow_*` settings. Yards-allowed buckets stay as Sleeper projects them.
* A game with no line yet, a game already played, or a bye shows dashes and falls back to the Sleeper projection (nothing is guessed). If ESPN is unreachable the previous lines for the same week are kept; the as-of line ends with "game lines as of ..." (or "game lines not available").

### Kicker table

Each league has a Kickers table below Defense: your kickers (starter, then bench), then the best available unrostered kickers until the table has 10 rows (`KICKERS` in the data file, `<key>-t-kick` on the page). If you roster more than 10 kickers, all of them are shown. If fewer than 10 kickers qualify, the table is shorter.

* Availability matches the waiver flex list: not rostered anywhere, has a team, the game is not complete, and the player is not Out, IR, PUP, Sus, NA, or Doubtful. Bye and already-played kickers are not added from waivers. Your own kickers stay on the table even on a bye or after they have played.
* Sleeper proj is the Sleeper stat line scored with this league's kicking settings (extra points, field-goal distance buckets, and miss penalties when the league has them). Sleeper publishes 50+ makes as one bucket. A league that pays a higher rate for 60+ is scored at its 50-59 rate for that bucket, because the 60+ share is not published. A played stat line that has only a total with no distance buckets cannot be re-scored; that final is not filled in by guessing.
* Fieldwork does not post kicker markets. FG made and Kicking pts are the PrizePicks two-way over/under (standard line). Alternate "demon" and "goblin" prices, and over-only prices, are not used. Kicking points are 3 per field goal and 1 per extra point. When both lines are posted, extra points are kicking points minus 3 times field goals, and the field-goal line is spread across Sleeper's distance mix, then scored with this league's settings. A single line scales that Sleeper shape so the posted stat matches. Miss penalties are not in the markets and are not deducted. If a line is missing, or the two lines cannot be field goals and extra points, or Sleeper has no distance mix for an uneven league, that cell is a dash.
* FP rank is the FantasyPros weekly kicker rank (`k.php`), colored inside this table only.
* Yahoo rank is the Yahoo Sports weekly kicker consensus, colored inside this table only.

### Waiver QBs

Each league has a Waiver QBs table below Kickers: your quarterbacks (starter, then bench), then every available unrostered quarterback (`QBS` in the data file, `<key>-t-qb` on the page).

* Your own quarterbacks stay on the table even on a bye or after they have played, so the wire can be compared with the quarterback already rostered.
* Availability matches the waiver flex list: not rostered anywhere, has a team, the game is not complete, and the player is not Out, IR, PUP, Sus, NA, or Doubtful. There is no top-N cutoff. A quarterback Sleeper projects at zero, with no posted passing line, is left off. The row would be empty, and he is not a pickup this week. Anyone with a projection above zero, or a posted passing-yard or passing-TD line, is included.
* Sleeper proj is the Sleeper stat line scored with this league's settings. Prop-implied pts uses only the posted Fieldwork lines, scored with this league's own rates: passing yards at `pass_yd`, passing TDs at `pass_td`, interceptions at `pass_int`, rushing yards at `rush_yd`, and the anytime-TD probability at `rush_td` (the quarterback scoring the touchdown, not throwing it). A missing line is left out. It is not filled in as zero, and the cell is a dash. Fumbles and yardage bonuses are not in these lines. The skill-player formula (0.1 per yard, 1 per reception, 6 times the anytime-TD probability) is not used for this column.
* Pass yds, Pass TDs, Rush yds and Int are the Fieldwork consensus lines. Anytime TD is the DraftKings price, with the range across books when they differ, the same cell the other tables use.
* FP rank is the FantasyPros weekly quarterback rank (`qb.php`), colored inside this table only.
* Yahoo rank is the Yahoo Sports weekly quarterback consensus, colored inside this table only.

### Waiver TEs

Each league has a Waiver TEs table below Waiver QBs and above Starters: your tight ends (starter, then bench), then the 12 best available unrostered tight ends (`TES` in the data file, `<key>-t-te` on the page). An older encrypted report with no `TES` key still renders: the table is empty until the next refresh.

* Your own tight ends stay on the table even on a bye or after they have played, including a tight end started at FLEX, so the wire can be compared with the tight end already rostered.
* Availability matches the waiver flex list: not rostered anywhere, has a team, the game is not complete, and the player is not Out, IR, PUP, Sus, NA, or Doubtful. The free-agent side keeps the 12 highest Sleeper projections under this league's scoring. A tight end Sleeper projects at zero, with no posted receiving line, is left off.
* Sleeper proj is the Sleeper stat line scored with this league's settings. Prop-implied pts uses the posted Fieldwork lines, scored with this league's own rates: rushing yards, receiving yards, receptions (half PPR or full PPR, plus `bonus_rec_te` when the league has one), and the anytime-TD probability at the receiving-TD rate. A missing line is left out. It is not filled in as zero, and the cell is a dash.
* Rush yds, Rec yds and Rec are the Fieldwork consensus lines. Anytime TD is the DraftKings price, with the range across books when they differ, the same cell the other tables use.
* FP rank is the FantasyPros weekly tight-end rank (`half-point-ppr-te.php` for Best League, `ppr-te.php` for the others), colored inside this table only.
* Yahoo rank is the Yahoo Sports weekly tight-end consensus for the same scoring, colored inside this table only.

### Top keepers (Best League and Oopsilons only)

Best League and Oopsilons weekly reports have a Top keepers section after the waiver table and before league setup (`KEEPERS` in the data file, `<key>-t-keep` on the page). ZBT and SpaceX do not. It is the keep list for next season, from current rosters. The same `python tools/update.py` run fills it. The section stays inside the encrypted weekly report.

* Cost is this year's draft round minus 2. A 3rd-round pick costs a 1st, and that is the earliest keep. A 1st- or 2nd-round pick cannot be kept and is not floored to a 1st-round cost. The latest cost is a 9th. A player with no pick in that draft costs a 9th. A trade does not change the round. The round is the round on this year's pick, including a keeper pick, so a second keep is another two rounds cheaper. Sleeper's `max_keepers` is a per-team cap and is not this rule. If a completed draft kept someone later than the 9th, the table still caps the cost at 9 and says so under the table.
* A player marked keeper in both of the previous two seasons is left off the ranking, as is a player whose pick this year is in the 1st or 2nd round. The two lists are separate footnotes. Nothing is hardcoded to one player. Years left on each ranked row is 2 when he was not a keeper in this year's draft, and 1 when he was kept this year but not the year before. A player with 0 years left is the two-year case and is not put back on the top 24.
* Value is the pick discount: the middle pick of the keep round minus where he would be drafted today. Today's slot is his FantasyPros rest-of-season overall rank (`ros-half-point-ppr-overall` for Best League, `ros-ppr-overall` for Oopsilons). Sleeper ADP is used only when that rank is missing. A rank already around the keep round scores about zero. Defenses are left off: 2026 Sleeper half-PPR ADP for the 32 defenses starts at pick 95, and 30 of 32 are after round 9. A missing draft slot is a dash, and that player is omitted rather than scored as zero. The table shows at most 24.

### Weather column

Every weekly-report player table (flex, defense, kickers, waiver QBs, waiver TEs, starters, bench, waivers) has a Weather column. It is the Open-Meteo model forecast for the kickoff hour, at the stadium on that week's ESPN schedule. It is not a station observation, including after the game has started. Neutral and international games use that stadium, not the home team's city. Both teams in a game share one forecast. Results are cached under `.cache/` for 45 minutes and requested in one batch per run.

* Outdoor: temperature °F, wind mph, conditions, plus precipitation chance when it is at least 30% and amount when it is at least 0.05 in.
* `(dome)` is a confirmed fixed roof (Allegiant, Caesars Superdome, Ford Field, U.S. Bank). No outdoor numbers are shown.
* `(roof ?)` is a retractable roof (AT&T, Lucas Oil, Mercedes-Benz, NRG, State Farm, and Santiago Bernabéu). The numbers are the outdoor forecast. The roof may be open or closed; that is not predicted.
* `(covered)` is SoFi's fixed canopy with open sides. Temperature and wind are outdoor. Precipitation may not reach the field.
* `(indoor ?)` is a building ESPN marks indoor that is not in the stadium table. No outdoor numbers.
* A neutral or non-US game also names the city (`Madrid`, `London`).
* `(final)` means the game has been played. `(kickoff)` means it is in progress. In both cases the numbers are still the Open-Meteo model value for the kickoff hour, not a measured observation. `Bye`, `no forecast` (past the model's 16-day horizon), `no obs` (that kickoff hour was missing from the model feed), and a dash were not filled in.
* ESPN's own indoor flag is not treated as a roof decision. It stays true for retractable roofs all season.

### Local run

```
python tools/update.py                    # honors the gate
FORCE=true python tools/update.py         # always runs
FORCE=true FH_OUT_DIR=/tmp/out python tools/update.py   # write elsewhere (testing)
FH_NOW=2026-10-25T17:00:00Z python tools/update.py      # pretend it is another time (test the gate)
```

Requires Python 3.9+ (`pip install -r tools/requirements.txt` gives zoneinfo data and `cryptography`). The weekly report also needs `FH_REPORT_PASSWORD` (the existing repository secret). There is no weather API key. The run needs HTTPS to Sleeper, Fieldwork, FantasyPros, `partners.fantasypros.com` (Yahoo Sports consensus), ESPN, `api.open-meteo.com`, and `partner-api.prizepicks.com` (kicker over/unders). An unrecognized stadium may also call OpenStreetMap Nominatim once; a miss stays a dash. `.cache/` (Sleeper players dump, about 10 MB, refreshed daily, plus a short-lived weather cache) is git-ignored.

```
FH_REPORT_PASSWORD='…' FORCE=true python tools/update.py
FH_REPORT_PASSWORD='…' FORCE=true FH_OUT_DIR=/tmp/fh-out python tools/update.py
python tools/seal.py check
```

`check` confirms the password and that every `*-report.js` decrypts. The files are ciphertext. Do not commit a plaintext copy.

### Manual fixes

`tools/overrides.json` holds hand-entered fixes (for example a player Fieldwork lists under another name). Each entry is scoped to a `week` and ignored once the week rolls over, so stale fixes cannot leak into a new week.

## Buttons in the header

* **Refresh everything**: the single header button. It triggers the GitHub Actions update (rosters, Sleeper projections, props, FantasyPros ranks, Yahoo ranks) and then reloads the data. Needs a one-time fine-grained token (stored only in the browser).
* **Refresh everything**: asks GitHub to run the update workflow now (`force=true`), waits for it to finish, reloads the four data files and redraws without reloading the page.
  * First click shows a one-time setup: create a fine-grained personal access token at https://github.com/settings/personal-access-tokens/new with Repository access: only `fantasy-home`, and Repository permissions: Actions: Read and write. Paste it into the panel.
  * The token is stored only in this browser's localStorage under `fh_gh_token`. It is never in the repo. "Forget GitHub token" removes it.
  * The new data is read through the GitHub contents API, so the page shows it right away; the public site itself updates once GitHub Pages redeploys (usually within a minute or two of the commit).
  * A wrong or expired token (401), a token without Actions access (403), a rate limit, a missing workflow (404) and a failed run each show a short message.

### Refresh on Power Rankings and Luck

Each Power Rankings tab and each Luck tab has a **Refresh** button. It asks GitHub to run `.github/workflows/rankings.yml`, which reruns `tools/podcast.py --league all`, `tools/power.py --league all`, and `tools/playoffs.py --league all`, then commits the `*-power-data.js`, `*-podcast-data.js`, and `*-playoff-data.js` files if they changed. It does not touch the weekly reports or the report password.

* The button uses the same browser token as Refresh everything (`localStorage` key `fh_gh_token`). Nothing is committed to the repo.
* If that token is already saved, Refresh just runs. The first time, the panel asks for a fine-grained personal access token: repository **fantasy-home** only, permission **Actions: Read and write**.
* The new snapshots are read from the GitHub contents API and both tabs redraw. The public site updates when GitHub Pages redeploys.
* The button stays available while the weekly report is still locked.

## Power Rankings and luck report (all leagues)

Every league (each tab of `index.html`, and the standalone `best-league.html`, `zbt.html`, `oopsilons.html`, `spacex-ff.html`) has three sub-tabs, in this order: **Power Rankings** (the default), **Luck report** and **Weekly report**. Power Rankings and the luck report are open to everyone; only the Weekly report asks for the password (see below), and only when it is clicked. Links on the home page: `#<league>` (Power Rankings), `#<league>-luck`, `#<league>-report`, with league = `best`, `zbt`, `oops` or `spacex`; older links `#<league>-power` and `#<league>-podcast` (luck) still work. Standalone pages use `#power`, `#luck` (or `#podcast`) and `#report`; no hash opens Power Rankings.

Both views are static snapshots. `python tools/podcast.py --league KEY [last_week]` writes `<key>-podcast-data.js` (Sleeper data only, rendered by `podcast.js`) and `python tools/power.py --league KEY [sims]` writes `<key>-power-data.js` (rendered by `power.js`); `--league all` does every league in `tools/leagues.py` (default `best`). `python tools/playoffs.py --league KEY` writes `<key>-playoff-data.js` (rendered by `playoffs.js` under Power Rankings). The scheduled update commits `*-report.js` and, on the same gate, the power, luck, and playoff snapshots. Refresh everything runs that workflow with `force=true`. **Refresh** on the Power Rankings and Luck tabs runs `.github/workflows/rankings.yml`, which reruns those tools for all four leagues and commits the snapshot files. Running the two tools by hand still works. Both tools count a week as completed once every NFL game that week is final, or every starter in every matchup has finished, even when `/state/nfl` still shows that week or has already moved on, and before `last_scored_leg` moves. A matchup whose starters are all finished counts in the power rankings record on its own. Injury misses are charged to the team holding the player that week; long-term return timelines live in `LONG_TERM` in `tools/podcast.py` (with source links) and need a manual check before each re-run. The W8* (current week) point uses the live week: Sleeper's `matchups/<week>` points for starters whose game is over (final) or under way (points so far, plus the rest of their value scaled by the game time left from Sleeper's scores feed), and simulates only players still to play; the current week comes from `last_scored_leg` + 1, checked against `/state/nfl`. The odds charts show each team's record next to its line label and in the legend (`(W-L)`, or `W-L-T` with ties), from completed weeks only (`last`, Sleeper's last scored week; the caption says which week); hover shows the record after each week. These come from the `recs` field (`{roster_id: [[W,L,T] after week 1, ...]}`) that `tools/power.py` writes; `python tools/records.py [--league KEY|all]` appends just that field to an existing power data file without re-running the simulation.

**Best League model frozen.** The user asked not to change the Best League model until they say so. `FROZEN` in `tools/leagues.py` keeps Best on the settings its live files were made with: TAU0 4.6 (instead of the 5.5 from `tools/power_cal.json`) and the injury list as checked Oct 31 (`LONG_TERM_OCT31` in `tools/podcast.py`, no `ACTIVATED` overrides). Both Best files were re-run after week 8 (Nov 2, night) with these frozen settings (fresh Sleeper inputs only). Remove the `best` entry from `FROZEN` to put Best on the current list and calibration.

Power Rankings also shows public playoff views for every league, from `tools/playoffs.py`. Matchup previews use Sleeper's recorded bracket winners when they exist. If Sleeper has not filled those winners yet, the next round's pairings, including placement games fed by losers, come from the previous round's final scores. A week is described as under way only after an NFL game that week has actually started. Head-to-head playoff history walks `previous_league_id`, keeps winners-bracket games only, matches managers by Sleeper user id, and labels the current team names. The page caption is written for the league: it names the seasons covered, and a league with no earlier meetings says so. Past champions and playoff finishes list each earlier season's champion, runner-up, and 3rd place, plus each current manager's playoff record, including the championship and placement games. Seed history shows which seeds won titles and which lower seeds pulled upsets, including placement games. A first-season league says that history is not there yet. Playoff schedule outlook is the same Weeks 15-17 opponent rating as the weekly report (fantasy points allowed to that position, divided by the league average; above 1.00 is easier), averaged over each team's current starters, by week and overall. These snapshots do not change the championship, playoff, or bye odds model.

The odds chart on Power Rankings has five toggles: Playoff %, Bye %, Championship %, Reach the final, and last place (12th place, or 14th place in ZBT). Each point uses only information known at that time. Championship odds continue through the playoff weeks. Reach the final uses those same winners-bracket games, so a team's reach-the-final chance is at least its championship chance. Last place is the chance of finishing last, from the consolation bracket after the playoff field is set. In the 12-team leagues, last is 12th and is the loser of the consolation game for 11th and 12th. In ZBT, last is 14th and is the consolation team with no placement game. A decided winners-bracket game uses the real result. The current playoff week counts finished starters at their real points and unfinished starters with the remaining projection. A team out of the winners bracket is 0 for the title; the champion is 100.

How the power model works: each current-roster player is valued at his own season points per game, weighted gp/(gp+7), plus his Sleeper projection that week for the rest (zero on byes, this week's Out/IR tags and `LONG_TERM` absences from `tools/podcast.py`); a team's weekly mean is its best legal lineup. It simulates the rest of the regular season and Sleeper's fixed playoff bracket (10,000 runs by default, fixed seed), plus a random-opponent run for the schedule effect. Each run also draws a persistent team-strength offset with sd 1/sqrt(1/TAU0^2 + weeks/22.9^2); `FH_POWER_TAU0` overrides the preseason size (TAU0 in `tools/power_cal.json`; 4.6 reproduces the pre-update14 numbers). Future injuries are simulated (`tools/injury.py`): per-game absence rates by position and how many games an absence lasts, measured from Sleeper game logs 2021–25 (`python tools/injury.py` reproduces them). Each team gets 2,000 injury paths (`FH_POWER_PATHS`). When starters are out, the best lineup re-forms from the bench plus waiver fill-ins (the 3rd/4th-best unrostered player at each position). Team means are the injury-path averages, and each simulated season follows one path. Weekly noise drops to sqrt(sd^2 - injury week-to-week variance) so the total spread still matches real scores. Team edges over the league mean are scaled by beta_t = 1 - (1 - 0.51)*7.6/(7.6 + t) after week t (0.51 preseason). The preseason prior (`tools/draftprior.py`) is the injury-averaged best lineup of drafted players at Sleeper preseason projections. The "Pre-draft" point uses only keeper surplus x 0.95 (keeper value over replacement minus that of players with ADP near his pick), with extra uncertainty for the draft and the unknown rosters' injuries. Constants come from `tools/power_cal.json`, written by `python tools/power_calibrate.py --write`: a league with at least 36 past team-seasons (only Best League, 2022–25) uses its own fit; the others use the fit pooled over all leagues' history (Best League keeps TAU0 4.6 while frozen, see above).

## Password lock (encrypted data)

Only the weekly reports (rosters, lineups, waivers) are behind a password. The weekly report data files (`*-report.js`) hold only ciphertext; `lock.js` shows a password prompt inside the Weekly report view and decrypts in the browser (WebCrypto). Power Rankings and the luck report stay open to everyone in every league: the `*-podcast-data.js` and `*-power-data.js` files are plaintext on purpose, pages open on Power Rankings with no prompt, and the prompt appears only in the Weekly report sub-tab. Refresh everything and the token panel only appear after unlocking.

* Crypto (`tools/seal.py`): password -> PBKDF2-SHA256 (600,000 iterations, public salt in `tools/lock.json`) -> master key; each file and each write gets a fresh random salt (HKDF-SHA256 -> AES-256-GCM key) and a fresh random IV. `tools/lock.json` also holds an encrypted check value, so a wrong password fails the build instead of writing files nobody can open.
* The password is read from env `FH_REPORT_PASSWORD` (the Action uses the repository secret of the same name). Without it, `tools/update.py` exits with an error and writes nothing (`tools/podcast.py` and `tools/power.py` don't need it). The workflow also runs `python tools/seal.py verify` before committing.
* "Remember on this device" stores the derived master key (not the password) in localStorage; the **Lock** link in the header forgets it.
* Change the password: `FH_REPORT_PASSWORD_OLD=<old> FH_REPORT_PASSWORD=<new> python tools/seal.py init`, commit `tools/lock.json` and the `*-report.js` files, and update the secret.
* `python tools/seal.py check` confirms the password and that every report data file decrypts. Needs `pip install cryptography`.
* Git history from before the lock still has plaintext data files.

## Pages and files

* `index.html`: tabbed home, one tab per league. Standalone pages: `best-league.html`, `zbt.html`, `oopsilons.html`, `spacex-ff.html`.
* `style.css`, `lock.js` (password gate and decryption), `report-core.js` (renders the tables and text), `refresh.js` (Refresh everything), `refresh-rank.js` (Refresh on Power Rankings and Luck).
* `podcast.js` (sub-tabs, luck report), `power.js` (Power Rankings and odds charts), `playoffs.js` (playoff history and schedule outlook); data: `<key>-podcast-data.js`, `<key>-power-data.js`, `<key>-playoff-data.js` (plaintext snapshots from `tools/podcast.py` / `tools/power.py` / `tools/playoffs.py`).
* `*-report.js`: generated data files. Do not edit by hand; changes are overwritten by the next run.
* `tools/`: `update.py` (orchestration and gate), `sources.py` (Sleeper, Fieldwork, FantasyPros, Yahoo Sports consensus, ESPN fetchers), `build.py` (scoring, props, ranks, waiver list, text), `keepers.py` (Best League and Oopsilons top-keeper table), `overrides.json`.
* `.github/workflows/update.yml`: the hourly schedule for weekly reports and for power rankings and luck. `.github/workflows/rankings.yml`: on-demand power rankings and luck.

## Week roll-over

Nothing to do by hand. Sleeper switches `week` on its own (around Tuesday). Until Fieldwork, FantasyPros, and the Yahoo Sports consensus publish the new week, the props, FP, and Yahoo cells show dashes (the log says so); the next hourly or daily run fills them in. To keep a copy of an old week, copy the league page to `weeks/<league>-week<N>.html` before it rolls (optional).

## Setup checklist (once)

1. Push this repo to `main` (a token with the `workflow` scope, or a Workflows permission for fine-grained tokens, is needed to push `.github/workflows/`).
2. Settings, Actions, General: Workflow permissions: Read and write (the workflow also declares `contents: write`).
3. Run the "Update fantasy data" workflow once from the Actions tab to confirm the runner can reach Sleeper, Fieldwork, FantasyPros, ESPN, and Open-Meteo (the log shows "ESPN game lines: N teams" and "weather: N teams"; N for lines should be about 2 per game).
4. Rankings Refresh needs no new secret. After `.github/workflows/rankings.yml` is on `main`, the same Actions token as Refresh everything can start it. Workflow permissions stay Read and write, which the hourly update already requires.
