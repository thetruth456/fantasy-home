#!/usr/bin/env bash
# Shared "is a game-day loop already in the queue?" check.
# Sets GAMEDAY_ACTIVE=yes|no|unknown. Does not exit. Does not print tokens.
# Source this; do not execute it on its own.

gameday_loop_active() {
  GAMEDAY_ACTIVE=unknown
  if [ -z "${GH_TOKEN:-}" ] && [ -n "${GITHUB_TOKEN:-}" ]; then
    export GH_TOKEN="$GITHUB_TOKEN"
  fi
  if [ -z "${GITHUB_REPOSITORY:-}" ] || [ -z "${GH_TOKEN:-}" ]; then
    return 0
  fi
  local n
  if ! n=$(gh api "repos/${GITHUB_REPOSITORY}/actions/workflows/gameday-loop.yml/runs?per_page=40" \
      --jq "[.workflow_runs[] | select(.id != ${GITHUB_RUN_ID:-0} and (.status == \"queued\" or .status == \"in_progress\" or .status == \"waiting\" or .status == \"requested\" or .status == \"pending\"))] | length"); then
    GAMEDAY_ACTIVE=unknown
    return 0
  fi
  if [ "${n:-0}" != "0" ]; then
    GAMEDAY_ACTIVE=yes
  else
    GAMEDAY_ACTIVE=no
  fi
}
