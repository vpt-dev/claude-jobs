#!/usr/bin/env python3
"""Collect the Mum tab's listings from every source and write them to one file. Reading only: nothing signs in or applies.

  python3 mum/collect.py --out DIR [--discovered FILE] [--minutes 40] [--only NAME,NAME]

DIR holds mum.json (what the tab shows) and state.json (what each source last gave), kept on the `mum-data` branch by
.github/workflows/mum.yml. Sources:

  indeed, linkedin   job boards, through JobSpy (ZipRecruiter and Google Jobs were tried on 29 Dec 2026 and refuse GitHub's machines)
  boards      every employer board this repository knows on a system that lists all its jobs in one go (about 15,000)
  searched    Workday, Oracle, iCIMS and the other systems that must be searched, longest-unread first, for the time left
  state       State of Florida jobs
  government  city and county jobs on governmentjobs.com
  himalayas, remotive, jobicy, muse, remoteok, workingnomads, weworkremotely   free feeds of remote jobs

Every link read is also looked at for the employer's own board: one not known yet is added to the boards read from then on.

A role leaves the list when its own source is read again without it. A job-board role also leaves once no search has shown it
for two weeks. A site that refuses is reported in mum.json and skipped: no proxies, no disguises.
"""
import argparse
import collections
import concurrent.futures as cf
import datetime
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
import crawl  # noqa: E402
import rules  # noqa: E402
import watch  # noqa: E402

S = json.load(open(os.path.join(ROOT, "mum", "settings.json"), encoding="utf-8"))
NOW = datetime.datetime.now(datetime.timezone.utc)
TODAY = NOW.date().isoformat()
FORGET = 14          # days a job-board role stays after the last search that showed it
SEARCHED = set(watch.SEARCHED) | {"workday"}
SKIP = {"amazon", "apple", "google", "tiktok"}  # their readers ask only for early-career technology roles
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
        near = S["near"]
        said = []  # JobSpy only logs a refusal and returns what it has, so its log is listened to
        ear = logging.Handler(logging.ERROR)
        ear.emit = lambda rec: said.append(rec.getMessage()) if site in rec.name.lower() else None
        logging.getLogger("jobspy").addHandler(ear)
        searches = [(t, False) for t in S["local_searches"]] + [(t, True) for t in S["remote_searches"]]
        if site == "linkedin":
            random.shuffle(searches)  # it stops answering part-way, so each run starts somewhere else
        for term, remote in searches:
            kw = dict(location="United States", is_remote=True) if remote else dict(location=near["place"], distance=near["miles"])
            try:
                df = scrape_jobs(site_name=[site], search_term=term, country_indeed="usa", results_wanted=300 if site == "indeed" else 60, verbose=0, **kw)
                out += [from_jobspy(r, name, remote) for r in df.to_dict("records")]
            except Exception as e:
                bad.append(f"{term}: {type(e).__name__} {str(e)[:100]}")
                if len(bad) >= 3 and not out:
                    break  # the site is refusing this connection
            if len(said) >= 2:
                bad.append(f"stopped at search {searches.index((term, remote)) + 1} of {len(searches)}: {said[-1][:80]}")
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


def remotive():
    d = crawl.get("https://remotive.com/api/remote-jobs")
    return [posting(j.get("title"), j.get("company_name"), ["Remote"], j.get("url"), j.get("publication_date"), j.get("salary") or "", (j.get("job_type") or "").replace("_", "-").capitalize(), True, "Remotive")
            for j in d.get("jobs") or [] if us_ok(j.get("candidate_required_location"))], []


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


def muse():
    """The Muse's public API: its accounting roles in the towns and remote."""
    out, bad, cats = [], [], ["Accounting and Finance", "Accounting", "Finance"]
    for place in ["Flexible / Remote"] + [t + ", FL" for t in S["towns"]]:
        for page in range(1, 41):
            d = None
            while cats and d is None:
                try:
                    d = crawl.get("https://www.themuse.com/api/public/jobs?" + urllib.parse.urlencode({"category": cats[0], "location": place, "page": page}), tries=1)
                except Exception as e:
                    bad.append(f"{cats[0]}, {place}, page {page}: {type(e).__name__} {str(e)[:60]}")
                    if out or "404" not in str(e):
                        break
                    cats.pop(0)  # the name of the category has changed before
            if d is None:
                break
            for j in d.get("results") or []:
                at = [x.get("name", "") for x in j.get("locations") or []]
                out.append(posting(j.get("name"), (j.get("company") or {}).get("name"), at, (j.get("refs") or {}).get("landing_page"), j.get("publication_date"), remote=any("Remote" in x for x in at), via="The Muse"))
            if page >= (d.get("page_count") or 0):
                break
            time.sleep(1)
    return out, bad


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


# ---------------------------------------------------------------- government

_GOV = re.compile(r'<a\b[^>]*href="(/careers/[^"/]+/jobs/(\d+)/[^"]*)"[^>]*>(.*?)</a>', re.S | re.I)


def gov_page(h, company):
    out = {}
    for m in _GOV.finditer(h):
        title = crawl.text(m.group(3))
        if title and m.group(2) not in out:
            out[m.group(2)] = posting(title, company[0], [company[1]], "https://www.governmentjobs.com" + html.unescape(m.group(1)).split("?")[0], via="Government jobs")
    return list(out.values())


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

def boards(discovered, found=None):
    """Every employer board the repository knows: {key: seed}."""
    out = {}
    files = [os.path.join(ROOT, *f) for f in (("data", "watch", "boards.json"), ("data", "watch", "wide_boards.json"), ("seeds.json",))]
    for f in files + ([discovered] if discovered else []):
        for s in json.load(open(f, encoding="utf-8")):
            out.setdefault(s["ats"] + ":" + s["board"], dict(ats=s["ats"], board=s["board"], company=s.get("company") or re.split(r"[./|]", s["board"])[0].title()))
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


OWN = {"adp": adp, "paylocity": paylocity}


def board_of(url):
    """companies.board_of, plus the systems small employers use."""
    p = urllib.parse.urlparse(url or "")
    host, seg, q = p.netloc.lower().split(":")[0], [x for x in p.path.split("/") if x], urllib.parse.parse_qs(p.query)
    if host.startswith("workforcenow.") and q.get("cid"):
        return "adp", q["cid"][0] + "/" + q.get("ccId", ["19000101_000001"])[0]
    if host == "recruiting.paylocity.com":
        m = re.search(r"/(?:Details|Apply)/(\d+)", p.path, re.I)
        return ("paylocity", "job/" + m.group(1)) if m else None
    if host.endswith("ultipro.com") and "JobBoard" in seg[1:2] and len(seg) > 2:
        return "ukg", f"{host}/{seg[0]}/{seg[2]}"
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
    pace, done, errs, busy, by = Pace(), 0, collections.Counter(), [0], collections.defaultdict(collections.Counter)
    lock = threading.Lock()

    def one(item):
        key, seed = item
        if time.time() > until or (seed["ats"] == "workday" and busy[0] >= watch.WD_MAX_BUSY):
            return key, None, "waiting"
        with pace.of(seed):
            if time.time() > until:
                return key, None, "waiting"
            try:
                return key, read_board(seed), ""
            except watch.Busy:
                with lock:
                    busy[0] += 1
                return key, None, "busy"
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    with lock:
                        busy[0] += 1
                    return key, None, "busy"
                return key, None, f"HTTP {e.code}"
            except Exception as e:
                return key, None, type(e).__name__

    with cf.ThreadPoolExecutor(threads) as pool:
        for key, got, err in pool.map(one, todo):
            b = state["boards"].setdefault(key, {})
            by[key.split(":")[0]][err or "read"] += 1
            if err:
                errs[err] += 1
                if err not in ("waiting", "busy"):
                    b["read"] = NOW.timestamp()  # its turn is used, so a dead board does not stay first in the queue
                    b["fails"] = b.get("fails", 0) + 1
                    if b["fails"] >= 4 or err == "HTTP 404":
                        b.pop("jobs", None)
                continue
            done += 1
            b.update(read=NOW.timestamp(), fails=0)
            if got:
                b["jobs"] = got
            else:
                b.pop("jobs", None)
    report[name] = dict(boards=len(todo), read=done, not_read=dict(errs.most_common(6)))
    print(name, report[name], flush=True)
    for ats, n in by.items():
        print("  ", ats, dict(n.most_common(5)), flush=True)


# ---------------------------------------------------------------- one list

def same(j):
    norm = lambda x: re.sub(r"[^a-z0-9]", "", re.sub(r"\b(inc|llc|corp|co|the|company|remote|fl)\b", "", x.lower()))
    return norm(j["company"]) + "|" + norm(re.sub(r"\([^)]*\)|\b[rR]?-?\d{4,}\b", "", j["title"])) + "|" + j["town"]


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
    ap.add_argument("--mac", help="mum_workday.json from the watch-data branch: Workday boards read on the Mac")
    ap.add_argument("--minutes", type=float, default=40, help="time for employers' boards")
    ap.add_argument("--only", default="")
    a = ap.parse_args(argv)
    socket.setdefaulttimeout(25)
    only = set(filter(None, a.only.split(",")))
    on = lambda n: not only or n in only
    path = os.path.join(a.out, "state.json")
    state_ = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    st = {"boards": state_.get("boards", {}), "sources": state_.get("sources", {}), "first": state_.get("first", {}), "report": state_.get("report", {}), "found": state_.get("found", {})}
    report = {k: v for k, v in st["report"].items() if k not in ("ziprecruiter", "google")}
    st["report"] = report
    began = time.time()

    readers = {"indeed": jobspy("indeed", "Indeed"), "linkedin": jobspy("linkedin", "LinkedIn"),
               "himalayas": himalayas, "remotive": remotive, "jobicy": jobicy, "muse": muse, "remoteok": remoteok, "workingnomads": workingnomads, "weworkremotely": weworkremotely, "government": government, "state": state}

    def run(name):
        try:
            return name, *readers[name]()
        except Exception as e:
            return name, [], [f"{type(e).__name__} {str(e)[:120]}"]

    for s in json.load(open(os.path.join(ROOT, "mum", "local_boards.json"), encoding="utf-8")):  # employers hiring around the towns
        st["found"].setdefault(s["ats"] + ":" + s["board"], s)
    known = boards(a.discovered, st["found"])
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

    every = boards(a.discovered, st["found"])
    print(len(st["found"]), "employers' boards found through job-board links")
    st["boards"] = {k: v for k, v in st["boards"].items() if k in every}
    order = sorted(every.items(), key=lambda kv: (kv[0] not in st["found"], st["boards"].get(kv[0], {}).get("read", 0), kv[0]))  # local and hiring employers first
    mac = json.load(open(a.mac, encoding="utf-8")) if a.mac and os.path.exists(a.mac) else {}
    for k, b in mac.items():
        if k in every and b["read"] > st["boards"].get(k, {}).get("read", 0):
            st["boards"][k] = {"read": b["read"], "fails": 0, **({"jobs": b["jobs"]} if b["jobs"] else {})}
    report["mac"] = dict(boards=sum(s["ats"] == "workday" for s in every.values()), read=len(mac))
    order = [i for i in order if i[0] not in mac or mac[i[0]]["read"] < time.time() - 3 * 86400]
    # Three queues side by side: systems with one address for everybody go one request at a time and must not hold up the rest.
    group = lambda ats: "small" if ats in OWN else "searched" if ats in SEARCHED else "boards"
    with cf.ThreadPoolExecutor(3) as pool:
        for f in [pool.submit(read_boards, [i for i in order if group(i[1]["ats"]) == n], st, began + a.minutes * 60, threads, report, n)
                  for n, threads in (("boards", 16), ("searched", 12), ("small", 4)) if on(n)]:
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
    json.dump([s for s in st["found"].values() if s["ats"] == "workday"], open(os.path.join(a.out, "found.json"), "w", encoding="utf-8"), separators=(",", ":"))
    print(len(jobs), "roles:", dict(collections.Counter(j["group"] for j in jobs)), dict(collections.Counter(j["kind"] for j in jobs)))


if __name__ == "__main__":
    main(sys.argv[1:])
