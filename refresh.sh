#!/bin/bash
# Refresh the job board from this computer and publish it.
#   refresh.sh quick   source lists + Reed + board discovery + posting checks (several minutes)
#   refresh.sh full    the above plus the employer-board crawl (about an hour)
#   refresh.sh auto    full when the last crawl is over six days old or the crawler changed, otherwise quick
# Run from inside a clone of the repository. Scratch files go in ../work.
MODE="${1:-quick}"
SELF="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"   # a full path, so it still works after the cd below
cd "$(dirname "$SELF")" || exit 1
WORK="../work"; RAW="$WORK/raw"; mkdir -p "$RAW"
step() { echo; echo "== $1"; }
fail() { echo; echo "STOPPED: $1"; echo "Nothing was published. The live site is unchanged."; exit 1; }

# Only one refresh at a time on this computer.
LOCK="$HOME/.claude-jobs-refresh.lock"   # shared by every copy of the repository on this computer
if ! mkdir "$LOCK" 2>/dev/null; then
  if [ -n "$(find "$LOCK" -maxdepth 0 -mmin +360 2>/dev/null)" ]; then rmdir "$LOCK" 2>/dev/null; mkdir "$LOCK" 2>/dev/null || exit 1
  else echo "Another refresh is already running. Try again when it finishes."; exit 0; fi
fi
trap 'rmdir "$LOCK" 2>/dev/null' EXIT

step "Getting the latest code"
BEFORE=$(cksum < "$SELF")
git rebase --abort >/dev/null 2>&1
# Listings left unpublished by an earlier run are kept: where they clash with what is online, the copy here wins.
git pull --rebase --autostash -q -X theirs || fail "could not update from GitHub (check your internet connection)"
# If the update changed this script, start again with the new copy: a shell must not carry on reading a file that changed under it.
if [ "$BEFORE" != "$(cksum < "$SELF")" ] && [ -z "$REFRESH_RESTARTED" ]; then
  echo "The refresh script was updated; restarting with the new version."
  trap - EXIT; rmdir "$LOCK" 2>/dev/null
  REFRESH_RESTARTED=1 exec bash "$SELF" "$MODE"
fi

if [ "$MODE" = "auto" ]; then
  MODE=$(python3 - <<'PY'
import json, datetime
try:
    import re
    d = json.load(open("data/ats_jobs.json"))
    want = int(re.search(r"^CRAWL_VERSION = (\d+)", open("crawl.py").read(), re.M).group(1))
    old = (datetime.date.today() - datetime.date.fromisoformat(d.get("fetched_at", "")[:10])).days > 6 or d.get("version", 1) != want
except Exception:
    old = True
print("full" if old else "quick")
PY
)
  echo "Automatic run: doing a $MODE refresh."
fi

step "Checking the code"
python3 tests/run.py >"$WORK/tests.log" 2>&1 || { tail -5 "$WORK/tests.log"; fail "the built-in checks did not pass"; }

step "Downloading the source lists"
sh pipeline/fetch.sh "$RAW"
cp data/manual.json "$RAW/manual.json"
# The 30-minute refresh records the time each new role first appears; take those on, so this run does not date them later.
python3 pipeline/seen_merge.py data/first_seen.json "$RAW/seen_live.json"

if [ "$MODE" = "full" ]; then
  step "Crawling employer job boards (about an hour)"
  if python3 crawl.py seeds.json "$WORK/ats_jobs.json" --previous data/ats_jobs.json; then cp "$WORK/ats_jobs.json" data/ats_jobs.json
  else echo "The crawl did not finish cleanly, so the previous crawl results are kept."; fi
fi
cp data/ats_jobs.json "$RAW/ats_jobs.json"

KEY="${REED_KEY_FILE:-../reed_key.txt}"
if [ -s "$KEY" ]; then
  step "Fetching UK roles from Reed"
  if REED_API_KEY="$(cat "$KEY")" python3 reed.py "$WORK/reed_jobs.json"; then cp "$WORK/reed_jobs.json" data/reed_jobs.json; fi
fi
[ -f data/reed_jobs.json ] && cp data/reed_jobs.json "$RAW/reed_jobs.json"

build() { rm -f "$WORK/jobs.json"; python3 pipeline/build.py "$RAW" "$WORK/jobs.json" data | tail -4; [ -s "$WORK/jobs.json" ]; }
step "Building the dataset"
build || fail "the build produced no data"

step "Looking for employers' own job boards"
if python3 probe.py "$WORK/jobs.json" seeds.json data/ats_jobs.json data/probe_tried.json data/probe_report.json; then
  cp data/ats_jobs.json "$RAW/ats_jobs.json"
  build || fail "the build produced no data"
else
  echo "Board discovery did not finish; carrying on without it."; git checkout -q -- seeds.json data/ats_jobs.json 2>/dev/null
fi

step "Reading postings for what they say about who can apply"
python3 pipeline/targets.py make "$WORK/jobs.json" "$WORK" data "$WORK/targets.json"
if python3 check_postings.py "$WORK/targets.json" "$WORK/elig_new.json"; then
  python3 pipeline/targets.py merge "$WORK/elig_new.json" data "$WORK/targets.json"
  build || fail "the build produced no data"   # short links that were traced now point at the employer's posting
fi

step "Assembling the site"
python3 pipeline/elig_build.py "$WORK/jobs.json" "$WORK" data site/elig.js || fail "could not judge the postings"
python3 pipeline/assemble.py pipeline/template.html "$WORK/jobs.json" site || fail "the dataset looked wrong, so it was not published"
# The three site files must agree with each other, role by role, before anything is published.
python3 tests/release_check.py site >"$WORK/release.log" 2>&1 || { tail -12 "$WORK/release.log"; git checkout -q -- site 2>/dev/null; fail "the site files do not agree with each other"; }
if command -v node >/dev/null 2>&1; then node tests/page_check.js site >"$WORK/page.log" 2>&1 || { tail -5 "$WORK/page.log"; git checkout -q -- site 2>/dev/null; fail "the page did not pass its checks"; }
elif git diff --quiet -- site/index.html; then echo "Node is not installed, so the page's own checks were skipped (the page itself has not changed since it was last checked)."
else git checkout -q -- site 2>/dev/null; fail "the page changed and Node is not installed to check it (install Node, or let the scheduled run on GitHub publish it)"; fi

step "Publishing"
git add -A
if git diff --cached --quiet; then echo "Nothing changed since the last refresh."; exit 0; fi
git -c user.name="vpt-dev" -c user.email="vpt-dev@users.noreply.github.com" commit -q -m "Refresh listings $(date +%Y-%m-%d)" || fail "could not save the changes"
# Another copy may have published while this one ran: put this run's listings on top of it, this run winning any clash.
git push -q 2>/dev/null || { git pull --rebase -q -X theirs && git push -q; } || fail "could not publish to GitHub. If it asked for a password, use a GitHub access token, not your account password."
echo; echo "Published. The live site updates in about a minute."
# Confirm what went live: the deployed files must be this build's files, and the feed must be JSON, not a page.
if [ -z "$SKIP_LIVE_CHECK" ]; then
  step "Checking the live site"
  python3 tests/release_check.py site --live "${LIVE_URL:-https://claude-jobs.pages.dev}" || { echo "WARNING: the live site does not match what was just published. Look at the Cloudflare Pages deployment."; exit 3; }
fi
