#!/usr/bin/env bash
# Kickstarts (schedule, push, a normal workflow_dispatch) leave without
# queueing when a loop is already active. A handoff from a loop that is
# about to exit must proceed so it can take the lock when the parent releases it.
# Outside the game window every trigger exits.
set -euo pipefail
cd "$(dirname "$0")/.."
# shellcheck source=gameday_active.sh
source "$(dirname "$0")/gameday_active.sh"

proceed() {
  echo "proceed=$1" >> "${GITHUB_OUTPUT:?}"
}

if ! python3 tools/gameday.py inside; then
  echo "Outside the game window; not starting the loop."
  proceed false
  exit 0
fi

if [ "${HANDOFF:-false}" = "true" ]; then
  echo "Handoff from the running loop; this run will take the concurrency lock when the parent exits."
  proceed true
  exit 0
fi

gameday_loop_active
if [ "$GAMEDAY_ACTIVE" = "yes" ]; then
  echo "A game-day loop is already active; kickstart exiting."
  proceed false
  exit 0
fi

if [ "$GAMEDAY_ACTIVE" = "unknown" ]; then
  echo "Could not list workflow runs; starting and letting concurrency serialize."
fi
echo "No loop is active; starting one."
proceed true
