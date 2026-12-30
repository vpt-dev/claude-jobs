#!/usr/bin/env python3
"""Read early-career roles from the employer job boards listed in seeds.json.

Usage: python3 crawl.py seeds.json ats_jobs.json [--previous OLD.json] [--limit N]

Uses each employer's public job-board endpoint (the one its own careers page calls). Standard
library only. Polite: a pause between requests to a host, a few boards at a time, an honest
User-Agent.

What is kept: internships, placements, graduate and junior technology roles in the UK, Canada
or the US, plus roles whose location cannot be worked out (kept as unknown, never guessed).
For each kept role outside the US the requirement sentences of the posting are stored, so
eligibility is judged from what the posting says.

--previous  rows from the last run are carried forward for any board that fails this time,
            so a board being down is not mistaken for all its roles closing.
--limit     try only the first N boards; the result goes to "<out>.partial", never the real file.
"""
import concurrent.futures as cf
import datetime
import html
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import eligibility as E
import places
import season

UA = "early-career-jobs-board/0.1 (personal job search tool)"
TIMEOUT = 25
PAUSE = 0.4       # seconds between requests to the same host
STALE_DAYS = 14   # how long a failed board's last known rows are kept
# Raise this when the filters or stored fields change, so the next automatic refresh re-crawls every board.
CRAWL_VERSION = 4

INTERN = re.compile(r"\bintern(ship)?s?\b|co-?op\b|placement|summer (analyst|associate|engineer|developer|technolog\w*|student|program(me)?|scheme)|"
                    r"year in industry|off[- ]?cycle|spring (week|insight)|insight (week|program(me)?|day)|thesis|stagiaire|\bstage (en|de|d')|^stage\s*[-–:]|"
                    r"working student|werkstudent|vacation (scheme|placement|student)|"
                    # added 18 Dec 2026 for bank student roles (RBC "2027 CFO, Summer Markets Data Analyst (4 months)"):
                    r"summer (\w+ ){0,2}(analyst|developer|engineer|scientist)|"
                    r"\bstudents?\b(?! (success|services?|affairs|recruit\w*|loans?|advis\w*|support|experience|life|engagement|accounts?|financ\w*|housing|union|outcomes|records))", re.I)
EARLY = re.compile(INTERN.pattern + r"|new grad|graduate|early career|entry[- ]level|university|campus|junior|\bjr\b|apprentice|trainee|"
                   r"\(\d{1,2}(\s*[-–]\s*\d{1,2})? months?\)|" + r"associate (software|engineer|product manager)|\bapm\b|\b20(2[6-9]|3\d) (start|grad)|"
                   # widened Dec 2026 (Veer: "absolutely anything technical", incl. AI PhD / ML roles):
                   r"\bph\.?d\b|doctoral|post-?doc|\bresiden(cy|t)\b|\bfellow(ship)?s?\b|rotation(al)? program|"
                   r"analyst (program(me)?|development|class)|\b20(2[7-9]|3\d) (analyst|associate)|"
                   r"\b(engineer|developer|analyst|scientist|researcher|programmer|technologist)\s*,?\s*(I|1)\b(?!\s*[-/]\s*(II|2))", re.I)
# Seniority words. Not applied to explicit internship titles: "Product Manager Intern" and
# "Software Engineer Intern - 4 months" are internships.
SENIOR = re.compile(r"\bsenior\b|\bsr\.?\b|(?<!technical )\bstaff\b|principal|director|(?<!product )(?<!program )(?<!project )\bmanager\b|\blead\b|head of|\bvp\b|"
                    r"architect|\b(II|III|IV)\b|\b(engineer|developer|analyst|scientist|designer|associate|level|grade) [2-5]\b|\b[2-9]\+ years", re.I)
TECH = re.compile(r"software|\bswe\b|\bsde\b|\br ?& ?d\b|reinforcement learning|deployment strategist|engineer|developer|data|machine learning|\bml\b|\bai\b|quant|trading|trader|research|statistic|analyst|scientist|hardware|"
                  r"firmware|fpga|security|cyber|devops|\bsre\b|product (manager|management|owner|analyst|design)|actuar|\bit\b|information technology|"
                  r"technolog|technical|\bqa\b|quality assurance|\btest(ing|er)?\b|\bux\b|\bui\b|cloud|network|systems?\b|infrastructure|\bweb\b|mobile|"
                  r"digital|comput|programm|automation|robot|analytics|business intelligence|platform|solutions (engineer|architect)|electronic|electrical|"
                  r"embedded|semiconductor|mathemat|physics|informati(cs|que)|logiciel|d[ée]veloppeu|donn[ée]es|"
                  r"algorithm|operations research|econometric|bioinformatic|computational|\bnlp\b|vision|\bllm|genai|deep learning|"
                  r"silicon|\bbi\b|model(l)?ing|speech|simulation|geospatial|\bgis\b|\basic\b|\brtl\b|verification|photonic|quantum|aerospace|avionics|mechatronic|risk model", re.I)


def wanted(title):
    """Whether a title is an early-career technology role."""
    if not EARLY.search(title) or not TECH.search(title):
        return False
    return bool(INTERN.search(title)) or not SENIOR.search(title)


def field(title):
    """The field of a role, as the site shows it: Quant, "Data, AI & Stats", Hardware, Product, Software or Other."""
    t = " " + title.lower() + " "
    # "Business Developer" and "Corporate Development" are sales and strategy roles, not software development.
    t = re.sub(r"(business|corporate|sales|market) develop(er|ment)\w*", " ", t)
    if re.search(r"quant(?!um)|trader|trading|algo(rithm)? dev|strats?\b|actuar", t):
        return "Quant"
    if re.search(r"machine learning|reinforcement learning|\bml\b|\bai\b|data scien|data analy|data engineer|analytics|statistic|research scientist|deep learning|\bnlp\b|computer vision|applied scien|\bllm|biostat|\bdata\b|genai|artificial intel", t):
        return "Data, AI & Stats"
    if re.search(r"hardware|fpga|asic|embedded|firmware|electrical|rtl|silicon|\bvlsi|circuit|analog|verification engineer|\bpcb|semiconductor|mechanical|robotics hardware|photonic|\brf\b", t):
        return "Hardware"
    if re.search(r"product manage|program manage|\bapm\b|\btpm\b|product owner|product analyst|project manage", t):
        return "Product"
    if re.search(r"software|developer|engineer|programm|full.?stack|front.?end|back.?end|\bweb\b|mobile|\bios\b|android|devops|\bsre\b|cloud|platform|"
                 r"security|cyber|\bqa\b|\btest|infrastructure|systems?\b|\bit\b|technolog|technical|\bswe\b|\bsde\b|comput|automation|network|digital|"
                 r"d[ée]veloppeu|logiciel", t):
        return "Software"
    if re.search(r"analyst|business intelligence|econom|\brisk\b|consult|operations research|research|\br ?& ?d\b", t):
        return "Analyst"  # analyst and research roles outside software and data (added Dec 2026)
    return "Other"  # not guessed: a title that names no field is left unclassified


def get(url, body=None, tries=3):
    """Fetch JSON. Retries when the server is busy or sends a broken reply; a missing board (404) is not retried."""
    headers = {"User-Agent": UA, "Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers=headers)
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == tries - 1:
                raise
        except (json.JSONDecodeError, urllib.error.URLError, socket.timeout, ConnectionError):
            if attempt == tries - 1:
                raise
        time.sleep(2 + 4 * attempt)


def text(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(s or ""))).strip()


PAY = re.compile(r"([$£]|C\$|CA\$|USD|GBP|CAD)\s?(\d{2,3}(?:,\d{3})?(?:\.\d+)?)\s?(k)?(?:\s?(?:-|–|—|to)\s?(?:[$£]|C\$|CA\$)?\s?(\d{2,3}(?:,\d{3})?(?:\.\d+)?)\s?(k)?)?\s?(?:(?:per|an|a|/)\s?(hour|hr|year|yr|annum|month))?", re.I)


def find_pay(s):
    """Return {min,max,cur,period} from free text, or None. Only accepts plausible pay figures."""
    for m in PAY.finditer(s or ""):
        cur = {"$": "USD", "£": "GBP", "USD": "USD", "GBP": "GBP", "CAD": "CAD"}.get(m.group(1).upper(), "CAD")
        lo = float(m.group(2).replace(",", "")) * (1000 if m.group(3) else 1)
        hi = float(m.group(4).replace(",", "")) * (1000 if m.group(5) else 1) if m.group(4) else lo
        unit = (m.group(6) or "").lower()
        period = "hour" if unit in ("hour", "hr") else "month" if unit == "month" else "year"
        if re.match(r"\s?(million|billion|bn|mm?)\b", (s or "")[m.end():m.end() + 9], re.I):
            continue  # funding or revenue, not pay
        if not unit and lo < 15000:
            continue  # a bare small number is too ambiguous to call pay
        if period == "year" and not (15000 <= lo <= 900000):
            continue
        if period == "hour" and not (8 <= lo <= 300):
            continue
        return {"min": lo, "max": max(lo, hi), "cur": cur, "period": period}
    return None


def job(seed, title, locs, url, posted="", desc="", pay=None, hints=()):
    """One posting as read from a board. `desc` is the raw description; it is reduced to requirement sentences later."""
    return {"company": seed["company"], "title": (title or "").strip(), "locations": [l for l in locs if l], "url": url,
            "posted": (posted or "")[:10], "pay": pay, "ats": seed["ats"], "board": seed["board"],
            "hints": [h for h in hints if h], "_desc": desc or ""}


def greenhouse(s):
    d = get(f"https://boards-api.greenhouse.io/v1/boards/{s['board']}/jobs?content=true&pay_transparency=true")
    out = []
    for j in d.get("jobs", []):
        pay = None
        for r in j.get("pay_input_ranges") or []:
            if r.get("min_cents"):
                pay = {"min": r["min_cents"] / 100, "max": (r.get("max_cents") or r["min_cents"]) / 100,
                       "cur": r.get("currency_type", "USD"), "period": "hour" if r["min_cents"] < 30000 else "year"}
                break
        offices = [o.get("location") or o.get("name") for o in j.get("offices") or []]
        out.append(job(s, j.get("title", ""), [(j.get("location") or {}).get("name", "")], j.get("absolute_url", ""),
                       j.get("first_published") or j.get("updated_at"), html.unescape(j.get("content") or ""), pay, hints=offices))
    return out


def lever(s):
    out = []
    for j in get(f"https://api.lever.co/v0/postings/{s['board']}?mode=json"):
        c = j.get("categories") or {}
        sr = j.get("salaryRange") or {}
        pay = {"min": sr["min"], "max": sr.get("max", sr["min"]), "cur": sr.get("currency", "USD"),
               "period": "hour" if "hour" in (sr.get("interval") or "") else "year"} if sr.get("min") else None
        posted = time.strftime("%Y-%m-%d", time.gmtime(j["createdAt"] / 1000)) if j.get("createdAt") else ""
        desc = "\n".join([j.get("description") or j.get("descriptionPlain") or ""]
                         + [(x.get("text") or "") + "\n" + (x.get("content") or "") for x in j.get("lists") or []]
                         + [j.get("additional") or j.get("additionalPlain") or ""])
        out.append(job(s, j.get("text", ""), c.get("allLocations") or [c.get("location", "")], j.get("hostedUrl", ""), posted, desc, pay,
                       hints=["iso:" + j["country"]] if j.get("country") else ()))
    return out


def ashby(s):
    d = get(f"https://api.ashbyhq.com/posting-api/job-board/{_q(s['board'])}?includeCompensation=true")
    out = []
    for j in d.get("jobs", []):
        locs = [j.get("location", "")] + [x.get("location", "") for x in j.get("secondaryLocations") or []]
        comp = (j.get("compensation") or {}).get("compensationTierSummary") or ""
        country = ((j.get("address") or {}).get("postalAddress") or {}).get("addressCountry")
        r = job(s, j.get("title", ""), locs, j.get("jobUrl", ""), j.get("publishedAt"), j.get("descriptionHtml") or j.get("descriptionPlain") or "",
                find_pay(comp), hints=[country])
        out.append(r)
    return out


def smartrecruiters(s):
    out, off = [], 0
    while True:
        d = get(f"https://api.smartrecruiters.com/v1/companies/{s['board']}/postings?limit=100&offset={off}")
        for j in d.get("content", []):
            l = j.get("location") or {}
            loc = ", ".join(x for x in [l.get("city"), l.get("region")] if x)
            r = job(s, j.get("name", ""), [loc], f"https://jobs.smartrecruiters.com/{s['board']}/{j.get('id')}", j.get("releasedDate"),
                    hints=["iso:" + l["country"]] if l.get("country") else ())
            r["_detail"] = ("smartrecruiters", f"https://api.smartrecruiters.com/v1/companies/{s['board']}/postings/{j.get('id')}")
            out.append(r)
        off += 100
        if off >= d.get("totalFound", 0) or off >= 2000:
            return out
        time.sleep(PAUSE)


def workable(s):
    d = get(f"https://apply.workable.com/api/v1/widget/accounts/{s['board']}?details=true")
    out = []
    for j in d.get("jobs", []):
        loc = ", ".join(x for x in [j.get("city"), j.get("state")] if x)
        more = [x for x in j.get("locations") or [] if isinstance(x, dict)]
        locs = [loc] + [", ".join(v for v in [x.get("city"), x.get("region")] if v) for x in more]
        hints = [j.get("country")] + ["iso:" + x["countryCode"] for x in more if x.get("countryCode")]
        out.append(job(s, j.get("title", ""), list(dict.fromkeys(locs)), j.get("url") or j.get("shortlink", ""), j.get("published_on"),
                       j.get("description") or "", hints=hints))
    return out


WD_TERMS = ("intern", "internship", "co-op", "graduate", "new grad", "student", "placement", "early career", "phd")


def _days_ago(s):
    m = re.search(r"(\d+)\+?\s+days?\s+ago", s or "", re.I)
    n = int(m.group(1)) if m else 0 if re.search(r"today", s or "", re.I) else 1 if re.search(r"yesterday", s or "", re.I) else None
    return (datetime.date.today() - datetime.timedelta(days=n)).isoformat() if n is not None else ""


def workday(s):
    host, site = s["board"].split("/", 1)
    tenant = host.split(".")[0]
    base = f"https://{host}.myworkdayjobs.com"
    out, seen = [], set()
    # Search for early-career terms so large employers do not need thousands of requests.
    for term in WD_TERMS:
        off = 0
        while off < 600:
            d = get(f"{base}/wday/cxs/{tenant}/{site}/jobs", {"appliedFacets": {}, "limit": 20, "offset": off, "searchText": term})
            posts = d.get("jobPostings", [])
            for j in posts:
                path = j.get("externalPath", "")
                if not path or path in seen:
                    continue
                seen.add(path)
                r = job(s, j.get("title", ""), [j.get("locationsText", "")], f"{base}/{site}{path}", _days_ago(j.get("postedOn")))
                r["_detail"] = ("workday", f"{base}/wday/cxs/{tenant}/{site}{path}")
                out.append(r)
            off += 20
            if len(posts) < 20:
                break
            time.sleep(PAUSE)
    return out


# ---- hiring systems added Dec 2026 (read by watch.py from GitHub; see data/watch/README.md) ----
# Large employers on these systems are searched with a few early-career words instead of being read in full.
SEARCH_TERMS = ("intern", "internship", "co-op", "graduate", "student", "phd")
SEARCH_PAGES = 2


def get_html(url, body=None, headers=None):
    """Fetch a page as text (for systems that have no JSON feed)."""
    h = {"User-Agent": UA, "Accept": "text/html,application/xhtml+xml"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=body, headers=h)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read().decode("utf-8", "replace")


def _q(s):
    return urllib.parse.quote(s, safe="")


def oracle(s):
    """Oracle Recruiting Cloud (JPMorgan, Texas Instruments, BNY, Honeywell...). board = "host/siteNumber"."""
    host, site = s["board"].split("/", 1)
    out, seen = [], set()
    for term in SEARCH_TERMS:
        for page in range(SEARCH_PAGES):
            d = get(f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true"
                    f"&expand=requisitionList.secondaryLocations&finder=findReqs;siteNumber={site},limit=50,offset={50 * page},"
                    f"keyword=%22{_q(term)}%22,sortBy=POSTING_DATES_DESC")
            items = (d.get("items") or [{}])[0]
            reqs = items.get("requisitionList") or []
            for j in reqs:
                jid = str(j.get("Id") or "")
                if not jid or jid in seen:
                    continue
                seen.add(jid)
                locs = [j.get("PrimaryLocation") or ""] + [x.get("Name") or "" for x in j.get("secondaryLocations") or []]
                hints = ["iso:" + c for c in [j.get("PrimaryLocationCountry")] + [x.get("CountryCode") for x in j.get("secondaryLocations") or []] if c]
                out.append(job(s, j.get("Title", ""), locs, f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{jid}",
                               j.get("PostedDate") or "", hints=hints))
            if len(reqs) < 50:
                break
            time.sleep(PAUSE)
    return out


def jibe(s):
    """Career sites built on iCIMS Jibe (careers.garmin.com, jobs.keysight.com, careers.rivian.com...). board = host."""
    out, seen = [], set()
    for term in SEARCH_TERMS:
        for page in range(1, SEARCH_PAGES + 1):
            d = get(f"https://{s['board']}/api/jobs?keywords={_q(term)}&page={page}&limit=100&sortBy=posted_date&descending=true&internal=false")
            jobs = d.get("jobs") or []
            for w in jobs:
                j = w.get("data") or w
                slug = str(j.get("slug") or j.get("req_id") or "")
                if not slug or slug in seen:
                    continue
                seen.add(slug)
                locs = [j.get("full_location") or j.get("location_name") or ", ".join(x for x in [j.get("city"), j.get("state")] if x)]
                hints = ["iso:" + j["country_code"]] if j.get("country_code") else [j.get("country")]
                out.append(job(s, j.get("title", ""), locs, f"https://{s['board']}/jobs/{slug}?lang=en-us", (j.get("posted_date") or "")[:10], hints=hints))
            if len(jobs) < 100:
                break
            time.sleep(PAUSE)
    return out


def eightfold(s):
    """Eightfold career sites (Microsoft, Qualcomm, Lockheed Martin...). board = "host" or "host|domain"."""
    host, _, domain = s["board"].partition("|")
    if not domain:
        t = host.split(".")[0] if host.endswith("eightfold.ai") else host.split(".")[-2]
        domain = t + ".com"
    out, seen = [], set()
    for term in SEARCH_TERMS:
        for start in range(0, 10 * SEARCH_PAGES * 3, 10):
            try:
                d = get(f"https://{host}/api/apply/v2/jobs?domain={domain}&query={_q(term)}&start={start}&num=10&sort_by=timestamp")
                pos = d.get("positions") or []
            except urllib.error.HTTPError as e:
                if e.code not in (403, 404):
                    raise
                d = get(f"https://{host}/api/pcsx/search?domain={domain}&query={_q(term)}&start={start}&sort_by=timestamp")
                pos = (d.get("data") or d).get("positions") or []
            for j in pos:
                jid = str(j.get("id") or "")
                if not jid or jid in seen:
                    continue
                seen.add(jid)
                locs = j.get("locations") or j.get("standardizedLocations") or [j.get("location") or ""]
                ts = j.get("t_create") or j.get("postedTs")
                posted = time.strftime("%Y-%m-%d", time.gmtime(ts)) if isinstance(ts, (int, float)) and ts > 0 else ""
                url = j.get("canonicalPositionUrl") or j.get("positionUrl") or f"/careers/job/{jid}"
                if url.startswith("/"):
                    url = f"https://{host}{url}"
                out.append(job(s, j.get("name", ""), locs, url, posted))
            if len(pos) < 10:
                break
            time.sleep(PAUSE)
    return out


def bamboohr(s):
    """BambooHR (small and mid-size firms). board = the company's bamboohr.com subdomain."""
    d = get(f"https://{s['board']}.bamboohr.com/careers/list")
    out = []
    for j in d.get("result") or []:
        loc = j.get("atsLocation") or j.get("location") or {}
        locs = [", ".join(x for x in [loc.get("city"), loc.get("state") or loc.get("province")] if x)]
        out.append(job(s, j.get("jobOpeningName", ""), locs, f"https://{s['board']}.bamboohr.com/careers/{j.get('id')}",
                       hints=[loc.get("country")]))
    return out


def ukg(s):
    """UKG Pro / UltiPro recruiting. board = "host/TENANT/board-id"."""
    host, tenant, bid = s["board"].split("/", 2)
    base = f"https://{host}/{tenant}/JobBoard/{bid}"
    out, seen = [], set()
    for term in SEARCH_TERMS[:4]:
        d = get(f"{base}/JobBoardView/LoadSearchResults", {"opportunitySearch": {"Top": 100, "Skip": 0, "QueryString": term, "Filters": [],
                "OrderBy": [{"Value": "postedDateDesc", "PropertyName": "PostedDate", "Ascending": False}]}})
        for j in d.get("opportunities") or []:
            jid = j.get("Id")
            if not jid or jid in seen:
                continue
            seen.add(jid)
            locs, hints = [], []
            for l in j.get("Locations") or []:
                a = l.get("Address") or {}
                locs.append(", ".join(x for x in [a.get("City"), (a.get("State") or {}).get("Code")] if x) or l.get("LocalizedDescription") or "")
                if (a.get("Country") or {}).get("Code"):
                    hints.append("iso:" + a["Country"]["Code"])
            out.append(job(s, j.get("Title", ""), locs, f"{base}/OpportunityDetail?opportunityId={jid}", (j.get("PostedDate") or "")[:10], hints=hints))
        time.sleep(PAUSE)
    return out


def rippling(s):
    """Rippling ATS. board = the company's slug on ats.rippling.com."""
    d = get(f"https://api.rippling.com/platform/api/ats/v1/board/{s['board']}/jobs")
    out = []
    for j in d if isinstance(d, list) else d.get("items") or d.get("jobs") or []:
        wl = j.get("workLocation") or {}
        locs = [wl.get("label") or ""] + [x.get("name") or "" for x in j.get("locations") or [] if isinstance(x, dict)]
        url = j.get("url") or f"https://ats.rippling.com/{s['board']}/jobs/{j.get('uuid') or j.get('id')}"
        out.append(job(s, j.get("name") or j.get("title", ""), locs, url))
    return out


_ANCHOR = re.compile(r"""<a\b[^>]*?href=["']([^"']+)["'][^>]*>(.*?)</a>""", re.S | re.I)
_BUTTON = re.compile(r"(apply|view|read|learn|see|share|save|more|details|job|now|online|here|\W)*", re.I)


def _fragments(h):
    """The separate pieces of text in some HTML, in reading order."""
    return [f for f in (text(x) for x in re.split(r"[\n|•·]", html.unescape(re.sub(r"<[^>]+>", "\n", re.sub(r"\s+", " ", h))))) if f]


def _places(frags, company):
    """The pieces that name a place. "Tesco UK" beside "Bengaluru" is the brand, so it only counts when nothing else does."""
    frags = [f.replace("_", ", ") if re.match(r"[A-Z]{2}_", f) else f for f in frags]  # "US_CT_Stamford"
    found = [f for f in frags if len(f) <= 90 and not re.search(r"\b(requisition|job|req) id\b", f, re.I) and places.countries([f]) != ["??"]]
    own = company.lower().split()[0]
    return [f for f in found if not f.lower().startswith(own)] or found


def _linked_roles(h, base, role_id):
    """The roles a page links to: [id, link, title, the HTML beside it]. Sites style their lists differently and often link a
    role twice (title and "Read more", desktop and phone), so only the link and the text up to the next role are used."""
    out, host = [], urllib.parse.urlsplit(base).netloc
    for m in _ANCHOR.finditer(h):
        link = urllib.parse.urljoin(base, html.unescape(m.group(1)))
        rid = role_id.search(link)
        if not rid or urllib.parse.urlsplit(link).netloc != host:
            continue
        rid, title = next(g for g in rid.groups() if g), text(m.group(2))
        title = "" if _BUTTON.fullmatch(title) else title
        if out and out[-1][0] == rid:
            out[-1][2] = out[-1][2] or title
            continue
        if out:
            out[-1][4] = m.start()
        out.append([rid, link, title, m.end(), len(h)])
    return [(rid, link, title, h[start:min(end, start + 4000)]) for rid, link, title, start, end in out if title]


def _page_title(h):
    return text((re.search(r"<title[^>]*>(.*?)</title>", h, re.S | re.I) or [""] * 2)[1])[:60] or f"{len(h)} characters, no title"


_SF_NONE = re.compile(r"no (open )?(positions|jobs|results|vacancies|opportunities)|0 (results|jobs)|not find any|no matching|returned no", re.I)
_SF_ID = re.compile(r"/job/[^/?#]+/(\d{6,})/?(?:[?#]|$)")


def _sf_script(s):
    """SuccessFactors sites whose page fills in the list by script (Deloitte Canada, Bombardier, Skyworks...): the same list as JSON."""
    out, seen = [], set()
    for term in SEARCH_TERMS:
        for page in range(SEARCH_PAGES):
            d = get(f"https://{s['board']}/services/recruiting/v1/jobs", {
                "locale": "en_US", "pageNumber": page, "sortBy": "date", "keywords": term, "location": "", "facetFilters": {}, "brand": "",
                "skills": [], "categoryId": 0, "alertId": "", "rcmCandidateId": ""}, tries=1)
            if "jobSearchResult" not in d:
                raise ValueError("no list")
            rows = [j.get("response") or {} for j in d["jobSearchResult"] or []]
            for j in rows:
                jid, title = str(j.get("id") or ""), j.get("unifiedStandardTitle") or ""
                if not jid or not title or jid in seen:
                    continue
                seen.add(jid)
                locs = [text(x) for x in j.get("jobLocationShort") or [] if isinstance(x, str)]
                out.append(job(s, title, locs, f"https://{s['board']}/job/{j.get('unifiedUrlTitle') or 'job'}/{jid}-en_US"))
            if len(rows) < 10:
                break
            time.sleep(PAUSE)
    return out


def successfactors(s):
    """SAP SuccessFactors career sites (L3Harris, Skyworks, Celestica, Capgemini...). board = host. HTML search pages."""
    out, seen, blank, about, base = [], set(), True, "", f"https://{s['board']}/"
    for term in SEARCH_TERMS:
        start = 0
        for _ in range(SEARCH_PAGES + 1):
            h = get_html(f"{base}search/?q={_q(term)}&sortColumn=referencedate&sortDirection=desc&startrow={start}")
            rows = _linked_roles(h, base, _SF_ID)
            if not rows and not out:
                blank = blank and not _SF_NONE.search(h)
                about = about or _page_title(h)
            for jid, link, title, rest in rows:
                if jid in seen:
                    continue
                seen.add(jid)
                loc = re.search(r'class="jobLocation[^"]*"[^>]*>(.*?)</span>', rest, re.S)
                date = re.search(r'class="jobDate[^"]*"[^>]*>(.*?)</span>', rest, re.S)
                posted = ""
                if date:
                    try:
                        posted = datetime.datetime.strptime(text(date.group(1)), "%b %d, %Y").date().isoformat()
                    except ValueError:
                        pass
                where = [text(loc.group(1))] if loc else _places(_fragments(rest), s["company"])
                if not where:  # the link starts with the town: /job/New-York-Data-Intern-NY-10001/123/
                    slug = urllib.parse.unquote(link.split("/job/")[1].split("/")[0]).replace("-", " ")
                    where = _places([slug.split(re.split(r"\W", title)[0], 1)[0].strip()], s["company"])
                out.append(job(s, title, where, link, posted))
            start += len(rows)  # 20, 25, 35 or 100 a page: each site sets its own
            if not rows or max([int(n) for n in re.findall(r"startrow=(\d+)", h)], default=0) < start:
                break  # no link to a later page
            time.sleep(PAUSE)
    if not out and blank:
        try:
            if not re.search(r"just a moment|denied|captcha|attention", about, re.I):  # a refusal is taken as one
                return _sf_script(s)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                raise
            about += f"; its list answered HTTP {e.code}"
        except (ValueError, OSError) as e:
            about += f"; its list: {type(e).__name__}"
        # no roles and no "no results" wording either: not the search page this reads (every site, 17-24 Dec 2026)
        raise ValueError(f"no job list on the page: {about}")
    return out


_AV_ID = re.compile(r"/JobDetail/(?:[^?#]*/)?(\d+)/?(?:[?#]|$)|[?&]jobId=(\d+)", re.I)
_AV_NEXT = re.compile(r'href="([^"]*?/SearchJobs[^"]*?Offset=(\d+)[^"]*)"', re.I)
_AV_PAGES = 4  # most portals list 6 to 10 roles a page


def avature(s):
    """Avature career sites (Synopsys, Tesco, National Bank of Canada, Deloitte...). board = "host/portal path". HTML search pages.
    Each site lays its list out differently, so this relies only on the /JobDetail/ links and the text beside them."""
    out, seen, blank, about = [], set(), True, ""
    base = f"https://{s['board']}/SearchJobs/"
    host = urllib.parse.urlsplit(base).netloc
    for term in SEARCH_TERMS:
        url, offset = base + _q(term) + "/", 0
        for _ in range(_AV_PAGES):
            h = re.sub(r"<(script|style)\b.*?</\1>", " ", get_html(url), flags=re.S | re.I)
            if "searchjobs" in h.lower():
                blank = False
            about = about or _page_title(h)
            roles = _linked_roles(h, base, _AV_ID)
            for jid, link, title, rest in roles:
                if jid in seen:
                    continue
                seen.add(jid)
                frags = _fragments(rest)
                posted = re.search(r"posted\W*(?:on\W*)?(\d{1,2}-[a-z]{3}-\d{4})", " ".join(frags), re.I)
                if posted:
                    try:
                        posted = datetime.datetime.strptime(posted.group(1).title(), "%d-%b-%Y").date().isoformat()
                    except ValueError:
                        posted = ""
                link = link.split("#")[0] if "jobId=" in link else re.split(r"[?#]", link)[0]
                r = job(s, title, _places(frags, s["company"]), link, posted or "")
                if not r["locations"]:
                    r["_detail"] = ("avature", link)  # the list names no place (Synopsys, Booz Allen): the posting does
                out.append(r)
            later = [(int(n), u) for u, n in _AV_NEXT.findall(h) if int(n) > offset]
            if not roles or not later:
                break
            offset, url = min(later)
            url = urllib.parse.urljoin(base, html.unescape(url))
            if urllib.parse.urlsplit(url).netloc != host:
                break
            time.sleep(PAUSE)
        time.sleep(PAUSE)
    if not out and blank:
        raise ValueError(f"no job list on the page: {about}")
    return out


_ICIMS_LINK = re.compile(r'href="(https?://[^"]+?/jobs/(\d+)/[^"/?]+/job)[^"]*"', re.I)


def icims(s):
    """Classic iCIMS career sites (careers-xxx.icims.com: General Dynamics, SIG, Peraton...). board = host. HTML."""
    out, seen = [], set()
    for term in SEARCH_TERMS:
        for page in range(SEARCH_PAGES):
            h = get_html(f"https://{s['board']}/jobs/search?ss=1&searchKeyword={_q(term)}&in_iframe=1&pr={page}")
            links = list(_ICIMS_LINK.finditer(h))
            fresh = 0
            for n, m in enumerate(links):
                url, jid = m.group(1), m.group(2)
                if jid in seen:
                    continue
                seen.add(jid)
                fresh += 1
                chunk = h[m.end(): links[n + 1].start() if n + 1 < len(links) else m.end() + 3000]
                tm = re.search(r"<h3[^>]*>(.*?)</h3>", chunk, re.S) or re.search(r'title="\d+ - ([^"]+)"', h[m.start(): m.end() + 400])
                title = text(tm.group(1)) if tm else text(url.rsplit("/", 2)[-2].replace("-", " "))
                lm = re.search(r"\b(US|CA|UK|GB)-([A-Z]{2})?-?([A-Za-z .'-]{2,40})", text(chunk))
                locs = [lm.group(0)] if lm else []
                hints = ["iso:" + ("GB" if lm.group(1) == "UK" else lm.group(1))] if lm else []
                out.append(job(s, title, locs, url, hints=hints))
            if not fresh or len(links) < 20:
                break
            time.sleep(PAUSE)
    return out


# ---- big employers with their own careers sites (added 18 Dec 2026; endpoints their own search pages call) ----
BIG_COUNTRIES = {"amazon": ("USA", "GBR", "CAN"), "apple": ("united-states-USA", "united-kingdom-GBR", "canada-CANC"),
                 "google": ("United States", "United Kingdom", "Canada")}


def _text(url, body=None, headers=None):
    """GET (or POST JSON) and return the body as text."""
    h = {"User-Agent": UA, "Accept": "text/html,application/json"}
    h.update(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=TIMEOUT) as r:
        return r.read().decode("utf-8", "replace")


def amazon(s):
    """amazon.jobs search.json: newest first, one page of 100 per early-career word and country."""
    out, seen = [], set()
    for country in BIG_COUNTRIES["amazon"]:
        for term in ("intern", "graduate", str(season.YEAR), "university", "apprentice", "phd"):
            q = urllib.parse.urlencode({"base_query": term, "sort": "recent", "result_limit": 100, "offset": 0, "country[]": country})
            d = get(f"https://www.amazon.jobs/en/search.json?{q}")
            for j in d.get("jobs", []):
                if j.get("id") in seen:
                    continue
                seen.add(j.get("id"))
                posted = ""
                try:
                    posted = datetime.datetime.strptime(j.get("posted_date", ""), "%B %d, %Y").date().isoformat()
                except ValueError:
                    pass
                out.append(job(s, j.get("title", ""), [j.get("normalized_location") or j.get("location") or ""],
                               "https://www.amazon.jobs" + re.sub(r"^/[a-z]{2}(-[a-z]{2})?/", "/en/", j.get("job_path", "")), posted,
                               hints=[j.get("country_code", "")]))
            time.sleep(PAUSE)
    return out


def _apple_search(path):
    page = _text("https://jobs.apple.com" + path)
    m = re.search(r'window\.__staticRouterHydrationData\s*=\s*JSON\.parse\("(.*?)"\);', page, re.S)
    if not m:
        raise ValueError("Apple search page changed: no hydration data")
    d = json.loads(json.loads('"' + m.group(1) + '"'))
    return d["loaderData"]["search"]


def apple(s):
    """jobs.apple.com: every internship (team Students: Internships, newest first) plus graduate searches per country."""
    out, seen = [], set()
    queries = [f"/en-us/search?team=internships-STDNT-INTRN&sort=newest&page={p}" for p in range(1, 9)]
    queries += [f"/en-us/search?search={w}&sort=newest&location={c}" for c in BIG_COUNTRIES["apple"] for w in ("graduate", "new%20grad", "university")]
    team_done = False
    for path in queries:
        if team_done and "team=" in path:
            continue
        d = _apple_search(path)
        rows = d.get("searchResults") or []
        for j in rows:
            pid = j.get("positionId") or j.get("id")
            if pid in seen:
                continue
            seen.add(pid)
            locs = [", ".join(x for x in (l.get("city"), l.get("stateProvince"), l.get("countryName")) if x) for l in j.get("locations") or []]
            out.append(job(s, j.get("postingTitle", ""), locs,
                           f"https://jobs.apple.com/en-us/details/{pid}/{j.get('transformedPostingTitle', '')}", j.get("postDateInGMT", "")))
        if "team=" in path and len(rows) < 20:
            team_done = True  # last page of internships reached
        time.sleep(PAUSE)
    return out


def google(s):
    """Google Careers results pages (intern/apprentice and early-career levels, newest first), per country."""
    out, seen = [], set()
    for level in ("INTERN_AND_APPRENTICE", "EARLY"):
        for country in BIG_COUNTRIES["google"]:
            for page in range(1, 6):
                q = urllib.parse.urlencode({"target_level": level, "location": country, "sort_by": "date", "page": page})
                html_ = _text(f"https://www.google.com/about/careers/applications/jobs/results?{q}")
                i = html_.find("AF_initDataCallback({key: 'ds:1'")
                if i < 0:
                    raise ValueError("Google careers page changed: no ds:1 data")
                j0 = html_.index("data:", i) + 5
                d = json.loads(html_[j0:html_.index(", sideChannel:", j0)])
                rows = d[0] or []
                for e in rows:
                    if e[0] in seen:
                        continue
                    seen.add(e[0])
                    locs = [l[0] for l in (e[9] or []) if l]
                    out.append(job(s, e[1], locs, f"https://www.google.com/about/careers/applications/jobs/results/{e[0]}",
                                   hints=[l[5] for l in (e[9] or []) if l and len(l) > 5]))
                if len(rows) < 20:
                    break
                time.sleep(PAUSE)
    return out


def tiktok(s):
    """TikTok (lifeattiktok.com) job search API: every intern and graduate posting, filtered to the UK, US and Canada."""
    out, seen = [], set()
    for term in ("intern", "graduate", "new grad", str(season.YEAR)):
        for off in range(0, 3000, 100):
            body = {"recruitment_id_list": [], "job_category_id_list": [], "subject_id_list": [], "location_code_list": [],
                    "keyword": term, "limit": 100, "offset": off}
            d = json.loads(_text("https://api.lifeattiktok.com/api/v1/public/supplier/search/job/posts", body,
                                 {"website-path": "tiktok", "Accept": "application/json"})).get("data") or {}
            rows = d.get("job_post_list") or []
            for j in rows:
                if j.get("id") in seen:
                    continue
                seen.add(j.get("id"))
                names, c = [], j.get("city_info") or {}
                while c:
                    names.append(c.get("en_name") or "")
                    c = c.get("parent")
                if not set(names) & {"United States of America", "United Kingdom", "Canada"}:
                    continue
                out.append(job(s, j.get("title", ""), [", ".join(n for n in names if n)], f"https://lifeattiktok.com/search/{j.get('id')}"))
            if len(rows) < 100:
                break
            time.sleep(PAUSE)
    return out


def recruitee(s):
    """Recruitee careers sites (e.g. huaweicanada.recruitee.com): one public JSON list with descriptions."""
    d = get(f"https://{s['board']}.recruitee.com/api/offers/")
    out = []
    for j in d.get("offers", []):
        locs = [", ".join(x for x in [l.get("city"), l.get("state")] if x) for l in j.get("locations") or []] or [j.get("location", "")]
        out.append(job(s, j.get("title", ""), locs, j.get("careers_url", ""), j.get("published_at") or j.get("created_at"),
                       (j.get("description") or "") + "\n" + (j.get("requirements") or ""),
                       hints=["iso:" + j["country_code"]] if j.get("country_code") else ()))
    return out


def _one_page(s, url, base, role_id):
    """A small system whose whole list is one web page of links with the place beside each title."""
    h = re.sub(r"<(script|style)\b.*?</\1>", " ", get_html(url), flags=re.S | re.I)
    out, seen = [], set()
    for jid, link, title, rest in _linked_roles(h, base, role_id):
        if jid not in seen:
            seen.add(jid)
            frags = _fragments(rest)
            where = _places(frags, s["company"])[:4] or [f for f in frags if re.match(r"(fully )?remote\b", f, re.I)][:1]
            out.append(job(s, title, where, re.split(r"[?#]", link)[0]))
    return out


def jazzhr(s):
    """JazzHR (TechInsights, Evertz, Space Dynamics Laboratory...). board = the name before .applytojob.com."""
    return _one_page(s, f"https://{s['board']}.applytojob.com/apply", f"https://{s['board']}.applytojob.com/", re.compile(r"/apply/(\w{8,12})(?:/|$|\?)"))


def teamtailor(s):
    """Teamtailor (Hadean...). board = the name before .teamtailor.com."""
    return _one_page(s, f"https://{s['board']}.teamtailor.com/jobs", f"https://{s['board']}.teamtailor.com/", re.compile(r"/jobs/(\d{5,})(?:-|/|$|\?)"))


def jobvite(s):
    """Jobvite. board = the name after jobs.jobvite.com/. The main page cuts long categories short, so early-career words are searched too."""
    out, seen, base = [], set(), f"https://jobs.jobvite.com/{s['board']}/"
    for page in ("jobs", "search?q=intern&p=0", "search?q=graduate&p=0"):
        for r in _one_page(s, base + page, base, re.compile(rf"jobvite\.com/{re.escape(s['board'])}/job/(\w{{6,12}})", re.I)):
            if r["url"] not in seen:
                seen.add(r["url"])
                out.append(r)
        time.sleep(PAUSE)
    return out


def breezy(s):
    """Breezy HR (Beli...). board = the name before .breezy.hr."""
    d = get(f"https://{s['board']}.breezy.hr/json")
    out = []
    for j in d if isinstance(d, list) else []:
        where = [x for x in [j.get("location")] + list(j.get("locations") or []) if isinstance(x, dict)]
        names = [x.get("name") or ", ".join(filter(None, [x.get("city"), (x.get("state") or {}).get("name")])) for x in where]
        codes = ["iso:" + x["country"]["id"] for x in where if isinstance(x.get("country"), dict) and x["country"].get("id")]
        out.append(job(s, j.get("name", ""), list(dict.fromkeys(names)), j.get("url", ""), j.get("published_date"), hints=codes))
    return out


def pinpoint(s):
    """Pinpoint (Gentrack...). board = the name before .pinpointhq.com."""
    out = []
    for j in get(f"https://{s['board']}.pinpointhq.com/postings.json").get("data") or []:
        w = j.get("location") or {}
        out.append(job(s, j.get("title", ""), [", ".join(dict.fromkeys(filter(None, [w.get("city"), w.get("province"), w.get("name")])))], j.get("url", "")))
    return out


FETCH = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby, "smartrecruiters": smartrecruiters, "workable": workable, "workday": workday,
         "oracle": oracle, "jibe": jibe, "eightfold": eightfold, "bamboohr": bamboohr, "ukg": ukg, "rippling": rippling,
         "successfactors": successfactors, "avature": avature, "icims": icims, "amazon": amazon, "apple": apple, "google": google, "tiktok": tiktok, "recruitee": recruitee,
         "jazzhr": jazzhr, "teamtailor": teamtailor, "jobvite": jobvite, "breezy": breezy, "pinpoint": pinpoint}


def countries(locs, hints=()):
    return places.countries(locs, hints)


def detail(r):
    """Fetch the full posting where the list did not carry it: real locations, country and description."""
    kind, url = r["_detail"]
    if kind == "avature":
        frags = _fragments(get_html(url))
        named = [v for k, v in zip(frags, frags[1:]) if re.fullmatch(r"(job |primary |work )?(locations?|country|city)( name)?\W*", k, re.I)]
        r["locations"] = _places(named, r["company"]) or named[:3]
        return
    d = get(url)
    if kind == "workday":
        info = d.get("jobPostingInfo", {})
        locs = [info.get("location")] + list(info.get("additionalLocations") or [])
        r["locations"] = [l for l in locs if l] or r["locations"]
        r["hints"] = [(info.get("country") or {}).get("descriptor")] if info.get("country") else r["hints"]
        r["_desc"] = info.get("jobDescription") or ""
        if info.get("startDate"):
            r["posted"] = info["startDate"][:10]
    else:
        sec = (d.get("jobAd") or {}).get("sections") or {}
        r["_desc"] = "\n".join("<p>" + (v.get("text") or "") + "</p>" for v in sec.values() if isinstance(v, dict))


def finish(r, today):
    """Turn a kept posting into its stored form: requirement sentences, deadline, pay; drop the raw description."""
    desc = r.pop("_desc", "")
    r.pop("_detail", None)
    r["type"] = "Internship" if INTERN.search(r["title"]) else "New Grad"
    r["seen"] = today
    r["pay"] = r["pay"] or find_pay(text(desc))
    req, info = E.requirements(desc)
    r["quality"] = "full" if info["len"] >= 400 else "none"
    r["deadline"], r["rolling"] = E.find_deadline(req) if r["quality"] == "full" else ("", False)
    # Requirement sentences are kept where they matter for the shortlist: internships outside the US.
    keep_req = r["type"] == "Internship" and r["countries"] != ["US"] and r["quality"] == "full"
    r["req"] = req if keep_req else []
    r["hash"], r["lang"] = (info["hash"], info["lang"]) if r["quality"] == "full" else ("", "")
    return r


def run(seed):
    try:
        rows = FETCH[seed["ats"]](seed)
    except urllib.error.HTTPError as e:
        return seed, [], f"HTTP {e.code}"
    except Exception as e:  # network errors, bad JSON, changed shapes
        return seed, [], type(e).__name__
    today = datetime.date.today().isoformat()
    keep, seen = [], set()
    for r in rows:
        if not r["url"] or r["url"] in seen or not wanted(r["title"]):
            continue
        seen.add(r["url"])
        r["countries"] = countries(r["locations"], r["hints"])
        # The list view often lacks the real location ("3 Locations") and the description. Fetch the
        # posting itself when the place is unresolved or the role is outside the US.
        if r.get("_detail") and r["countries"] and r["countries"] != ["US"]:
            try:
                detail(r)
                r["countries"] = countries(r["locations"], r["hints"])
                time.sleep(PAUSE)
            except Exception:
                pass  # keep the summary row; its quality stays "none"
        if not r["countries"]:
            continue  # recognisably somewhere else
        keep.append(finish(r, today))
    return seed, keep, ""


def progress(n, total, kept, failed, start):
    """Draw a one-line progress bar. On a terminal it redraws in place; in logs it prints every 100 boards."""
    tty = sys.stderr.isatty()
    if not tty and n % 100 and n != total:
        return
    done = int(30 * n / total)
    left = (time.time() - start) / n * (total - n)
    eta = f"{int(left // 60)}m {int(left % 60):02d}s left" if n < total else "finished"
    line = f"[{'#' * done}{'.' * (30 - done)}] {n}/{total} boards | {kept} kept | {failed} failed | {eta}"
    sys.stderr.write(("\r" + line + "   ") if tty else (line + "\n"))
    sys.stderr.flush()


def carry_forward(previous, errors, today):
    """Rows from the last run for boards that failed this time, marked stale. Dropped after STALE_DAYS."""
    out = []
    limit = (datetime.date.fromisoformat(today) - datetime.timedelta(days=STALE_DAYS)).isoformat()
    for r in previous.get("jobs", []):
        if f"{r.get('ats')}:{r.get('board')}" in errors:
            since = r.get("stale") or r.get("seen") or previous.get("fetched_at", today)[:10]
            if since >= limit:
                r["stale"] = since
                out.append(r)
    return out


def main():
    args = sys.argv[1:]
    seeds = json.load(open(args[0]))
    out_path = args[1]
    limit = int(args[args.index("--limit") + 1]) if "--limit" in args else None
    previous = {}
    if "--previous" in args:
        try:
            previous = json.load(open(args[args.index("--previous") + 1]))
        except (OSError, ValueError):
            previous = {}
    if limit:
        seeds = seeds[:limit]
        out_path += ".partial"  # a test run never replaces the real results
    seeds = [s for s in seeds if s["ats"] in FETCH]
    jobs, errors = [], {}
    with cf.ThreadPoolExecutor(max_workers=6) as ex:
        start, total = time.time(), len(seeds)
        for n, (seed, rows, err) in enumerate(ex.map(run, seeds), 1):
            jobs += rows
            if err:
                errors[f"{seed['ats']}:{seed['board']}"] = err
            progress(n, total, len(jobs), len(errors), start)
    sys.stderr.write("\n")
    today = datetime.date.today().isoformat()
    kept_stale = carry_forward(previous, errors, today) if not limit else []
    jobs += kept_stale
    broken = bool(seeds) and len(errors) > len(seeds) * 0.5
    # Written beside the real file and moved into place only when the run is sound, so a failed run never replaces good data.
    tmp = out_path + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "version": CRAWL_VERSION, "boards": len(seeds),
                   "jobs": jobs, "errors": errors, "stale_rows": len(kept_stale)}, f, ensure_ascii=False, indent=0)
    if broken:
        os.remove(tmp)
        sys.exit(f"More than half the boards failed ({len(errors)} of {len(seeds)}); the previous results were left in place.")
    os.replace(tmp, out_path)
    print(f"boards {len(seeds)} | failed {len(errors)} | early-career roles kept {len(jobs)} | with pay {sum(1 for j in jobs if j['pay'])} | "
          f"postings read in full {sum(1 for j in jobs if j.get('quality') == 'full')} | location unknown {sum(1 for j in jobs if j['countries'] == ['??'])} | "
          f"carried forward from failed boards {len(kept_stale)}")
    if limit:
        print(f"Test run: written to {out_path}")


if __name__ == "__main__":
    main()
