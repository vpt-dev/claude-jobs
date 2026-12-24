#!/usr/bin/env python3
"""Read-only internship searches on Indeed and LinkedIn through JobSpy (github.com/speedyapply/JobSpy, MIT).

Runs hourly in GitHub Actions (.github/workflows/jobspy.yml) and writes jobspy.json on the `jobspy-data` branch in the
SimplifyJobs listings shape. The hourly list poller (alerts/lists.py, source "jobspy") and the job feed read it.

Listings only: nothing here signs in or applies. LinkedIn/Indeed/Glassdoor links are "indirect" (identity.py), so a
role whose only link is on those sites becomes a lookup row; when JobSpy finds the employer's own link
(job_url_direct) that link is used and the role can go straight to the apply queue.

Usage: python3 jobspy_feed.py --out state/jobspy.json [--hours 26] [--keep-days 14] [--quick]
"""
import argparse
import datetime
import hashlib
import json
import os
import sys
import time

import season

# (search term, location, Indeed/Glassdoor country). UK and Canada first: Veer can work there without sponsorship.
SEARCHES = [
    ("software engineer intern", "United Kingdom", "uk"),
    ("software developer intern", "London, UK", "uk"),
    ("machine learning intern", "United Kingdom", "uk"),
    ("data engineer intern", "United Kingdom", "uk"),
    ("software engineer intern", "Canada", "canada"),
    ("software developer co-op", "Toronto, ON", "canada"),
    ("machine learning intern", "Canada", "canada"),
    (f"software engineer intern {season.LABEL.lower()}", "United States", "usa"),
    ("software engineering intern", "United States", "usa"),
]
# Tested 18 Dec 2026 from a GitHub runner: Indeed answers; LinkedIn often answers 429 and Glassdoor 403 (they block
# data-centre addresses). LinkedIn stays in, since one search in a few gets through; Glassdoor is left out. No proxies or
# disguises: a site that refuses is skipped. (Not run from Veer's Mac, so his home address never gets blocked.)
SITES = ["indeed", "linkedin"]


def iso(v):
    if v is None or v != v:  # NaN
        return ""
    try:
        return v.isoformat()[:10]
    except AttributeError:
        return str(v)[:10]


def search(term, loc, country, hours, results, sites):
    from jobspy import scrape_jobs
    df = scrape_jobs(site_name=sites, search_term=term, location=loc, country_indeed=country, job_type="internship",
                     hours_old=hours, results_wanted=results, linkedin_fetch_description=False, verbose=0)
    out = []
    for r in df.to_dict("records"):
        url = r.get("job_url_direct") if isinstance(r.get("job_url_direct"), str) and r.get("job_url_direct") else r.get("job_url")
        if not isinstance(url, str) or not url:
            continue
        place = r.get("location") if isinstance(r.get("location"), str) else loc
        out.append(dict(id="jobspy:" + hashlib.sha1(str(r.get("job_url")).encode()).hexdigest()[:16],
                        company_name=str(r.get("company") or "").strip(), title=str(r.get("title") or "").strip(),
                        locations=[place], url=url, board_url=str(r.get("job_url") or ""), site=str(r.get("site") or ""),
                        posted=iso(r.get("date_posted")), active=True))
    return out


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--hours", type=int, default=26)
    ap.add_argument("--results", type=int, default=40)
    ap.add_argument("--keep-days", type=int, default=14)
    ap.add_argument("--quick", action="store_true", help="one search per country (test runs)")
    a = ap.parse_args(argv)
    today = datetime.date.today().isoformat()
    old = {}
    if os.path.exists(a.out):
        try:
            old = {x["id"]: x for x in json.load(open(a.out, encoding="utf-8")).get("listings", [])}
        except Exception:
            old = {}
    cut = (datetime.date.today() - datetime.timedelta(days=a.keep_days)).isoformat()
    found, errors = {}, []
    searches = [s for i, s in enumerate(SEARCHES) if not a.quick or s[2] not in {x[2] for x in SEARCHES[:i]}]
    for term, loc, country in searches:
        for site in SITES:  # one site at a time, so one site blocking us does not lose the others
            try:
                rows = search(term, loc, country, a.hours, a.results, [site])
            except Exception as e:
                errors.append(f"{site} '{term}' {loc}: {str(e)[:200]}")
                continue
            for x in rows:
                x["first_seen"] = old.get(x["id"], {}).get("first_seen", today)
                found[x["id"]] = x
            time.sleep(3)
    keep = {k: v for k, v in old.items() if (v.get("first_seen") or today) >= cut}
    keep.update(found)
    listings = sorted(keep.values(), key=lambda x: (x.get("first_seen", ""), x.get("posted", "")), reverse=True)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump({"updated": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                   "errors": errors, "listings": listings}, f, indent=1)
    print(f"{len(found)} found this run, {len(listings)} kept, {len(errors)} errors")
    for e in errors:
        print("  ", e)
    return 0 if found or not errors else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
