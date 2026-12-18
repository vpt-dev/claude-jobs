#!/bin/bash
# Read Reddit job posts on this Mac and publish them to the "reddit-data" branch (reddit.json).
# Reddit refuses GitHub's runners (JSON pages answer 403 "Blocked", RSS answers 429), but answers a home connection,
# so this Mac does the reading: every 15 minutes via launchd (tools/install_reddit_mac.sh), one request every 7 seconds,
# which stays under Reddit's limit for unauthenticated readers. Uses its own worktree (../claude-jobs-reddit-state),
# so it never touches the main checkout's files.
set -u
REPO="${1:-$(cd "$(dirname "$0")/.." && pwd)}"
STATE="$REPO/../claude-jobs-reddit-state"
LOCK="$HOME/.claude-jobs-reddit.lock"
mkdir "$LOCK" 2>/dev/null || { [ -n "$(find "$LOCK" -maxdepth 0 -mmin +30 2>/dev/null)" ] && rmdir "$LOCK" && mkdir "$LOCK"; } || exit 0
CODE="$(mktemp -d)"; trap 'rmdir "$LOCK" 2>/dev/null; rm -rf "$CODE"' EXIT
echo "== $(date '+%Y-%m-%d %H:%M')"
git -C "$REPO" fetch -q origin main reddit-data 2>/dev/null || git -C "$REPO" fetch -q origin main || exit 1
# Until the Reddit reader is merged, use its branch.
BR=origin/main; git -C "$REPO" cat-file -e origin/main:reddit_feed.py 2>/dev/null || { git -C "$REPO" fetch -q origin reddit-feed; BR=origin/reddit-feed; }
git -C "$REPO" archive "$BR" | tar -x -C "$CODE"
if [ ! -e "$STATE/.git" ]; then
  if git -C "$REPO" rev-parse -q --verify origin/reddit-data >/dev/null; then
    git -C "$REPO" worktree add -q -B reddit-data "$STATE" origin/reddit-data
  else
    git -C "$REPO" worktree add -q --detach "$STATE" && git -C "$STATE" switch -q --orphan reddit-data
  fi
fi
git -C "$STATE" pull -q --rebase -X theirs origin reddit-data 2>/dev/null || git -C "$STATE" rebase --abort 2>/dev/null
python3 "$CODE/reddit_feed.py" --sources "$CODE/reddit_sources.json" --out "$STATE/reddit.json"; RC=$?
git -C "$STATE" add -A
git -C "$STATE" diff --cached --quiet && exit $RC
git -C "$STATE" commit -q -m "Reddit posts $(date -u +%Y-%m-%dT%H:%MZ) [CF-Pages-Skip]"
for i in 1 2 3; do
  git -C "$STATE" push -q origin HEAD:refs/heads/reddit-data && exit $RC
  git -C "$STATE" pull -q --rebase -X theirs origin reddit-data || git -C "$STATE" rebase --abort 2>/dev/null
  sleep 5
done
exit 1
