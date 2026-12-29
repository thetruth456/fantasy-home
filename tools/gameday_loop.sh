#!/usr/bin/env bash
# Stay-alive refresh loop. During a game window: sleep until the earlier of
# 60 minutes after the last refresh and ~15 minutes before the next kickoff,
# then refresh. Between game days: do not exit; sleep until the next window
# start or pre-lock wake. Sleeps are capped by the 5h30m job budget; when
# that cap is reached, dispatch a fresh run (handoff=true) and exit.
# A killed runner cannot dispatch, so a sleep never runs past the cap.
#
# Previous loop, for an easy revert: after each refresh, if
# `python3 tools/gameday.py inside` failed, print
# "Outside the game window; loop stopping." and exit 0. GitHub cron was
# then the only restart, and a late or skipped cron missed the first lock
# of the day. Restore those two `inside` checks and the matching exits.
#
# Previous cadence, for an easy revert: sleep until 60 minutes after the
# previous refresh start, with no pre-lock wake. Restore sleep-seconds in
# tools/gameday.py to the hourly-only rule and this file's old log line.
set -euo pipefail
cd "$(dirname "$0")/.."

JOB_START_FILE="${RUNNER_TEMP:-/tmp}/gameday-job-start"
REFRESH_FILE="${RUNNER_TEMP:-/tmp}/gameday-refresh-start"
FH_JOB_START="$(cat "$JOB_START_FILE")"
export FH_JOB_START

# Pick up a merge that landed while this job was already running. The
# concurrency group still allows only one loop; this checkout is the same job.
pull_latest() {
  local branch="${GITHUB_REF_NAME:-}"
  if [ -z "$branch" ]; then
    return 0
  fi
  if git pull --rebase -X theirs origin "$branch"; then
    return 0
  fi
  echo "Could not pull latest loop scripts; continuing with this checkout." >&2
  git rebase --abort >/dev/null 2>&1 || true
}

handoff() {
  echo "Dispatching a fresh game-day loop before the 5h30m job limit."
  local i
  for i in 1 2 3; do
    if gh api --method POST "repos/${GITHUB_REPOSITORY:?}/actions/workflows/gameday-loop.yml/dispatches" --input - <<EOF
{"ref":"${GITHUB_REF_NAME:?}","inputs":{"handoff":"true"}}
EOF
    then
      echo "Successor dispatched."
      exit 0
    fi
    echo "Dispatch failed (attempt $i); retrying." >&2
    sleep $((i * 5))
  done
  echo "Could not dispatch a successor." >&2
  exit 1
}

refresh_now() {
  if ! timeout 40m bash tools/gameday_cycle.sh; then
    echo "Refresh failed; will try again on the next cadence." >&2
  fi
}

while true; do
  pull_latest
  if [ -f "$REFRESH_FILE" ]; then
    FH_REFRESH_START="$(cat "$REFRESH_FILE")"
    export FH_REFRESH_START
  else
    unset FH_REFRESH_START || true
  fi

  remain="$(python3 tools/gameday.py budget-remaining)"
  if [ "$remain" -le 0 ]; then
    handoff
  fi
  if python3 tools/gameday.py handoff-due && python3 tools/gameday.py refresh-due; then
    # Not enough reserve left to refresh and still dispatch.
    handoff
  fi
  if python3 tools/gameday.py refresh-due; then
    refresh_now
    FH_REFRESH_START="$(cat "$REFRESH_FILE")"
    export FH_REFRESH_START
  fi

  remain="$(python3 tools/gameday.py budget-remaining)"
  if [ "$remain" -le 0 ]; then
    handoff
  fi
  secs="$(python3 tools/gameday.py sleep-seconds)"
  if [ "$secs" -gt "$remain" ]; then
    echo "Sleeping ${remain}s until the job budget, then handing off."
    if [ "$remain" -gt 0 ]; then
      sleep "$remain"
    fi
    handoff
  fi
  if [ "$secs" -gt 0 ]; then
    echo "Sleeping ${secs}s until the next hourly, pre-lock, or game-day wake."
    sleep "$secs"
  fi
done
