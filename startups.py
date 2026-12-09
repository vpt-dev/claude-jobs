#!/usr/bin/env python3
"""Read YC startups' job pages and publish their internships for the hourly list poller.

Runs in GitHub Actions (the Claude cloud container cannot reach ycombinator.com). Every hour it:
  1. downloads the list of YC companies that are hiring (yc-oss/api, rebuilt daily from YC's directory),
  2. reads as many of them as fit in 14 minutes, the ones read longest ago first (about 230 to 370 an hour,
     so every company is read every 4 to 7 hours; YC answers 429 to much more than one page a second) on their
     public jobs page, https://www.ycombinator.com/companies/<slug>/jobs
     (robots.txt allows these pages; only /companies?<query> is disallowed),
  3. keeps internships and co-ops, and writes them to yc.json on the startups-data branch in the same shape as the
     SimplifyJobs listings.json, so alerts/lists.py reads it like any other list.

A posting keeps the date it was first seen here, so the poller can tell new roles from old ones.
Work at a Startup (workatastartup.com) shows the same YC job postings behind a sign-in, so reading the public
company pages covers it.

Usage: python3 startups.py [--limit N] [--out FILE]
"""
import datetime
import html
import json
import os
import re
import sys
import time
import urllib.request

HIRING = "https://yc-oss.github.io/api/companies/hiring.json"
PAGE = "https://www.ycombinator.com/companies/{slug}/jobs"
OUT = "yc.json"
UA = "Mozilla/5.0 (compatible; claude-jobs/1.0; +https://github.com/vpt-dev/claude-jobs)"
INTERN = re.compile(r"\bintern(ship)?s?\b|co-?op\b|placement|summer 20\d\d", re.I)
GAP = 0.8          # seconds between page reads
BUDGET = 14 * 60   # stop reading after this long, so a slow run never overlaps the next one
AGE = re.compile(r"(about|over|almost|less than)?\s*(\d+|an?|one)\s+(minute|hour|day|week|month|year)s?", re.I)
UNIT_DAYS = {"minute": 0, "hour": 0, "day": 1, "week": 7, "month": 30, "year": 365}


def get(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/json"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return ""
            if i == tries - 1:
                raise
            if e.code == 429:
                wait = e.headers.get("Retry-After") or ""
                time.sleep(min(int(wait), 120) if wait.isdigit() else 30)
                continue
        except Exception:
            if i == tries - 1:
                raise
        time.sleep(3 * (i + 1))


def page_props(text):
    m = re.search(r'data-page="([^"]*)"', text)
    if not m:
        return {}
    try:
        return json.loads(html.unescape(m.group(1))).get("props", {})
    except ValueError:
        return {}


def created_date(age, today):
    """'about 2 months' -> an ISO date roughly that long ago; '' when the text can't be read."""
    m = AGE.search(age or "")
    if not m:
        return ""
    n = m.group(2).lower()
    n = 1 if n in ("a", "an", "one") else int(n)
    return (today - datetime.timedelta(days=n * UNIT_DAYS[m.group(3).lower()])).isoformat()


def is_intern(p):
    return "intern" in (p.get("type") or "").lower() or bool(INTERN.search(p.get("title") or ""))


def company_jobs(c, today):
    text = get(PAGE.format(slug=c["slug"]))
    if not text:
        return []
    out = []
    for p in page_props(text).get("jobPostings") or []:
        if not is_intern(p):
            continue
        locs = [x.strip() for x in re.split(r"\s+/\s+|;", p.get("location") or "") if x.strip()]
        out.append(dict(
            id=f"yc-{p.get('id')}", company_name=(p.get("companyName") or c.get("name") or "").strip(),
            title=(p.get("title") or "").strip(), locations=locs,
            url="https://www.ycombinator.com" + p["url"] if (p.get("url") or "").startswith("/") else p.get("url", ""),
            type=p.get("type") or "", sponsorship=p.get("visa") or "", created=created_date(p.get("createdAt"), today),
            batch=p.get("companyBatchName") or c.get("batch") or "", salary=p.get("salaryRange") or "",
            min_school_year=p.get("minSchoolYear"), terms=[], active=True, is_visible=True))
    return out


def main(argv):
    limit = int(argv[argv.index("--limit") + 1]) if "--limit" in argv else 0
    out_path = argv[argv.index("--out") + 1] if "--out" in argv else OUT
    today = datetime.date.today()
    companies = json.loads(get(HIRING))
    companies = sorted((c for c in companies if c.get("slug") and c.get("isHiring", True)), key=lambda c: c["slug"])
    hiring = {c["slug"] for c in companies}
    old, read_at = [], {}
    if os.path.exists(out_path):
        prev = json.load(open(out_path, encoding="utf-8"))
        old, read_at = prev.get("listings", []), prev.get("read_at", {})
    # Never-read companies first, then the ones read longest ago.
    companies.sort(key=lambda c: read_at.get(c["slug"], ""))
    if limit:
        companies = companies[:limit]
    old_by_id = {x["id"]: x for x in old}
    found, errors, read = [], [], set()
    start = time.time()
    for i, c in enumerate(companies, 1):
        if time.time() - start > BUDGET:
            print(f"  time budget used; {len(companies) - i + 1} companies left for their next turn")
            break
        try:
            for x in company_jobs(c, today):
                x["slug"] = c["slug"]
                found.append(x)
            read.add(c["slug"])
            read_at[c["slug"]] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M")
        except Exception as e:
            errors.append(f"{c['slug']}: {e}")
        if i % 100 == 0:
            print(f"  {i} read, {len(errors)} errors, {time.time() - start:.0f}s", flush=True)
        time.sleep(GAP)
    if len(errors) > max(10, len(companies) // 3):
        print(f"Too many errors ({len(errors)} of {len(companies)}); keeping the old file.", file=sys.stderr)
        print("\n".join(errors[:20]), file=sys.stderr)
        return 1
    now = int(time.time())
    for x in found:
        prev = old_by_id.get(x["id"])
        # First sighting: date it by YC's "posted ... ago" when that is older than a day, else now.
        if prev:
            x["date_posted"] = prev["date_posted"]
        elif x["created"] and x["created"] < (today - datetime.timedelta(days=1)).isoformat():
            x["date_posted"] = int(datetime.datetime.fromisoformat(x["created"]).replace(tzinfo=datetime.timezone.utc).timestamp())
        else:
            x["date_posted"] = now
    # Companies not read this hour keep their earlier listings; companies no longer hiring drop out.
    kept = [x for x in old if x.get("slug") not in read and x.get("slug") in hiring]
    listings = sorted(found + kept, key=lambda x: (-x["date_posted"], x["company_name"]))
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"source": "ycombinator.com company job pages", "hiring_companies": len(hiring),
                   "listings": listings, "read_at": {k: v for k, v in sorted(read_at.items()) if k in hiring}}, f, indent=1, ensure_ascii=False)
        f.write("\n")
    new = [x for x in found if x["id"] not in old_by_id]
    print(f"{len(read)} of {len(hiring)} YC companies read, {len(errors)} errors, "
          f"{len(found)} internships here, {len(listings)} in the file, {len(new)} new.")
    for x in new[:50]:
        print("NEW\t" + "\t".join([x["company_name"], x["title"], "/".join(x["locations"]), x["url"], x["sponsorship"]]))
    for e in errors[:10]:
        print("ERROR\t" + e)
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
