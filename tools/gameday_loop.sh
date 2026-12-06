#!/usr/bin/env bash
# After the first refresh: sleep until 60 minutes after that refresh started,
# refresh again, repeat. Before the job reaches 5h30m, or before a sleep that
# would run into that cap, dispatch a fresh run (handoff=true) and exit.
# Outside the game window, exit. A killed runner cannot dispatch, so the
# sleep is skipped when it would reach the cap.
set -euo pipefail
cd "$(dirname "$0")/.."

JOB_START_FILE="${RUNNER_TEMP:-/tmp}/gameday-job-start"
REFRESH_FILE="${RUNNER_TEMP:-/tmp}/gameday-refresh-start"
FH_JOB_START="$(cat "$JOB_START_FILE")"
export FH_JOB_START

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
    echo "Sleeping ${secs}s until 60 minutes after the previous refresh start."
    sleep "$secs"
  fi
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
