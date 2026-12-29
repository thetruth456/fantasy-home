#!/usr/bin/env bash
# One game-day refresh: the same work as .github/workflows/update.yml.
# Weekly reports (encrypted; the password stays in the environment and is never
# printed), then power rankings and luck. Commit only files that changed.
# pull --rebase before every push so a concurrent update.yml or rankings.yml
# run fast-forwards when it can and replays our commit when it cannot.
# Never force-push.
set -euo pipefail
cd "$(dirname "$0")/.."
export GIT_TERMINAL_PROMPT=0
export FORCE=false
# Let update.py treat a live kickoff window as a reason to write, even on a
# day the hardcoded hourly window is closed. Previous cycle, for a revert:
# leave FH_KICKOFF_GATE unset and keep the hardcoded window as the only
# hourly gate.
export FH_KICKOFF_GATE=true

STAMP_FILE="${RUNNER_TEMP:-/tmp}/gameday-refresh-start"
date +%s > "$STAMP_FILE"
echo "Starting game-day refresh."

branch="${GITHUB_REF_NAME:?}"
if [ "$(git rev-parse --abbrev-ref HEAD)" != "$branch" ]; then
  git checkout "$branch"
fi
git config user.name "fantasy-data-bot"
git config user.email "fantasy-data-bot@users.noreply.github.com"
# A loop that was already running when main changed still has the old
# checkout until it pulls. Refreshing tools here lets the next sleep use
# the new pre-lock schedule without starting a second loop.
if ! git pull --rebase -X theirs origin "$branch"; then
  echo "Could not pull latest scripts before refresh; continuing." >&2
  git rebase --abort >/dev/null 2>&1 || true
fi

PUSHED=0

push_with_retry() {
  local i
  for i in 1 2 3; do
    if ! git pull --rebase -X theirs origin "$branch"; then
      echo "Rebase failed (attempt $i); aborting and retrying" >&2
      git rebase --abort || true
      sleep $((i * 2))
      continue
    fi
    if git push origin "HEAD:${branch}"; then
      PUSHED=1
      return 0
    fi
    echo "Push rejected (attempt $i); rebasing and retrying" >&2
    sleep $((i * 2))
  done
  echo "Could not push after 3 attempts" >&2
  return 1
}

out="${RUNNER_TEMP:-/tmp}/gameday-update-output"
: > "$out"
set +e
GITHUB_OUTPUT="$out" python3 tools/update.py
rc=$?
set -e
reports=$(awk -F= '$1=="reports"{print $2}' "$out" | tail -1)
rankings=$(awk -F= '$1=="rankings"{print $2}' "$out" | tail -1)
echo "GAMEDAY_REFRESH_DONE reports=${reports:-missing} rankings=${rankings:-missing} update_exit=${rc}"

if [ "$rc" -eq 0 ] && [ "$reports" = "true" ]; then
  python3 tools/seal.py verify
  git add -- '*-report.js'
  if git diff --cached --quiet; then
    echo "No data change, nothing to commit."
  else
    git commit -m "Update data $(date -u +'%Y-%m-%d %H:%M UTC')"
    push_with_retry
  fi
fi

if [ "$rankings" = "true" ]; then
  python3 tools/podcast.py --league all
  python3 tools/power.py --league all
  python3 tools/playoffs.py --league all
  git add -- \
    best-power-data.js best-podcast-data.js best-playoff-data.js \
    zbt-power-data.js zbt-podcast-data.js zbt-playoff-data.js \
    oops-power-data.js oops-podcast-data.js oops-playoff-data.js \
    spacex-power-data.js spacex-podcast-data.js spacex-playoff-data.js
  extra=$(git diff --cached --name-only | grep -vxE '(best|zbt|oops|spacex)-(power|podcast|playoff)-data\.js' || true)
  if [ -n "$extra" ]; then
    echo "Refusing to commit unexpected files:" >&2
    printf '%s\n' "$extra" >&2
    exit 1
  fi
  if git diff --cached --quiet; then
    echo "No power or luck change, nothing to commit."
  else
    git commit -m "Refresh power rankings, luck, and playoffs $(date -u +'%Y-%m-%d %H:%M UTC')"
    push_with_retry
  fi
fi

if [ "$PUSHED" = "1" ] && [ -n "${GITHUB_REPOSITORY:-}" ]; then
  if [ -z "${GH_TOKEN:-}" ] && [ -n "${GITHUB_TOKEN:-}" ]; then
    export GH_TOKEN="$GITHUB_TOKEN"
  fi
  if [ -n "${GH_TOKEN:-}" ]; then
    gh api -X POST "repos/${GITHUB_REPOSITORY}/pages/builds" || echo "Pages rebuild request failed; continuing."
  fi
fi

if [ "$rc" -ne 0 ]; then
  exit "$rc"
fi
