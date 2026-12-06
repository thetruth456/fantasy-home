#!/usr/bin/env bash
# Called from update.yml's scheduled runs. If this cron landed inside the
# game window and no loop is active, dispatch one. A loop that is already
# running is left alone. Never prints secrets. Failure here must not fail
# the backup refresh (the workflow step is continue-on-error).
set -euo pipefail
cd "$(dirname "$0")/.."
# shellcheck source=gameday_active.sh
source "$(dirname "$0")/gameday_active.sh"

if ! python3 tools/gameday.py inside; then
  echo "Outside the game window; not starting the loop."
  exit 0
fi

gameday_loop_active
if [ "$GAMEDAY_ACTIVE" = "yes" ]; then
  echo "A game-day loop is already active; not dispatching another."
  exit 0
fi

if [ -z "${GITHUB_REPOSITORY:-}" ] || [ -z "${GH_TOKEN:-}" ]; then
  echo "No GitHub token; the window is open but the loop was not dispatched." >&2
  exit 1
fi

echo "Dispatching the game-day loop."
gh api --method POST "repos/${GITHUB_REPOSITORY}/actions/workflows/gameday-loop.yml/dispatches" --input - <<EOF
{"ref":"${GITHUB_REF_NAME:?}","inputs":{"handoff":"false"}}
EOF
