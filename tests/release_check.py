#!/usr/bin/env python3
"""Refuse to publish a site whose files do not agree with each other, and confirm what went live.

  python3 tests/release_check.py site_dir                 before publishing: data.js, elig.js and apply_feed.json must agree
  python3 tests/release_check.py site_dir --live URL      after publishing: the deployed files must be these files

Before publishing it checks, by job id:
  coverage   every internship in scope (worked out here from data.js, not taken from elig.js) has a judgement, and
             nothing else does; missing and extra ids are reported separately
  schema     every judgement has all twelve fields, a known state and a known read quality
  one build  data.js, elig.js and apply_feed.json carry the same date
  feed       apply_feed.json is JSON and holds exactly the open roles that are not ruled out, with the states elig.js gives
  picks      window.PICKS and the feed name the same picks, one per company, none of them a held link

Exit 0 = passed, 1 = a blocker (nothing should be published), 2 = a file could not be read.
The scope rule is written out again here on purpose. If pipeline/targets.py changes its rule and this does not, the
refresh stops with the two lists side by side, which is the moment to decide which one is right.
"""
import datetime
import hashlib
import json
import os
import re
import sys
import time
import urllib.request

FIELDS = 12
FILES = ("data.js", "elig.js", "apply_feed.json")


def js_value(text, name):
    i = text.index(f"window.{name}=") + len(f"window.{name}=")
    return json.JSONDecoder().raw_decode(text[i:])[0]


def expected(job):
    """In scope for a judgement: an internship in the UK or Canada, one whose country is unknown, or a US software one."""
    where = set(job[3])
    return job[4] == "Internship" and bool(where & {"UK", "CA", "??"} or ("US" in where and job[5] == "Software"))


def company(name):
    s = re.sub(r"[^a-z0-9 ]", "", (name or "").lower())
    return re.sub(r"\b(inc|llc|ltd|limited|plc|corp|corporation|co|company|group|technologies|technology|the|holdings)\b", "", s).replace(" ", "")


def some(ids, n=5):
    ids = sorted(ids)
    return ", ".join(ids[:n]) + (f" and {len(ids) - n} more" if len(ids) > n else "")


def check_site(site, today=None):
    """A list of blockers; empty when the site is fit to publish."""
    today = today or datetime.date.today().isoformat()
    data = open(os.path.join(site, "data.js"), encoding="utf-8").read()
    el = open(os.path.join(site, "elig.js"), encoding="utf-8").read()
    jobs, snap = js_value(data, "JOBS"), js_value(data, "SNAP")
    elig, picks, info = js_value(el, "ELIG"), set(js_value(el, "PICKS")), js_value(el, "ELIG_INFO")
    bad = []
    ids = [j[18] for j in jobs]
    if len(set(ids)) != len(ids):
        bad.append(f"data.js repeats {len(ids) - len(set(ids))} job ids")
    want, got = {j[18] for j in jobs if expected(j)}, set(elig)
    if want - got:
        bad.append(f"{len(want - got)} of {len(want)} roles in scope have no judgement: {some(want - got)}")
    if got - want:
        bad.append(f"{len(got - want)} judgements are for roles outside the scope or off the board: {some(got - want)}")
    short = [k for k, e in elig.items() if not isinstance(e, list) or len(e) != FIELDS or e[0] not in "MCUX" or e[1] not in ("full", "partial", "none")]
    if short:
        bad.append(f"{len(short)} judgements do not have the {FIELDS} fields, a state and a read quality: {some(short)}")
    try:
        feed = json.load(open(os.path.join(site, "apply_feed.json"), encoding="utf-8"))
        roles = feed["roles"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        return bad + [f"apply_feed.json is missing or is not the feed ({type(e).__name__})"]
    dates = {"data.js": snap, "elig.js": info.get("date"), "apply_feed.json": feed.get("built")}
    if len(set(dates.values())) != 1:
        bad.append("the files are from different builds: " + ", ".join(f"{k} {v}" for k, v in dates.items()))
    if short:
        return bad  # the comparisons below read those fields
    by_id = {j[18]: j for j in jobs}
    open_ids = {k for k, e in elig.items() if e[0] != "X" and not e[9] and k in by_id
                and not ((e[6] or by_id[k][20] or "") and (e[6] or by_id[k][20]) < dates["apply_feed.json"])}
    fed = {r.get("id") for r in roles}
    if open_ids - fed:
        bad.append(f"{len(open_ids - fed)} open roles are missing from the feed: {some(open_ids - fed)}")
    if fed - open_ids:
        bad.append(f"{len(fed - open_ids)} feed roles are ruled out, closed or not judged: {some(fed - open_ids)}")
    wrong = [r["id"] for r in roles if r.get("id") in elig and r.get("state") != elig[r["id"]][0]]
    if wrong:
        bad.append(f"{len(wrong)} feed roles carry a different state from elig.js: {some(wrong)}")
    fpicks = {r["id"] for r in roles if r.get("pick")}
    if fpicks != picks:
        bad.append(f"the feed and window.PICKS name different picks: {some(fpicks ^ picks)}")
    held = [r["id"] for r in roles if r.get("pick") and r.get("hold")]
    if held:
        bad.append(f"{len(held)} picks are held links: {some(held)}")
    seen, twice = {}, []
    for r in roles:
        if r.get("pick"):
            c = company(r.get("company"))
            if c in seen:
                twice.append(r["id"])
            seen[c] = r["id"]
    if twice:
        bad.append(f"{len(twice)} companies have more than one pick: {some(twice)}")
    return bad


def check_live(site, base, wait=360, pause=30, fetch=None):
    """Blockers when the deployed files are not the files in `site`. Waits for the deployment to finish."""
    def get(name):
        req = urllib.request.Request(f"{base.rstrip('/')}/{name}?v={int(time.time())}", headers={"User-Agent": "claude-jobs-release-check", "Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read()
    fetch = fetch or get
    local = {n: open(os.path.join(site, n), "rb").read() for n in FILES}
    deadline, bad = time.time() + wait, []
    while True:
        bad = []
        for n in FILES:
            try:
                body = fetch(n)
            except Exception as e:
                bad.append(f"{n} could not be fetched ({type(e).__name__})")
                continue
            if n.endswith(".json"):
                try:
                    built = json.loads(body).get("built")
                except (ValueError, AttributeError):
                    bad.append(f"{n} is live but is not JSON (the site answered with a page instead of the feed)")
                    continue
                if body != local[n]:
                    bad.append(f"{n} is live from build {built}, not this build")
            elif hashlib.sha256(body).digest() != hashlib.sha256(local[n]).digest():
                bad.append(f"{n} is live but differs from this build")
        if not bad or time.time() >= deadline:
            return bad
        time.sleep(pause)


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    site = argv[0]
    try:
        if "--live" in argv:
            bad = check_live(site, argv[argv.index("--live") + 1])
            what = "the live site matches this build"
        else:
            bad = check_site(site)
            what = "the site files agree with each other"
    except (OSError, ValueError, IndexError) as e:
        print(f"release check could not read the site: {type(e).__name__}: {e}")
        return 2
    if bad:
        print("RELEASE CHECK FAILED:\n  " + "\n  ".join(bad))
        return 1
    print("release check passed: " + what)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
