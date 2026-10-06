#!/usr/bin/env bash
# State handling for the cloud archive workflows (GitHub Actions only).
#
#   ops/cloud-archive/state.sh fetch   # check out branch archive-state into $STATE_DIR, restore SQLite into $WORK
#   ops/cloud-archive/state.sh save    # dump SQLite, commit state.sql.gz + drive-index.json, push archive-state
#
# Needs: STATE_DIR, WORK (set by the workflow), a checkout with push rights
# (permissions: contents: write). The branch is an orphan: it never shares
# history with main and never triggers workflows (pushes made with
# GITHUB_TOKEN do not start new runs).
set -euo pipefail

BRANCH="archive-state"
: "${STATE_DIR:?STATE_DIR is required}"
: "${WORK:?WORK is required}"
DB="$WORK/archive.sqlite3"
BASELINE="$WORK/baseline.json"

fetch() {
  mkdir -p "$WORK"
  if git ls-remote --exit-code --heads origin "$BRANCH" >/dev/null 2>&1; then
    echo "state: fetching branch $BRANCH"
    git fetch --no-tags --depth=1 origin "+refs/heads/$BRANCH:refs/remotes/origin/$BRANCH"
    git worktree add --detach "$STATE_DIR" "origin/$BRANCH"
    echo "STATE_FRESH=false" >> "${GITHUB_ENV:-/dev/null}"
  else
    echo "state: branch $BRANCH does not exist yet; starting fresh"
    git worktree add --detach "$STATE_DIR" HEAD
    git -C "$STATE_DIR" switch --orphan "$BRANCH"
    echo "STATE_FRESH=true" >> "${GITHUB_ENV:-/dev/null}"
  fi
  python3 tools/archive_state.py restore --dump "$STATE_DIR/state.sql.gz" --db "$DB" --baseline "$BASELINE"
}

save() {
  python3 tools/archive_state.py dump --db "$DB" --out "$STATE_DIR/state.sql.gz" --baseline "$BASELINE"
  cd "$STATE_DIR"
  if [ ! -f README.md ]; then
    cat > README.md <<'EOF'
# archive-state

Machine-written state for the Browser Shield cloud archive
(.github/workflows/archive-watv.yml). Do not edit by hand.

- state.sql.gz: gzipped SQL dump of the archive's SQLite checkpoint.
- drive-index.json: Drive file ids, md5 and source URLs for the app folder.

Restore locally: python3 tools/archive_state.py restore --dump state.sql.gz --db /tmp/archive.sqlite3
Roll back one run: git revert the state commit on this branch.
EOF
  fi
  git add -A README.md state.sql.gz $( [ -f drive-index.json ] && echo drive-index.json )
  if git diff --cached --quiet; then
    echo "state: unchanged, nothing to commit"
    return 0
  fi
  git -c user.name="github-actions[bot]" \
      -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
      commit --quiet -m "state: ${MODE:-run} ${GITHUB_RUN_ID:-local}"
  git push --quiet origin "HEAD:refs/heads/$BRANCH"
  echo "state: pushed to $BRANCH"
}

case "${1:-}" in
  fetch) fetch ;;
  save) save ;;
  *) echo "usage: $0 fetch|save" >&2; exit 2 ;;
esac
