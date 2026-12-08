#!/usr/bin/env python3
"""Hourly watcher for career sites whose job alerts are switched off (mostly Workday), plus YC's job board.

Usage: python3 watch.py [--dry-run]

Reads every board in data/watch/boards.json through the same public endpoints crawl.py uses, keeps early-career
technology roles (internships, placements, new grad) in the UK, Canada or the US, and records each posting's link
the first time it is seen. Roles seen for the first time are written to data/watch/new.json in the same shape as
the SimplifyJobs listings.json, so the hourly list poller (alerts/lists.py) reads it like any other intern list and
applies Veer's rules, dedupes and queues.

The first time a board is read, its current roles are only recorded as seen (the daily site crawl already covers
that backlog); only roles that appear after that are reported as new.

Files (all in data/watch/):
  boards.json   the boards to watch: company, ats, board (add or remove lines to change the list)
  seen.json     {"boards": {board: first read}, "urls": {posting link: first seen}}: never report a role twice
  new.json      roles first seen in the last 14 days, newest first (what the poller reads)
  status.json   per board: "ok N" or the last error, so broken boards can be fixed
--dry-run       read and report, change no files.
"""
import concurrent.futures as cf
import datetime
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.request

import crawl

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(HERE, "data", "watch")
KEEP_DAYS = 14
NAMES = {"UK": "United Kingdom", "CA": "Canada", "US": "United States"}
YC_PAGES = ["https://www.ycombinator.com/jobs?job_type=internship",
            "https://www.ycombinator.com/jobs/role/software-engineer?job_type=internship"]
# Search terms for Workday boards: crawl.py's plus the usual new-grad wording.
crawl.WD_TERMS = crawl.WD_TERMS + ("new grad", "university", "early careers", "entry level")
BROWSER_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def load(name, default):
    try:
        return json.load(open(os.path.join(DIR, name), encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save(name, data):
    p = os.path.join(DIR, name)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, sort_keys=True, ensure_ascii=False)
        f.write("\n")
    os.replace(p + ".tmp", p)


def read_board(seed, seen_urls):
    """(seed, rows, error). Rows are wanted roles in UK/CA/US; postings not seen before get their detail page read."""
    try:
        rows = crawl.FETCH[seed["ats"]](seed)
    except Exception as e:
        return seed, [], f"{type(e).__name__} {getattr(e, 'code', '')} {str(e)[:80]}".strip()
    out, urls = [], set()
    for r in rows:
        if not r["url"] or r["url"] in urls or not crawl.wanted(r["title"]):
            continue
        urls.add(r["url"])
        r["countries"] = crawl.countries(r["locations"], r["hints"])
        if r["url"] not in seen_urls and r.get("_detail") and r["countries"] != ["US"]:
            try:
                crawl.detail(r)  # "3 Locations" -> the real places
                r["countries"] = crawl.countries(r["locations"], r["hints"])
                time.sleep(crawl.PAUSE)
            except Exception:
                pass
        if r["countries"] and not set(r["countries"]) & set(NAMES):
            continue  # recognisably somewhere else
        out.append(r)
    return seed, out, ""


def yc_rows():
    """Internship listings on ycombinator.com/jobs. The page embeds its data as JSON (Inertia data-page)."""
    out = []
    for page in YC_PAGES:
        req = urllib.request.Request(page, headers={"User-Agent": BROWSER_UA, "Accept": "text/html"})
        with urllib.request.urlopen(req, timeout=crawl.TIMEOUT) as r:
            body = r.read().decode("utf-8", "replace")
        m = re.search(r'data-page="([^"]+)"', body)
        jobs = []
        if m:
            data = json.loads(html.unescape(m.group(1)))
            stack = [data]
            while stack:  # find every dict that looks like a job posting, wherever the page keeps it
                x = stack.pop()
                if isinstance(x, dict):
                    if x.get("title") and (x.get("url") or x.get("jobPath") or x.get("id")) and ("companyName" in x or "company" in x):
                        jobs.append(x)
                    stack.extend(x.values())
                elif isinstance(x, list):
                    stack.extend(x)
        for j in jobs:
            company = j.get("companyName") or j.get("company")
            if isinstance(company, dict):
                company = company.get("name")
            url = j.get("url") or j.get("jobPath") or ""
            if url.startswith("/"):
                url = "https://www.ycombinator.com" + url
            locs = j.get("locations") or [j.get("location") or ""]
            if isinstance(locs, str):
                locs = [p.strip() for p in locs.split(";")]
            if not url or not company:
                continue
            out.append({"company": str(company), "title": j["title"], "locations": [str(l) for l in locs if l], "url": url,
                        "posted": "", "pay": None, "ats": "yc", "board": "yc", "hints": [], "_desc": ""})
        if not jobs:  # no embedded data: fall back to the links on the page
            for path, slug in set(re.findall(r'href="(/companies/[\w-]+/jobs/[\w]+-([\w-]+))"', body)):
                company = path.split("/")[2].replace("-", " ").title()
                out.append({"company": company, "title": slug.replace("-", " ").title(), "locations": [], "url": "https://www.ycombinator.com" + path,
                            "posted": "", "pay": None, "ats": "yc", "board": "yc", "hints": [], "_desc": ""})
        time.sleep(1)
    keep, urls = [], set()
    for r in out:
        if r["url"] in urls or not crawl.INTERN.search(r["title"]):
            continue
        urls.add(r["url"])
        r["countries"] = crawl.countries(r["locations"], r["hints"])
        if r["countries"] and not set(r["countries"]) & set(NAMES):
            continue
        keep.append(r)
    return keep


def listing(r, first_seen):
    """A role in the SimplifyJobs listings.json shape that alerts/lists.py reads."""
    locs = list(r["locations"])
    named = " ".join(locs)
    for c in r.get("countries") or []:
        if c in NAMES and NAMES[c] not in named:
            locs.append(NAMES[c])  # so the poller can tell the country even when the board only says "Toronto"
    ts = int(datetime.datetime.fromisoformat(first_seen).replace(tzinfo=datetime.timezone.utc).timestamp())
    return {"id": "watch-" + hashlib.sha1(r["url"].encode()).hexdigest()[:12], "company_name": r["company"], "title": r["title"],
            "locations": locs, "url": r["url"], "date_posted": ts, "first_seen": first_seen, "posted": r.get("posted") or "",
            "source": f"{r['ats']}:{r['board']}", "active": True, "is_visible": True, "terms": [], "sponsorship": ""}


def main(argv):
    dry = "--dry-run" in argv
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    stamp = now.isoformat().replace("+00:00", "")
    boards = load("boards.json", [])
    seen = load("seen.json", {"boards": {}, "urls": {}})
    status = load("status.json", {})
    new = load("new.json", [])
    seen_urls = seen["urls"]
    results = []
    with cf.ThreadPoolExecutor(12) as pool:
        for seed, rows, err in pool.map(lambda s: read_board(s, seen_urls), boards):
            results.append((seed["board"], rows, err))
    try:
        results.append(("yc", yc_rows(), ""))
    except Exception as e:
        results.append(("yc", [], f"{type(e).__name__} {getattr(e, 'code', '')}".strip()))
    found = []
    for board, rows, err in results:
        status[board] = f"error {err}" if err else f"ok {len(rows)}"
        if err:
            print(f"{board}\t{status[board]}")
            continue
        baseline = board not in seen["boards"]
        if baseline:
            seen["boards"][board] = stamp[:10]
        for r in rows:
            if r["url"] in seen_urls:
                continue
            seen_urls[r["url"]] = stamp[:10]
            if not baseline:
                found.append(listing(r, stamp))
        print(f"{board}\t{status[board]}{' (first read: recorded as seen)' if baseline else ''}")
    cutoff = (now - datetime.timedelta(days=KEEP_DAYS)).isoformat()
    new = sorted(found + [x for x in new if x.get("first_seen", "") >= cutoff[:19]], key=lambda x: x["first_seen"], reverse=True)
    for x in found:
        print(f"NEW\t{x['company_name']}\t{x['title']}\t{'/'.join(x['locations'])}\t{x['url']}")
    bad = [b for b, _, e in results if e]
    print(json.dumps({"boards": len(results), "failed": len(bad), "new": len(found), "listed": len(new)}))
    if not dry:
        save("seen.json", seen)
        save("status.json", status)
        save("new.json", new)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
