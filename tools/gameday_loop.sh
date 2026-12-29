#!/usr/bin/env bash
# After the first refresh: sleep until the earlier of 60 minutes after that
# refresh started and ~15 minutes before the next known kickoff, refresh
# again, repeat. Before the job reaches 5h30m, or before a sleep that would
# run into that cap, dispatch a fresh run (handoff=true) and exit.
# Outside the game window, exit. A killed runner cannot dispatch, so the
# sleep is skipped when it would reach the cap.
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

while true; do
  pull_latest
  if [ -f "$REFRESH_FILE" ]; then
    FH_REFRESH_START="$(cat "$REFRESH_FILE")"
  else
    FH_REFRESH_START="$FH_JOB_START"
  fi
  export FH_REFRESH_START

  if ! python3 tools/gameday.py inside; then
    echo "Outside the game window; loop stopping."
    exit 0
  fi
  if python3 tools/gameday.py sleep-crosses-budget; then
    handoff
  fi
  secs="$(python3 tools/gameday.py sleep-seconds)"
  if [ "$secs" -gt 0 ]; then
    echo "Sleeping ${secs}s until the next hourly or pre-lock refresh."
    sleep "$secs"
  fi
  pull_latest
  if ! python3 tools/gameday.py inside; then
    echo "Outside the game window; loop stopping."
    exit 0
  fi
  if python3 tools/gameday.py handoff-due; then
    handoff
  fi
  if ! timeout 40m bash tools/gameday_cycle.sh; then
    echo "Refresh failed; will try again on the next cadence." >&2
  fi
done
