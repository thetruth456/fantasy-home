#!/usr/bin/env bash
# Runs inside the gameday-loop concurrency group. A kickstart that queued
# behind the real loop gets the lock only after that loop exits; it should
# then leave, not start a second refresh. A handoff is the successor and
# must not treat the parent (or itself) as a reason to skip.
set -euo pipefail
cd "$(dirname "$0")/.."
# shellcheck source=gameday_active.sh
source "$(dirname "$0")/gameday_active.sh"

skip() {
  echo "skip=$1" >> "${GITHUB_OUTPUT:?}"
}

if [ "${HANDOFF:-false}" = "true" ]; then
  echo "Handoff; this run takes over the loop."
  skip false
  exit 0
fi

gameday_loop_active
if [ "$GAMEDAY_ACTIVE" = "yes" ]; then
  echo "Another game-day loop is active; this kickstart is exiting."
  skip true
  exit 0
fi
skip false
