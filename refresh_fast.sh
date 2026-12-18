#!/bin/bash
# The 30-minute refresh: download the source lists again, rebuild the listings and write the site's data file.
#   refresh_fast.sh OUT_DIR [RAW_DIR]
# It leaves out the slow parts of refresh.sh (the employer-board crawl, board discovery and reading each posting),
# which still run once a day, so it takes about a minute. Nothing in the repository is changed or committed: the
# result is written to OUT_DIR for .github/workflows/fast-refresh.yml to publish on the site-data branch, where the
# page picks it up through /fresh/data.js (functions/fresh/[[path]].js). Publishing there instead of on main keeps
# the history small and uses none of Cloudflare's monthly deploys.
#   OUT_DIR/data.js          the listings, as the page loads them
#   OUT_DIR/first_seen.json  when each role was first seen, carried to the next run and to the daily refresh
OUT="${1:?give a folder for the result}"; RAW="${2:-$OUT/raw}"
cd "$(dirname "$0")" || exit 1
case "$OUT" in /*) ;; *) OUT="$PWD/$OUT";; esac
case "$RAW" in /*) ;; *) RAW="$PWD/$RAW";; esac
WORK="$OUT/work"; mkdir -p "$OUT" "$RAW" "$WORK/data" "$WORK/site"
fail() { echo "STOPPED: $1"; echo "Nothing was published. The listings online are unchanged."; exit 1; }

sh pipeline/fetch.sh "$RAW" || fail "could not download the source lists"
cp data/manual.json data/ats_jobs.json "$RAW/"
[ -f data/reed_jobs.json ] && cp data/reed_jobs.json "$RAW/reed_jobs.json"

# Work on a copy of data/, so the checkout stays clean. The copy takes on the times the earlier runs recorded.
cp -R data/. "$WORK/data/"
python3 pipeline/seen_merge.py "$WORK/data/first_seen.json" "$RAW/seen_live.json"
rm -f "$WORK/jobs.json"
python3 pipeline/build.py "$RAW" "$WORK/jobs.json" "$WORK/data" | tail -2
[ -s "$WORK/jobs.json" ] || fail "the build produced no data"

# assemble.py refuses a dataset that shrank a lot against the copy it is given, here the one from the daily refresh.
cp -R site/. "$WORK/site/"
python3 pipeline/assemble.py pipeline/template.html "$WORK/jobs.json" "$WORK/site" || fail "the dataset looked wrong"
if command -v node >/dev/null 2>&1; then
  node tests/page_check.js "$WORK/site" > "$WORK/page.log" 2>&1 || { tail -5 "$WORK/page.log"; fail "the page did not pass its checks"; }
fi
cp "$WORK/site/data.js" "$OUT/data.js"
cp "$WORK/data/first_seen.json" "$OUT/first_seen.json"
rm -rf "$WORK"
echo "Built $(wc -c < "$OUT/data.js" | tr -d ' ') bytes of listings."
