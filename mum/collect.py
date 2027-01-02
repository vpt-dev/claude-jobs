#!/usr/bin/env python3
"""Collect the Mum tab's listings from every source and write them to one file. Reading only: nothing signs in or applies.

  python3 mum/collect.py --out DIR [--discovered FILE] [--minutes 40] [--only NAME,NAME]

DIR holds mum.json (what the tab shows) and state.json (what each source last gave), kept on the `mum-data` branch by
.github/workflows/mum.yml. Sources:

  indeed, linkedin   job boards, through JobSpy (ZipRecruiter and Google Jobs were tried on 29 Dec 2026 and refuse GitHub's machines)
  boards      every employer board this repository knows on a system that lists all its jobs in one go (about 15,000)
  searched    Workday, Oracle, iCIMS and the other systems that must be searched, longest-unread first, for the time left
  state       State of Florida jobs
  government  city and county jobs on governmentjobs.com: named agencies, and a search of 50 miles around the towns and 25 around Orlando
  himalayas, jobicy, remoteok, workingnomads, weworkremotely, realwork   free feeds of remote jobs
  jobseveryhour, remotefirst, remotejobsorg, remowork   feeds made for other sites to show, credited and linked; the first is read whole once a day
  localpages, agencies, accountingboards   pages that simply list their openings, named in settings.json ("pages")
  workable, roberthalf, randstad, highered, insidehighered   public job searches and feeds of a job system, two staffing agencies and two university job boards

Every link read is also looked at for the employer's own board: one not known yet is added to the boards read from then on.

A role leaves the list when its own source is read again without it. A job-board role also leaves once no search has shown it
for two weeks. A site that refuses is reported in mum.json and skipped: no proxies, no disguises. Pages without a documented
feed are read only where the site's robots.txt allows it (allowed()); UKG and Paycor do not, so they are left out, as is Remotive (its
robots.txt closes /api/).
"""
import argparse
import collections
import concurrent.futures as cf
import datetime
import gzip
import html
import json
import logging
import os
import random
import re
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "mum"), os.path.join(ROOT, "tools")]
import companies  # noqa: E402
import places as P  # noqa: E402
import crawl  # noqa: E402
import rules  # noqa: E402
import watch  # noqa: E402

S = json.load(open(os.path.join(ROOT, "mum", "settings.json"), encoding="utf-8"))
NOW = datetime.datetime.now(datetime.timezone.utc)
TODAY = NOW.date().isoformat()
FORGET = 14          # days a job-board role stays after the last search that showed it
SEARCHED = set(watch.SEARCHED) | {"workday"}
SKIP = {"amazon", "apple", "google", "tiktok",  # their readers ask only for early-career technology roles
        "ukg"}  # its robots.txt does not allow its job search to be read
crawl.SEARCH_TERMS = tuple(S["board_searches"])
crawl.SEARCH_PAGES = 1


def posting(title, company, places, url, posted="", pay="", hours="", remote=False, via=""):
    return dict(title=re.sub(r"\s+", " ", title or "").strip(), company=re.sub(r"\s+", " ", company or "").strip() or "Not stated",
                places=[p for p in places if p], url=url, posted=(posted or "")[:10], pay=pay, hours=hours, remote=remote, via=via)


def judge(p):
    """The posting as the tab stores it, or None when it is another kind of work or somewhere else."""
    if not re.match(r"https?://", p["url"] or ""):
        return None
    k = rules.kind(p["title"])
    at = k and rules.where(p["places"], p["title"], S, p["remote"])
    if not at:
        return None
    return dict(p, kind=k, group=at[0], town=at[1], note=at[2], senior=rules.senior(p["title"]))


def money(lo, hi, per):
    per = {"hourly": "hour", "yearly": "year", "monthly": "month", "weekly": "week", "daily": "day", "annual": "year"}.get(str(per or "").lower(), str(per or "").lower())
    nums = sorted({float(x) for x in (lo, hi) if x is not None and x == x and float(x) > 0})
    if not nums:
        return ""
    return " to ".join(f"${n:,.2f}".replace(".00", "") for n in nums) + (f" {'an' if per == 'hour' else 'a'} {per}" if per in ("hour", "year", "month", "week", "day") else "")


# ---------------------------------------------------------------- job boards

def cell(v):
    return "" if v is None or v != v else str(v)


def from_jobspy(r, name, remote):
    types = {"fulltime": "Full-time", "parttime": "Part-time", "contract": "Contract", "temporary": "Temporary", "perdiem": "Per diem"}
    hours = ", ".join(types[t] for t in re.split(r"\W+", cell(r.get("job_type")).lower()) if t in types)
    return posting(cell(r.get("title")), cell(r.get("company")), [cell(r.get("location"))], cell(r.get("job_url_direct")) or cell(r.get("job_url")), cell(r.get("date_posted")),
                   money(r.get("min_amount"), r.get("max_amount"), r.get("interval")), hours, remote, name)


def jobspy(site, name):
    def read():
        from jobspy import scrape_jobs
        out, bad = [], []
        said = []  # JobSpy only logs a refusal and returns what it has, so its log is listened to
        ear = logging.Handler(logging.ERROR)
        ear.emit = lambda rec: said.append(rec.getMessage()) if site in rec.name.lower() else None
        logging.getLogger("jobspy").addHandler(ear)
        searches = [(t, a) for a in S["areas"] for t in S["local_searches"]] + [(t, None) for t in S["remote_searches"]]
        if site == "linkedin":
            random.shuffle(searches)  # it stops answering part-way, so each run starts somewhere else
        for term, near in searches:
            remote = near is None
            kw = dict(location="United States", is_remote=True) if remote else dict(location=near["place"], distance=near["miles"])
            try:
                df = scrape_jobs(site_name=[site], search_term=term, country_indeed="usa", results_wanted=300 if site == "indeed" else 60, verbose=0, **kw)
                out += [from_jobspy(r, name, remote) for r in df.to_dict("records")]
            except Exception as e:
                bad.append(f"{term}: {type(e).__name__} {str(e)[:100]}")
                if len(bad) >= 3 and not out:
                    break  # the site is refusing this connection
            if len(said) >= 2:
                bad.append(f"stopped at search {searches.index((term, near)) + 1} of {len(searches)}: {said[-1][:80]}")
                break
            time.sleep(10 if site == "linkedin" else 3)
        return out, bad
    return read


def himalayas():
    out, bad = {}, []
    for term in S["remote_searches"]:
        for page in range(1, 5):
            try:
                d = crawl.get("https://himalayas.app/jobs/api/search?" + urllib.parse.urlencode({"q": term.strip('"'), "country": "US", "sort": "recent", "page": page}), tries=1)
            except Exception as e:
                bad.append(f"{term}: {type(e).__name__} {str(e)[:80]}")
                break
            jobs = d.get("jobs") or []
            for j in jobs:
                day = datetime.datetime.fromtimestamp(j["pubDate"], datetime.timezone.utc).date().isoformat() if j.get("pubDate") else ""
                pay = money(j.get("minSalary"), j.get("maxSalary"), j.get("salaryPeriod") or "year") if (j.get("currency") or "USD") == "USD" else ""
                out[j.get("guid") or j.get("applicationLink")] = posting(j.get("title"), j.get("companyName"), ["Remote"], j.get("applicationLink"), day, pay, j.get("employmentType") or "", True, "Himalayas")
            time.sleep(2)
            if not jobs:
                break
    return list(out.values()), bad


def us_ok(where):
    return not where or bool(re.search(r"usa|united states|worldwide|anywhere|north america|americas", where, re.I))


def jobicy():
    out = []
    for tag in S["board_searches"]:
        d = crawl.get("https://jobicy.com/api/jobs?" + urllib.parse.urlencode({"count": 100, "geo": "usa", "tag": tag}))
        for j in d.get("jobs") or []:
            hours = j.get("jobType") or ""
            out.append(posting(html.unescape(j.get("jobTitle") or ""), html.unescape(j.get("companyName") or ""), ["Remote"], j.get("url"), j.get("pubDate"),
                               money(j.get("salaryMin"), j.get("salaryMax"), j.get("salaryPeriod")), ", ".join(hours) if isinstance(hours, list) else hours, True, "Jobicy"))
        time.sleep(2)
    return out, []


def remoteok():
    d = crawl.get("https://remoteok.com/api")
    return [posting(html.unescape(j["position"]), html.unescape(j.get("company") or ""), [j.get("location") or "Remote"], j.get("url"), j.get("date"), money(j.get("salary_min"), j.get("salary_max"), "year"), remote=True, via="Remote OK")
            for j in d if j.get("position")], []


def workingnomads():
    return [posting(j.get("title"), j.get("company_name"), ["Remote"], j.get("url"), j.get("pub_date"), remote=True, via="Working Nomads")
            for j in crawl.get("https://www.workingnomads.com/api/exposed_jobs/") if us_ok(j.get("location"))], []


def weworkremotely():
    out = {}
    for feed in ("categories/remote-management-and-finance-jobs.rss", "categories/all-other-remote-jobs.rss", "remote-jobs.rss"):
        for i in ET.fromstring(crawl.get_html("https://weworkremotely.com/" + feed)).iter("item"):
            v = lambda n: (i.findtext(n) or "").strip()
            company, _, title = v("title").partition(": ")
            try:
                day = datetime.datetime.strptime(v("pubDate")[5:16], "%d %b %Y").date().isoformat()
            except ValueError:
                day = ""
            if us_ok(v("region")):
                out[v("link")] = posting(title, company, ["Remote"], v("link"), day, hours=v("type"), remote=True, via="We Work Remotely")
        time.sleep(2)
    return list(out.values()), []


def realwork():
    out = []
    xml = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", page("https://www.realworkfromanywhere.com/rss.xml"))
    items = re.findall(r"<item>.*?</item>", xml, re.S)  # item by item: one badly written posting must not lose the rest
    for item in items:
        try:
            i = ET.fromstring(re.sub(r"&(?!#?\w+;)", "&amp;", re.sub(r"<(description|content:encoded)>.*?</\1>", "", item, flags=re.S)))
        except ET.ParseError:
            continue
        v = lambda n: (i.findtext(n) or "").strip()
        title, _, company = v("title").rpartition(" at ")
        out.append(posting(re.sub(r"\(remote\)", "", title, flags=re.I), company, ["Remote"], v("link"), rss_day(v("pubDate")), remote=True, via="Real Work From Anywhere"))
    return out, []


def rss_day(v):
    m = re.search(r"(\d{1,2}) (\w{3})\w* (\d{4})", v or "")
    try:
        return datetime.datetime.strptime(" ".join(m.groups()), "%d %b %Y").date().isoformat() if m else ""
    except ValueError:
        return ""


# ---------------------------------------------------------------- job searches and feeds that are not only for remote work

_ROBOTS, _ROBOTS_LOCK = {}, threading.Lock()


def robots_rules(text):
    """The Allow and Disallow lines of a robots.txt that are for our reader, or for everybody."""
    groups, names, open_ = {}, [], False
    for line in text.splitlines():
        k, _, v = line.split("#")[0].partition(":")
        k, v = k.strip().lower(), v.strip()
        if k == "user-agent":
            names = names + [v.lower()] if open_ else [v.lower()]
            open_ = True
            groups.setdefault(v.lower(), [])
        elif k in ("allow", "disallow"):
            open_ = False
            for n in names:
                if v:
                    groups[n].append((k == "allow", v))
    me = crawl.UA.split("/")[0].lower()
    return next((r for n, r in groups.items() if n != "*" and n and n in me), groups.get("*", []))


def may_read(rules_, url):
    """The longest rule that fits decides, with * and $ as the standard has them (Python's own parser reads "/api/*" as plain text)."""
    u = urllib.parse.urlparse(url)
    path = (u.path or "/") + ("?" + u.query if u.query else "")
    fits = [(len(v), yes) for yes, v in rules_ if re.match("".join(".*" if c == "*" else re.escape(c) for c in v.rstrip("$")) + ("$" if v.endswith("$") else ""), path)]
    return max(fits)[1] if fits else True


def allowed(url):
    """Does the site's robots.txt let us read this page? A site without one does not object."""
    host = "https://" + urllib.parse.urlparse(url).netloc
    with _ROBOTS_LOCK:
        r = _ROBOTS.get(host)
    if r is None:
        try:
            r = robots_rules(crawl.get_html(host + "/robots.txt"))
        except urllib.error.HTTPError as e:
            if e.code >= 500 or e.code == 429:
                raise
            r = []
        with _ROBOTS_LOCK:
            _ROBOTS[host] = r
    return may_read(r, url)


def page(url):
    if not allowed(url):
        raise PermissionError("robots.txt does not allow it")
    return crawl.get_html(url)


def paged(searches, read, pause=2):
    """Read each search page by page: read(search, n) gives (postings, more). One failure ends that search, three in a row the source."""
    out, bad, row = {}, [], 0
    for q in searches:
        for n in range(1, 11):
            try:
                try:
                    rows, more = read(q, n)
                except (TimeoutError, urllib.error.URLError) as e:
                    if isinstance(e, urllib.error.HTTPError):
                        raise
                    time.sleep(10)  # slow, not refusing: once more
                    rows, more = read(q, n)
                row = 0
            except Exception as e:
                bad.append(f"{q}, page {n}: {type(e).__name__} {str(e)[:80]}")
                row += 1
                break
            new = [r for r in rows if r["url"] not in out]
            out.update((r["url"], r) for r in new)
            time.sleep(pause)
            if not more or not new:
                break
        if row >= 3:
            break
    return list(out.values()), bad


def workable():
    """jobs.workable.com, Workable's own search over every employer on it."""
    token = {}

    def read(q, n):
        words, where = q
        ask = {"query": words, **where, **({"pageToken": token[words, str(where)]} if n > 1 else {})}
        url = "https://jobs.workable.com/api/v1/jobs?" + urllib.parse.urlencode(ask)
        if not allowed(url):
            raise PermissionError("robots.txt does not allow it")
        d = crawl.get(url)
        token[words, str(where)] = d.get("nextPageToken")
        rows = []
        for j in d.get("jobs") or []:
            remote = j.get("workplace") == "remote"
            at = [re.sub("TELECOMMUTE", "Remote", x) for x in j.get("locations") or []]
            if j.get("workplace") == "hybrid":
                at = [x + " (Hybrid)" for x in at if x != "Remote"]
            rows.append(posting(j.get("title"), (j.get("company") or {}).get("title"), at, j.get("url"), j.get("created"), hours=j.get("employmentType") or "", remote=remote, via="Workable"))
        return rows, bool(d.get("nextPageToken"))
    terms = [t.replace('"', "") for t in S["remote_searches"]]
    asks = [(t, {"location": "United States", "workplace": "remote"}) for t in terms] + [("accounting", {"location": t + ", Florida, United States"}) for t in S["towns"] + S["hubs"]]
    random.shuffle(asks)  # it says "too many requests" after a while, so each run starts somewhere else
    return paged(asks, read, 8)


_RH = re.compile(r'<a href="(https://www\.roberthalf\.com/us/en/job/[^"]+)"[^>]*>(.*?)</a>(.*?)(?=<a href="https://www\.roberthalf\.com/us/en/job/|\Z)', re.S)


def rh_page(h):
    out = []
    for url, title, rest in _RH.findall(h):
        v = lambda n: crawl.text((re.search(rf'data-subslot="{n}">(.*?)</', rest, re.S) or [0, ""])[1])
        num = lambda n: float(re.sub(r"[^\d.]", "", v(n)) or 0)
        site = v("worksite").lower()
        out.append(posting(crawl.text(title), "Robert Half", [v("location") + (" (Hybrid)" if site == "hybrid" else "")], url, v("date"), money(num("salary-min"), num("salary-max"), v("salary-period")), v("type").replace(" / ", ", "), site == "remote", "Robert Half"))
    return out


def roberthalf():
    def read(q, n):
        rows = rh_page(page(f"https://www.roberthalf.com/us/en/jobs/{q}" + (f"?pagenumber={n}" if n > 1 else "")))
        return rows, len(rows) >= 25
    return paged(["florida/all", "orlando-fl/all", "gainesville-fl/all"] + ["all/remote-" + t.replace(" ", "-") for t in S["agency_searches"]], read)


_RAND = re.compile(r'\{"application_id":.*?"reference_number":"[^"]*"\}')


def randstad_page(h):
    out = []
    for m in _RAND.findall(h):
        j = json.loads(m)
        # The page's data does not say whether a job is remote, so only a title that says so counts as remote.
        lo = j.get("minimum_salary") or 0
        out.append(posting(j.get("job_title"), "Randstad", [f"{j.get('city')}, {j.get('region')}"], j.get("url"), j.get("launch_date"), money(lo, j.get("maximum_salary"), "year" if lo > 1000 else "hour") if lo else "", via="Randstad"))
    return out


def randstad():
    def read(q, n):
        rows = randstad_page(page(f"https://www.randstadusa.com/jobs/{q}/" + (f"page-{n}/" if n > 1 else "")))
        return rows, len(rows) >= 30
    return paged(["q-remote-" + t.replace(" ", "-") for t in S["agency_searches"]] + [f"q-accounting/florida/{t.lower().replace(' ', '-')}" for t in S["towns"] + S["hubs"]], read)


def rss_jobs(xml, via):
    """A feed whose titles read "Employer: Job" or whose descriptions hold the place."""
    out = []
    for i in ET.fromstring(xml.lstrip("\ufeff \r\n")).iter("item"):
        v = lambda n: (i.findtext(n) or "").strip()
        company, _, title = v("title").partition(": ")
        about = crawl.text(html.unescape(v("description")))
        at = re.search(r"([A-Z][\w.'-]+(?: [A-Z][\w.'-]+)*, (?:Florida|FL))\b", about)
        said = re.search(r"\bremote\b", v("title") + " " + about, re.I)
        out.append(posting(title or company, company if title else "", [at.group(1) if at else "Remote" if said else about[-60:]], v("link").split("?")[0] if "/job/" in v("link") else v("link"), rss_day(v("pubDate")), via=via))
    return out


def insidehighered():
    out, bad = {}, []
    for term in S["agency_searches"]:
        for more in ("", "&LocationId=5828454"):  # the whole country's newest, then Florida's
            url = f"https://careers.insidehighered.com/jobsrss/?keywords={urllib.parse.quote(term)}{more}&countrycode=US"
            try:
                out.update((r["url"], r) for r in rss_jobs(page(url), "Inside Higher Ed"))
            except Exception as e:
                bad.append(f"{term}: {type(e).__name__} {str(e)[:80]}")
            time.sleep(1)
    return list(out.values()), bad


def highered():
    out, bad = {}, []
    for cat in (18, 213):  # Business and Financial Services; Bursar and Student Accounts
        try:
            out.update((r["url"], r) for r in rss_jobs(page(f"https://www.higheredjobs.com/rss/categoryFeed.cfm?catID={cat}"), "HigherEdJobs"))
        except Exception as e:
            bad.append(f"category {cat}: {type(e).__name__} {str(e)[:80]}")
        time.sleep(2)
    return list(out.values()), bad


# ---------------------------------------------------------------- feeds made for other sites to show, each asking for a link to its own page

def jeh_rows(xml):
    """One file of Jobs Every Hour's feed: openings from employers' own systems, Workday, iCIMS and Paycom among them."""
    for j in re.findall(r"<job>.*?</job>", xml, re.S):
        v = lambda n: html.unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", (re.search(rf"<{n}>(.*?)</{n}>", j, re.S) or [0, ""])[1])).strip()
        title = v("title")
        if not rules.kind(title) or v("country") not in ("US", "USA", "United States"):
            continue
        kind = v("remotetype").lower()
        remote = "remote" in kind and "hybrid" not in kind
        at = ", ".join(x for x in (v("city"), v("state")) if x)
        yield posting(title, v("company"), [at + (" (Hybrid)" if "hybrid" in kind else "") if at else "Remote" if remote else ""], v("url"), v("date"), v("salary"), v("jobtype"), remote, "Jobs Every Hour")


def jobseveryhour():
    """Its complete files once a day (about 200,000 openings), its short feeds by kind of work the rest of the time."""
    out, bad = {}, []
    base = "https://jobseveryhour.com/"
    if NOW.hour < 6 or os.environ.get("MUM_FULL"):
        for url in re.findall(r"<gzip>(.*?)</gzip>", page(base + "feeds/index.xml")):
            try:
                if not allowed(url):
                    raise PermissionError("robots.txt does not allow it")
                left = b""
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": crawl.UA}), timeout=120) as r, gzip.GzipFile(fileobj=r) as f:
                    while True:
                        more = f.read(1 << 24)
                        text = left + more
                        cut = text.rfind(b"</job>") + 6
                        out.update((p["url"], p) for p in jeh_rows(text[:cut].decode("utf-8", "replace")))
                        left = text[cut:]
                        if not more:
                            break
            except Exception as e:
                bad.append(f"{url.split('/')[-1]}: {type(e).__name__} {str(e)[:80]}")
            time.sleep(2)
        return list(out.values()), bad
    for role in ("roles/accounts-payable", "roles/accounts-receivable", "roles/billing-specialist", "roles/bookkeeper", "roles/accounting", "categories/accounting-finance"):
        try:
            for i in ET.fromstring(page(f"{base}{role}/feed.xml")).iter("item"):
                v = lambda n: (i.findtext(n) or "").strip()
                title, _, company = v("title").rpartition(" at ")
                at = v("description")[:120].split(". ")[0]  # "Rural Hall, NC, USA. We are ..."
                p = _PLACE.search(at)
                remote = bool(re.match(r"\W*remote\b", at, re.I))
                if p or remote:
                    out[v("link")] = posting(title, company, [f"{p[1]}, {p[2]}" if p else at], v("link"), rss_day(v("pubDate")), remote=remote, via="Jobs Every Hour")
        except Exception as e:
            bad.append(f"{role}: {type(e).__name__} {str(e)[:80]}")
        time.sleep(1)
    return list(out.values()), bad


def anywhere(places):
    return ["Remote" if re.fullmatch(r"\W*(worldwide|anywhere|global|north america|americas|remote)\W*", p or "", re.I) else p for p in places]


def remotefirst():
    def read(q, n):
        url = "https://remotefirstjobs.com/api/search-jobs?" + urllib.parse.urlencode({"query": q, "page": n - 1})
        if not allowed(url):
            raise PermissionError("robots.txt does not allow it")
        jobs = [] if n > 5 else crawl.get(url).get("jobs") or []
        return [posting(j.get("title"), j.get("company_name"), anywhere(j.get("locations") or []) or ["Remote"], j.get("url"), j.get("published_at"), money(j.get("salary_min"), j.get("salary_max"), "year"), remote=True, via="Remote First Jobs") for j in jobs], len(jobs) >= 100
    return paged(S["agency_searches"], read, 3)


def remotejobsorg():
    def read(q, n):
        url = "https://remotejobs.org/api/v1/jobs?" + urllib.parse.urlencode({"q": q, "limit": 50, "offset": 50 * (n - 1)})
        if not allowed(url):
            raise PermissionError("robots.txt does not allow it")
        d = crawl.get(url)
        jobs = d.get("data") or []
        return [posting(j.get("title"), (j.get("company") or {}).get("name"), anywhere([j.get("location") or "Remote"]), j.get("url"), j.get("posted_at"),
                        money(j.get("salary_min"), j.get("salary_max"), j.get("salary_period")) if j.get("salary_currency") in (None, "USD") else "", j.get("type") or "", True, "RemoteJobs.org") for j in jobs], (d.get("pagination") or {}).get("has_more") and n < 4
    return paged(S["agency_searches"], read, 3)


def remowork():
    out = {}
    for i in ET.fromstring(page("https://remowork.life/feeds/jobs/finance-and-accounting")).iter("item"):
        v = lambda n: (i.findtext(n) or "").strip()
        title, _, company = v("title").rpartition(" at ")
        at = re.search(r"Where:\s*(.*?)(?= Pay:| View the job|$)", crawl.text(re.sub(r"</p>", " View the job", html.unescape(v("description")))))
        link = v("link").split("?")[0]
        out[link] = posting(title, company, anywhere([at[1].strip() if at else "Unknown"]), link, rss_day(v("pubDate")), remote=True, via="RemoWork")
    return list(out.values()), []


# ---------------------------------------------------------------- plain lists of openings on employers', agencies' and boards' own pages

_STATES = ("Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|"
           "Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|"
           "Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming")
_PLACE = re.compile(rf"\b([A-Z][A-Za-z.' -]{{2,40}}), ?({_STATES}|AL|AK|AZ|AR|CA|CO|CT|DE|DC|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY)\b")
_PAY = re.compile(r"(?:\$|USD ?)[\d,.]+K?(?:\s*(?:-|–|to)\s*(?:\$|USD ?)?[\d,.]+K?)?(?: ?/ ?(?:hr|hour|yr|year)| (?:per|an|a) (?:hour|year)| hourly| yearly)?", re.I)
_BADGE = re.compile(r"^(\+ ?)?(new!?|featured|apply( now)?|learn more.*|view( job)?|details|remote|hot|urgent|save|\W*)$", re.I)


def text_day(v):
    m = re.search(r"\b(\d{1,2})/(\d{1,2})/(20\d\d)\b", v)
    try:
        if m:
            return datetime.date(int(m[3]), int(m[1]), int(m[2])).isoformat()
        m = re.search(r"\b([A-Z][a-z]{2})[a-z]*\.? (\d{1,2}), (20\d\d)\b", v)
        return datetime.datetime.strptime(" ".join(m.groups()), "%b %d %Y").date().isoformat() if m else ""
    except ValueError:
        return ""


def table(h, url, row, company, place, via=""):
    """Openings written as plain rows with no link of their own: they lead to the page itself."""
    names = [crawl.text(x) for x in re.findall(row, h, re.S)]
    return [posting(t, company, [place], url + "#" + re.sub(r"\W+", "-", t.lower()).strip("-"), via=via) for t in dict.fromkeys(names) if t]


def listing(h, url, link, company="", place="", via="", town_in_link=False, title_in_link=False):
    """The openings on a page that simply lists them: every link that fits `link`, with the place, pay and date written beside it.
    Without a company, the first words after the title name it, as job boards write it. "{title}" in place stands for the title."""
    h = re.sub(r"<(script|style|svg|head)\b.*?</\1>|<!--.*?-->", " ", h, flags=re.S | re.I)
    h = re.sub(r"<(\w+)[^>]*\bw-condition-invisible\b[^>]*>[^<]*</\1>", " ", h)  # words a page holds but does not show
    hits = [m for m in re.finditer(r"<a\b[^>]*?href=(\"|')(.*?)\1[^>]*>", h, re.S | re.I) if re.search(link, html.unescape(m[2]))]
    out = {}
    for i, m in enumerate(hits):
        to = urllib.parse.urljoin(url, html.unescape(m[2]).strip().replace("\\", "/")).split("#")[0]
        end = next((n.start() for n in hits[i + 1:] if n[2] != m[2]), len(h))
        parts = [html.unescape(re.sub(r"\s+", " ", x)).strip() for x in re.split(r"<[^>]*>", h[m.end():min(end, m.end() + 6000)])]
        parts = [x for x in parts if x]
        title = next((x for x in parts[:4] if not _BADGE.match(x)), "")
        if title_in_link:
            title = re.sub(r"[-_]+", " ", urllib.parse.unquote(urllib.parse.urlparse(to).path.rstrip("/").split("/")[-1])).title()
        if not title or to in out and not rules.kind(title):
            continue
        near = [x for x in parts[:25] if len(x) < 120]
        who = company or next((x.split(" • ")[0] for x in near[1:4] if x != title and not (_BADGE.match(x) or _PLACE.search(x.split(" • ")[0]) or _PAY.match(x) or text_day(x))), "")
        said = " | ".join(near)
        at = next((f"{p[1].strip()}, {p[2]}" for look in (_PLACE.fullmatch, _PLACE.search) for x in near[1:] + near[:1] for p in [look(re.sub(r"(,? \d{5}.*|, USA?)$", "", x))] if p), "")
        if town_in_link:  # the board writes "job-title-city-state-id" in its links
            at = at or re.sub(r"-", " ", urllib.parse.urlparse(to).path.split("/")[-1]).title()
        flat = re.search(r"\bhybrid\b", " ".join(parts), re.I)
        remote = bool(re.search(r"\b(fully |100% )?remote\b(?! after)", said, re.I)) and not flat
        pay = _PAY.search(said)
        row = posting(title, who, [(at or place.replace("{title}", title)) + (" (Hybrid)" if flat else "") if at or place else "Remote" if remote else ""], to, text_day(said), pay[0].strip() if pay else "", remote=remote, via=via)
        out.setdefault(to, row)
    return list(out.values())


def listings(name):
    """Every page of one kind in settings.json's "pages". {n} in an address is the page number."""
    def read_all():
        out, bad = {}, []

        def one(s):
            got, last = {}, s.get("last", 1)
            for n in range(1, last + 1):
                url = (s["next"] if n > 1 else s["url"]).replace("{n}", str(n))
                try:
                    h = page(url)
                except urllib.error.HTTPError as e:
                    if n > 1 and e.code == 404:
                        break  # past the last page
                    raise
                via = s.get("via") or "Employer's own site"
                rows = table(h, url, s["row"], s["company"], s["place"], via) if s.get("row") else listing(h, url, s["link"], s.get("company", ""), s.get("place", ""), via, s.get("town_in_link", False), s.get("title_in_link", False))
                rows = [r for r in rows if r["url"] not in got]
                got.update((r["url"], r) for r in rows)
                if not rows:
                    break
                time.sleep(2)
            return got
        for s in S["pages"][name]:
            try:
                got = one(s)
                out.update(got)
                if not got and not s.get("may_be_empty"):
                    bad.append(f"{s.get('company') or s['via']}: no openings found on the page")
            except Exception as e:
                bad.append(f"{s.get('company') or s['via']}: {type(e).__name__} {str(e)[:80]}")
        return list(out.values()), bad
    return read_all


# ---------------------------------------------------------------- government

_GOV = re.compile(r'<a\b[^>]*href="(/careers/[^"/]+/jobs/(\d+)/[^"]*)"[^>]*>(.*?)</a>', re.S | re.I)


def gov_page(h, company):
    out = {}
    for m in _GOV.finditer(h):
        title = crawl.text(m.group(3))
        if title and m.group(2) not in out:
            out[m.group(2)] = posting(title, company[0], [company[1]], "https://www.governmentjobs.com" + html.unescape(m.group(1)).split("?")[0], via="Government jobs")
    return list(out.values())


_NEAR = re.compile(r'<li class="job-item"([^>]*)>(.*?)href="(/jobs/[^"]+)"', re.S)


def gov_search(h):
    out = []
    for tag, _, link in _NEAR.findall(h):
        v = lambda n: html.unescape((re.search(rf'data-{n}="([^"]*)"', tag) or [0, ""])[1])
        lo, hi = (float(v("salary-" + n) or 0) if re.fullmatch(r"[\d.]*", v("salary-" + n)) else 0 for n in ("min", "max"))
        out.append(posting(v("job-title"), v("job-employer"), [v("job-location")], "https://www.governmentjobs.com" + link.split("?")[0], pay=money(lo, hi, "year" if hi > 1000 else "hour"), hours=v("job-type"), via="Government jobs"))
    return out


def nearby():
    """governmentjobs.com's own search: every agency within 50 miles of the towns or 25 of Orlando, not only the ones named in settings.json."""
    def read(ask, n):
        q, place, miles = ask
        rows = gov_search(page("https://www.governmentjobs.com/jobs?" + urllib.parse.urlencode({"keyword": q, "location": place, "distance": miles, **({"page": n} if n > 1 else {})})))
        return rows, len(rows) >= 10
    return paged([(q, *at) for at in ((S["near"]["place"], 50), ("Orlando, FL", 25)) for q in S["agency_searches"]], read)


def government():
    out, bad = [], []
    for name, agency in S["government"].items():
        town = {"City of Leesburg": "Leesburg, FL", "City of Ocala": "Ocala, FL"}.get(name, name + ", FL")
        try:
            for page in range(1, 6):
                h = crawl.get_html(f"https://www.governmentjobs.com/careers/home/index?agency={agency}&sort=PostingDate&isDescendingSort=true&page={page}", headers={"X-Requested-With": "XMLHttpRequest"})
                got = gov_page(h, (name, town))
                new = [g for g in got if g["url"] not in {o["url"] for o in out}]
                out += new
                if len(new) < 10:
                    break
                time.sleep(1)
        except Exception as e:
            bad.append(f"{name}: {type(e).__name__} {str(e)[:80]}")
    if not out and not bad:
        bad.append("no postings read, so the page may have changed")
    return out, bad


def from_board(r, state=False):
    p = r.get("pay") or {}
    pay = money(p.get("min"), p.get("max"), p.get("period")) if isinstance(p, dict) and p.get("cur", "USD") == "USD" else ""
    return posting(r["title"], r["company"], r["locations"], r["url"], r["posted"], pay, via="State of Florida" if state else "Employer's own site")


def state():
    return [from_board(r, True) for r in crawl.successfactors(S["state_site"])], []


# ---------------------------------------------------------------- employers' own boards

def boards(discovered, found=None, wide=()):
    """Every employer board the repository knows: {key: seed}."""
    out = {}
    files = [os.path.join(ROOT, *f) for f in (("data", "watch", "boards.json"), ("data", "watch", "wide_boards.json"), ("seeds.json",))]
    for f in files + ([discovered] if discovered else []):
        for s in json.load(open(f, encoding="utf-8")):
            out.setdefault(s["ats"] + ":" + s["board"], dict(ats=s["ats"], board=s["board"], company=s.get("company") or re.split(r"[./|]", s["board"])[0].title()))
    for f in wide:  # boards seen on the open web, most of them employers with no technology roles; the slow systems are full already
        for s in json.load(open(f, encoding="utf-8")):
            if s["ats"] not in SEARCHED:
                out.setdefault(s["ats"] + ":" + s["board"], dict(ats=s["ats"], board=s["board"], company=s["company"]))
    for s in S["extra_boards"] + list((found or {}).values()):
        out.setdefault(s["ats"] + ":" + s["board"], s)
    return {k: s for k, s in out.items() if (s["ats"] in crawl.FETCH or s["ats"] in OWN) and s["ats"] not in SKIP}


def adp(s):
    """ADP Workforce Now career centres. board = "cid/ccId". The list comes about 20 at a time whatever is asked for."""
    cid, cc = s["board"].split("/")
    out, n = [], 0
    for _ in range(60):
        d = crawl.get("https://workforcenow.adp.com/mascsr/default/careercenter/public/events/staffing/v1/job-requisitions?" + urllib.parse.urlencode({"cid": cid, "ccId": cc, "lang": "en_US", "$top": 20, "$skip": n}))
        jobs = d.get("jobRequisitions") or []
        for j in jobs:
            jid = next((f.get("stringValue") for f in (j.get("customFieldGroup") or {}).get("stringFields") or [] if (f.get("nameCode") or {}).get("codeValue") == "ExternalJobID"), None)
            at = [((x.get("nameCode") or {}).get("shortName") or "").strip() for x in j.get("requisitionLocations") or []]
            link = "https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html?" + urllib.parse.urlencode({"cid": cid, "ccId": cc, "lang": "en_US", **({"jobId": jid} if jid else {})})
            out.append(crawl.job(s, j.get("requisitionTitle", ""), at, link, j.get("postDate") or ""))
        n += len(jobs)
        if not jobs or n >= ((d.get("meta") or {}).get("totalNumber") or 10 ** 6):
            break
        time.sleep(crawl.PAUSE)
    return out


_GUID = re.compile(r"/recruiting/jobs/All/([0-9a-f-]{36})", re.I)


def paylocity(s):
    """Paylocity job pages. board = "job/ID", any one posting: it leads to the employer's full list, whose id is kept in the seed."""
    base = "https://recruiting.paylocity.com/recruiting/jobs/"
    if s["board"].startswith("all/"):
        s["guid"] = s["board"][4:]
    if not s.get("guid"):
        s["guid"] = _GUID.search(crawl.get_html(base + "Details/" + s["board"].split("/")[1])).group(1)
        time.sleep(crawl.PAUSE)
    d = json.loads(re.search(r"window\.pageData\s*=\s*(\{.*?\});?\s*</script>", crawl.get_html(base + "All/" + s["guid"]), re.S).group(1))
    out = []
    for j in d.get("Jobs") or []:
        if not j.get("IsInternal"):
            a = j.get("JobLocation") or {}
            at = [", ".join(x for x in (a.get("City"), a.get("State")) if x), j.get("LocationName") or "", "Remote" if j.get("IsRemote") else ""]
            out.append(crawl.job(s, j.get("JobTitle", ""), at, f"{base}Details/{j['JobId']}" if j.get("JobId") else base + "All/" + s["guid"], j.get("PublishedDate") or ""))
    return out


def isolved(s):
    """isolved and ApplicantPro career sites. board = the site's host."""
    base = "https://" + s["board"]
    if not s.get("site"):
        h = page(base + "/jobs/")
        s["site"] = re.search(r'"domain_id":\s*"?(\d+)', h).group(1)
        name = re.search(r'"organization_name":\s*"((?:[^"\\]|\\.)+)"', h)
        s["company"] = json.loads('"' + name.group(1) + '"') if name else s["company"]
        time.sleep(crawl.PAUSE)
    url = f"{base}/core/jobs/{s['site']}?getParams=%7B%7D"
    if not allowed(url):
        raise PermissionError("robots.txt does not allow it")
    return [crawl.job(s, j.get("title", ""), [", ".join(x for x in (j.get("city"), j.get("abbreviation")) if x), "Remote" if "remote" in str(j.get("workplaceType")).lower() else ""], j.get("jobUrl"), month_day(j.get("startDateRef")))
            for j in (crawl.get(url).get("data") or {}).get("jobs") or [] if (j.get("iso3") or "USA") == "USA"]


def month_day(v):
    try:
        return datetime.datetime.strptime(v or "", "%b %d, %Y").date().isoformat()
    except ValueError:
        return ""


def hireology(s):
    """Hireology career sites (car dealers, care homes, franchises). board = the site's name."""
    d = crawl.get(f"https://api.hireology.com/v2/public/careers/{s['board']}?page_size=500")
    return [crawl.job(dict(s, company=(j.get("organization") or {}).get("name") or s["company"]), j.get("name", ""),
                      [f"{x.get('city')}, {x.get('state')}" + (" (Hybrid)" if j.get("hybrid") else "") for x in j.get("locations") or []] + (["Remote"] if j.get("remote") else []), j.get("career_site_url"), (j.get("created_at") or "")[:10])
            for j in d.get("data") or [] if j.get("status") == "Open"]


OWN = {"adp": adp, "paylocity": paylocity, "isolved": isolved, "hireology": hireology}


def board_of(url):
    """companies.board_of, plus the systems small employers use."""
    p = urllib.parse.urlparse(url or "")
    host, seg, q = p.netloc.lower().split(":")[0], [x for x in p.path.split("/") if x], urllib.parse.parse_qs(p.query)
    if host.startswith("workforcenow.") and q.get("cid"):
        return "adp", q["cid"][0] + "/" + q.get("ccId", ["19000101_000001"])[0]
    if host == "recruiting.paylocity.com":
        g = _GUID.search(p.path)
        if g:
            return "paylocity", "all/" + g.group(1).lower()
        m = re.search(r"/(?:Details|Apply)/(\d+)", p.path, re.I)
        return ("paylocity", "job/" + m.group(1)) if m else None
    if host == "www.applicantpro.com" and seg[:1] == ["openings"] and len(seg) > 1:
        return "isolved", seg[1].lower() + ".applicantpro.com"
    if re.fullmatch(r"[\w-]+\.(applicantpro|isolvedhire)\.com", host) and host.split(".")[0] not in ("www", "admin", "feeds", "app", "api"):
        return "isolved", host
    if host == "careers.hireology.com" and seg:
        return "hireology", seg[0].lower()
    return companies.board_of(url)


def note_boards(rows, found, known):
    """Remember the employers' own boards that job-board links lead to."""
    low = {k.lower() for k in known}
    paid = {b["company"].lower() for b in found.values() if b["ats"] == "paylocity"}  # its links do not name the employer's list
    for p in rows:
        b = board_of(p["url"])
        if b and b[0] == "paylocity":
            if p["company"].lower() in paid:
                continue
            paid.add(p["company"].lower())
        if b and (b[0] in crawl.FETCH or b[0] in OWN) and b[0] not in SKIP and ":".join(b).lower() not in low:
            found.setdefault(":".join(b), dict(ats=b[0], board=b[1], company=p["company"]))
            low.add(":".join(b).lower())


def read_board(seed):
    if seed["ats"] == "workday":
        rows = watch.workday(dict(seed, terms=S["board_searches"], pages=1))
    else:
        rows = (OWN.get(seed["ats"]) or watch.FETCH[seed["ats"]])(seed)
    got = []
    for r in rows:
        if not rules.kind(r["title"]):
            continue
        # The country the employer's system gives settles it: a list may show a post in Manila as only "Remote".
        said = P.countries([], r["hints"]) if r.get("hints") else ["??"]
        if "US" not in said and "??" not in said:
            continue
        # A list view may say only "3 Locations": the posting itself names them.
        if seed["ats"] == "workday" and r.get("_detail") and re.search(r"\d+ locations", " ".join(r["locations"]), re.I):
            try:
                time.sleep(watch.WD_PAUSE)
                crawl.detail(r)
            except Exception:
                pass
        j = judge(from_board(r))
        if j:
            got.append(j)
    return got


class Pace:
    """One request run at a time per host family, so no site is asked by many threads at once."""

    def __init__(self):
        self.locks, self.guard = collections.defaultdict(threading.Lock), threading.Lock()

    def of(self, seed):
        with self.guard:
            m = re.search(r"\.(wd\d+)/", seed["board"]) if seed["ats"] == "workday" else None
            return self.locks[m.group(1) if m else seed["ats"] if seed["ats"] in OWN else seed["ats"] + seed["board"]]


def read_boards(todo, state, until, threads, report, name):
    """Read boards in the order given until the time is up. Each board that answers replaces what it gave before."""
    pace, busy, last = Pace(), [0], {}
    lock, down, full = threading.Lock(), collections.Counter(), collections.Counter()

    def one(item):
        key, seed = item
        if down[seed["ats"]] >= 40:  # 40 connection failures in a row: the whole system is offline
            return key, None, "offline"
        if full[seed["ats"]] >= 30:  # it keeps saying "too many requests": leave it alone until the next try
            return key, None, "busy"
        if time.time() > until or (seed["ats"] == "workday" and busy[0] >= watch.WD_MAX_BUSY):
            return key, None, "waiting"
        with pace.of(seed):
            if time.time() > until:
                return key, None, "waiting"
            try:
                got = read_board(seed)
                down[seed["ats"]] = full[seed["ats"]] = 0
                return key, got, ""
            except watch.Busy:
                with lock:
                    busy[0] += 1
                return key, None, "busy"
            except urllib.error.HTTPError as e:
                if e.code == 429 or e.code == 503 and seed["ats"] in OWN:  # one address for every employer, saying "not now"
                    with lock:
                        busy[0] += 1
                        full[seed["ats"]] += 1
                    return key, None, "busy"
                return key, None, f"HTTP {e.code}"
            except Exception as e:
                down[seed["ats"]] = down[seed["ats"]] + 1 if isinstance(e, (urllib.error.URLError, TimeoutError)) else 0
                return key, None, type(e).__name__

    def again(first):
        """The answers, then a second and later try, two minutes apart, for boards of systems that were only busy."""
        yield from first
        while waiting and time.time() + 150 < until:
            ask, n = [i for i in todo if i[0] in waiting and i[1]["ats"] != "workday"], len(waiting)
            waiting.clear()
            if not ask:
                break
            time.sleep(120)
            full.clear()
            yield from pool.map(one, ask)
            if len(waiting) >= n:
                break

    waiting = set()
    with cf.ThreadPoolExecutor(threads) as pool:
        for key, got, err in again(pool.map(one, todo)):
            if err == "busy":
                waiting.add(key)
            b = state["boards"].setdefault(key, {})
            last[key] = err or "read"
            if err:
                if err not in ("waiting", "busy", "offline"):
                    b["read"] = NOW.timestamp()  # its turn is used, so a dead board does not stay first in the queue
                    b["fails"] = b.get("fails", 0) + 1
                    if b["fails"] >= 4 or err == "HTTP 404":
                        b.pop("jobs", None)
                continue
            b.update(read=NOW.timestamp(), fails=0)
            if got:
                b["jobs"] = got
            else:
                b.pop("jobs", None)
    by = collections.defaultdict(collections.Counter)
    for key, how in last.items():
        by[key.split(":")[0]][how] += 1
    errs = collections.Counter(last.values())
    report[name] = dict(boards=len(todo), read=errs.pop("read", 0), not_read=dict(errs.most_common(6)))
    print(name, report[name], flush=True)
    for ats, n in by.items():
        print("  ", ats, dict(n.most_common(5)), flush=True)


# ---------------------------------------------------------------- one list

AGENCY = re.compile(r"^(spherion|jobot|ledgent|remx|michael page|4 corner resources|hh staffing|accountants one|accountingfly|career group companies|robert half|randstad|kforce|aston carter|adecco|kelly|insight global|lhh|vaco|beacon hill|express employment|accountemps|creative financial staffing)\b", re.I)


def same(j):
    norm = lambda x: re.sub(r"[^a-z0-9]", "", re.sub(r"\b(inc|llc|corp|co|the|company|remote|fl)\b", "", x.lower()))
    return norm(j["company"]) + "|" + norm(re.sub(r"\([^)]*\)|\b[rR]?-?\d{4,}\b", "", j["title"])) + "|" + j["town"] + (
        "|" + norm(j["places"][0].split(",")[0]) if AGENCY.search(j["company"]) and j["places"] else "")  # an agency has the same title open for many employers


def rank(j):  # the employer's own link is the one to apply through
    return (0 if j["via"] in ("Employer's own site", "State of Florida", "Government jobs") else 1, 0 if not re.search(r"indeed\.com|linkedin\.com|ziprecruiter\.com|google\.", j["url"]) else 1)


def merge(state, today=TODAY):
    """One line per role, the best link first, with when it was first seen."""
    found = collections.defaultdict(list)
    year = (datetime.date.fromisoformat(today) - datetime.timedelta(days=365)).isoformat()  # a post left up for longer is not a real opening
    for b in state["boards"].values():
        for j in b.get("jobs") or []:
            if (not j["posted"] or j["posted"] >= year) and "demo" not in j["company"].lower():
                found[same(j)].append(j)
    cut = (datetime.date.fromisoformat(today) - datetime.timedelta(days=S["max_age_days"])).isoformat()
    for rows in state["sources"].values():
        for j in rows.values():
            if not j["posted"] or j["posted"] >= cut:
                found[same(j)].append(j)
    # Kinds are worked out again here, so a change of rules also reaches roles saved before it.
    found = {k: [dict(j, kind=rules.kind(j["title"]), senior=rules.senior(j["title"])) for j in js] for k, js in found.items() if rules.kind(js[0]["title"])}
    found = {k: js for k, js in found.items() if js[0]["group"] != "remote" or rules.where(js[0]["places"], js[0]["title"], S, True)}
    out, first = [], state.setdefault("first", {})
    for k, js in found.items():
        js.sort(key=rank)
        a = dict(js[0])
        for f in ("pay", "hours", "posted"):
            a[f] = a[f] or next((j[f] for j in js if j[f]), "")
        a["note"] = "" if any(not j["note"] for j in js) else a["note"]
        a["via"] = sorted({j["via"] for j in js}, key=lambda v: (v != a["via"], v))
        a["seen"] = first.setdefault(k, today)
        a.pop("remote", None)
        a.pop("last", None)
        out.append(a)
    state["first"] = {k: v for k, v in first.items() if k in found or v >= cut}
    out.sort(key=lambda j: (j["posted"] or j["seen"], j["title"]), reverse=True)
    return out


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--discovered")
    ap.add_argument("--wide", action="append", default=[], help="more boards, as cc_boards.json lists them")
    ap.add_argument("--minutes", type=float, default=40, help="time for employers' boards")
    ap.add_argument("--only", default="")
    a = ap.parse_args(argv)
    socket.setdefaulttimeout(25)
    only = set(filter(None, a.only.split(",")))
    on = lambda n: not only or n in only
    path = os.path.join(a.out, "state.json")
    state_ = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    st = {"boards": state_.get("boards", {}), "sources": state_.get("sources", {}), "first": state_.get("first", {}), "report": state_.get("report", {}), "found": state_.get("found", {})}
    began = time.time()

    readers = {"indeed": jobspy("indeed", "Indeed"), "linkedin": jobspy("linkedin", "LinkedIn"),
               "himalayas": himalayas, "jobicy": jobicy, "remoteok": remoteok, "workingnomads": workingnomads, "weworkremotely": weworkremotely, "realwork": realwork,
               "workable": workable, "roberthalf": roberthalf, "randstad": randstad, "insidehighered": insidehighered, "highered": highered, "nearby": nearby, "jobseveryhour": jobseveryhour, "remotefirst": remotefirst, "remotejobsorg": remotejobsorg, "remowork": remowork,
               **{k: listings(k) for k in S["pages"]}, "government": government, "state": state}

    report = {k: v for k, v in st["report"].items() if k in readers or k in ("boards", "searched", "workableboards") or k in OWN}
    st["report"] = report

    def run(name):
        try:
            return name, *readers[name]()
        except Exception as e:
            return name, [], [f"{type(e).__name__} {str(e)[:120]}"]

    for s in json.load(open(os.path.join(ROOT, "mum", "local_boards.json"), encoding="utf-8")):  # employers hiring around the towns
        st["found"].setdefault(s["ats"] + ":" + s["board"], s)
    known = boards(a.discovered, st["found"], a.wide)
    with cf.ThreadPoolExecutor(len(readers)) as pool:
        for name, rows, bad in pool.map(run, [n for n in readers if on(n)]):
            note_boards(rows, st["found"], known)
            kept = {}
            for p in rows:
                j = judge(p)
                if j:
                    kept[j["url"]] = dict(j, last=TODAY)
            old = st["sources"].get(name, {})
            if name in ("state", "government") and rows and not bad:
                old = {}  # read in full, so what is missing has closed
            keep = (NOW.date() - datetime.timedelta(days=FORGET)).isoformat()
            st["sources"][name] = {**{u: j for u, j in old.items() if j["last"] >= keep}, **kept}
            report[name] = dict(read=len(rows), kept=len(kept), problems=bad[:3], at=NOW.isoformat(timespec="minutes"))
            print(name, report[name], flush=True)

    every = boards(a.discovered, st["found"], a.wide)
    print(len(st["found"]), "employers' boards found through job-board links")
    st["boards"] = {k: v for k, v in st["boards"].items() if k in every}
    order = sorted(every.items(), key=lambda kv: (kv[0] not in st["found"], st["boards"].get(kv[0], {}).get("read", 0), kv[0]))  # local and hiring employers first
    report.pop("mac", None)
  
    # Queues side by side: systems with one address for everybody go one request at a time and must not hold up the rest.
    group = lambda ats: ats if ats in OWN else "workableboards" if ats == "workable" else "searched" if ats in SEARCHED else "boards"
    with cf.ThreadPoolExecutor(3 + len(OWN)) as pool:
        for f in [pool.submit(read_boards, [i for i in order if group(i[1]["ats"]) == n], st, began + a.minutes * 60, threads, report, n)
                  for n, threads in (("boards", 16), ("searched", 12), ("workableboards", 2), *((n, 1) for n in OWN)) if on(n)]:
            f.result()

    jobs = merge(st)
    old = os.path.join(a.out, "mum.json")
    if os.path.exists(old) and not only:
        was = len(json.load(open(old, encoding="utf-8"))["jobs"])
        assert len(jobs) >= 0.4 * was, f"{len(jobs)} roles against {was} before: not saving a list that shrank this much"
    os.makedirs(a.out, exist_ok=True)
    json.dump(st, open(path, "w", encoding="utf-8"), separators=(",", ":"))
    keep = ("title", "company", "kind", "group", "town", "note", "senior", "places", "url", "posted", "pay", "hours", "via", "seen")
    json.dump({"built": NOW.isoformat(timespec="minutes").replace("+00:00", "Z"), "towns": S["towns"], "report": report, "jobs": [{k: j[k] for k in keep} for j in jobs]},
              open(old, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(len(jobs), "roles:", dict(collections.Counter(j["group"] for j in jobs)), dict(collections.Counter(j["kind"] for j in jobs)))


if __name__ == "__main__":
    main(sys.argv[1:])
