#!/usr/bin/env bash
# Kickstarts (schedule, push, a normal workflow_dispatch) leave without
# queueing when a loop is already active. A handoff from a loop that is
# about to exit must proceed so it can take the lock when the parent releases it.
# The stay-alive loop may start on any day, including between game days.
#
# Previous gate, for an easy revert: if `python3 tools/gameday.py inside`
# failed, print "Outside the game window; not starting the loop." and set
# proceed=false. That is why a late Saturday cron missed the 1:30 PM PT lock.
set -euo pipefail
cd "$(dirname "$0")/.."
# shellcheck source=gameday_active.sh
source "$(dirname "$0")/gameday_active.sh"

proceed() {
  echo "proceed=$1" >> "${GITHUB_OUTPUT:?}"
}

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
