#!/bin/bash
# Run the career-site watcher on this Mac and publish its state to the "watch-data" branch.
# Workday refuses most requests from GitHub's runners (429), but answers a home connection read slowly,
# so this Mac does the reading. Installed as a 30-minute launchd job by tools/install_watch_mac.sh.
# Uses a separate worktree (../claude-jobs-watch-state), so it never touches the main checkout's files.
set -u
# The installer copies this script out of the repository and passes the clone's path, so the clone's own files stay untouched.
REPO="${1:-$(cd "$(dirname "$0")/.." && pwd)}"
STATE="$REPO/../claude-jobs-watch-state"
LOCK="$HOME/.claude-jobs-watch.lock"
mkdir "$LOCK" 2>/dev/null || { [ -n "$(find "$LOCK" -maxdepth 0 -mmin +60 2>/dev/null)" ] && rmdir "$LOCK" && mkdir "$LOCK"; } || exit 0
trap 'rmdir "$LOCK" 2>/dev/null' EXIT
echo "== $(date '+%Y-%m-%d %H:%M')"
# Code: the newest watch.py and boards.json from main, read without changing the main checkout.
CODE="$(mktemp -d)"; trap 'rmdir "$LOCK" 2>/dev/null; rm -rf "$CODE"' EXIT
git -C "$REPO" fetch -q origin main watch-data 2>/dev/null || git -C "$REPO" fetch -q origin main || exit 1
# Until the watcher is merged, use its branch.
BR=origin/main; git -C "$REPO" cat-file -e origin/main:watch.py 2>/dev/null || { git -C "$REPO" fetch -q origin ats-watch; BR=origin/ats-watch; }
git -C "$REPO" archive "$BR" | tar -x -C "$CODE"
# State: the watch-data branch in its own worktree.
if [ ! -e "$STATE/.git" ]; then
  if git -C "$REPO" rev-parse -q --verify origin/watch-data >/dev/null; then
    git -C "$REPO" worktree add -q -B watch-data "$STATE" origin/watch-data
  else
    git -C "$REPO" worktree add -q --detach "$STATE" && git -C "$STATE" switch -q --orphan watch-data
  fi
fi
git -C "$STATE" pull -q --rebase origin watch-data 2>/dev/null
python3 "$CODE/watch.py" --state "$STATE" || exit 1
git -C "$STATE" add -A
git -C "$STATE" diff --cached --quiet && exit 0
git -C "$STATE" commit -q -m "Watch career sites $(date -u +%Y-%m-%dT%H:%MZ)"
git -C "$STATE" push -q origin HEAD:refs/heads/watch-data
