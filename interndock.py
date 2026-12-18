#!/usr/bin/env python3
"""Read new internships from InternDock (interndock.com) and publish them for the hourly list poller.

Runs in GitHub Actions (the Claude cloud container cannot reach interndock.com). Every hour it:
  1. downloads https://www.interndock.com/sitemap-internships.xml (robots.txt allows everything; about 35,000
     internship pages, mostly US, links to the employer's own posting),
  2. finds pages it has not seen before (the first run only records what is there, so the backlog is not queued),
  3. reads the new pages whose title looks technical (at most MAX_PAGES a run) and takes the schema.org JobPosting
     on each page: title, company, location, date posted,
  4. writes the internships to interndock.json on the interndock-data branch in the same shape as the SimplifyJobs
     listings.json, so alerts/lists.py reads it like any other list (source "interndock").

InternDock's page is the link (the employer's link is not in the page), so the poller lists these as "lookup" rows
for the apply thread to find the employer's posting.

Usage: python3 interndock.py [--state FILE] [--max N]
"""
import datetime
import html
import json
import re
import sys
import time
import urllib.request

SITEMAP = "https://www.interndock.com/sitemap-internships.xml"
UA = "Mozilla/5.0 (compatible; claude-jobs/1.0; +https://github.com/vpt-dev/claude-jobs)"
TECH = re.compile(r"software|engineer|develop|program|data|machine-learning|\bml\b|\bai\b|artificial|comput|\bswe\b|\bsde\b|"
                  r"cyber|security|cloud|devops|\bsre\b|infrastructure|platform|full-?stack|back-?end|front-?end|mobile|"
                  r"\bios\b|android|web|analyst|analytics|quant|research|scien|robot|embedded|firmware|hardware|"
                  r"technology|\bit\b|tech|product|systems|network|automation|database|python|java", re.I)
MAX_PAGES = 400
GAP = 0.5
KEEP_DAYS = 45


def get(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read().decode("utf-8", "replace")
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(5 * (i + 1))


def page_id(url):
    """The UUID at the end of an internship URL (stable even if the slug changes)."""
    m = re.search(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/?$", url)
    return m.group(1) if m else url


def slug_title(url):
    """Company and title words from /internships/<company>/<title>-<uuid>."""
    m = re.search(r"/internships/([^/]+)/(.+?)-?[0-9a-f]{8}-[0-9a-f]{4}-", url)
    return (m.group(1), m.group(2).replace("-", " ")) if m else ("", "")


def sitemap_urls(text):
    return [html.unescape(u) for u in re.findall(r"<loc>([^<]+)</loc>", text)]


def job_posting(page):
    """The schema.org JobPosting on a page, or None."""
    for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>([\s\S]*?)</script>', page):
        try:
            d = json.loads(m.group(1))
        except Exception:
            continue
        for x in d if isinstance(d, list) else [d]:
            if isinstance(x, dict) and x.get("@type") == "JobPosting":
                return x
    return None


def listing(url, jp):
    """A SimplifyJobs-shaped listing from a JobPosting."""
    locs = []
    places = jp.get("jobLocation") or []
    for p in places if isinstance(places, list) else [places]:
        a = (p or {}).get("address") or {}
        parts = [a.get("addressLocality"), a.get("addressRegion"), a.get("addressCountry")]
        s = ", ".join(x for x in parts if x)
        if s:
            locs.append(s)
    if str(jp.get("jobLocationType", "")).upper() == "TELECOMMUTE":
        for r in jp.get("applicantLocationRequirements") or []:
            n = (r or {}).get("name")
            if n:
                locs.append("Remote, " + n)
    posted = 0
    try:
        posted = int(datetime.datetime.fromisoformat(str(jp.get("datePosted")).replace("Z", "+00:00")).timestamp())
    except Exception:
        posted = int(time.time())  # undated: counts from when it was first seen here
    return dict(id="interndock:" + page_id(url), company_name=((jp.get("hiringOrganization") or {}).get("name") or "").strip(),
                title=html.unescape(jp.get("title") or "").strip(), locations=locs, url=url, date_posted=posted,
                active=True, terms=[], employment=jp.get("employmentType") or "", valid_through=jp.get("validThrough") or "")


def run(state_path, max_pages=MAX_PAGES):
    try:
        state = json.load(open(state_path))
    except Exception:
        state = {"seen": [], "listings": []}
    seen = set(state.get("seen", []))
    urls = sitemap_urls(get(SITEMAP))
    if not urls:
        raise SystemExit("sitemap had no URLs")
    first = not seen
    new = [u for u in urls if page_id(u) not in seen]
    print(f"{len(urls)} internship pages, {len(new)} new{' (first run: recorded only)' if first else ''}")
    keep = state.get("listings", [])
    read = 0
    if not first:
        for u in new:
            company, title = slug_title(u)
            if not TECH.search(title):
                seen.add(page_id(u))
                continue
            if read >= max_pages:
                break  # left unseen, read next run
            read += 1
            try:
                jp = job_posting(get(u))
            except Exception as e:
                print("skip", u, e)
                continue
            seen.add(page_id(u))
            if jp:
                keep.append(listing(u, jp))
            time.sleep(GAP)
    else:
        seen |= {page_id(u) for u in urls}
    cut = int(time.time()) - KEEP_DAYS * 86400
    live = {page_id(u) for u in urls}
    keep = [x for x in keep if (x.get("date_posted") or 0) >= cut and x["id"].split(":", 1)[1] in live]
    out = {"updated": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "listings": keep,
           "seen": sorted(seen)}
    json.dump(out, open(state_path, "w"), separators=(",", ":"))
    print(f"read {read} pages, {len(keep)} listings kept")


def main(argv):
    args = list(argv)
    state, mx = "interndock.json", MAX_PAGES
    if "--state" in args:
        state = args[args.index("--state") + 1]
    if "--max" in args:
        mx = int(args[args.index("--max") + 1])
    run(state, mx)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
