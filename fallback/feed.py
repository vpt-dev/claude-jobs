#!/usr/bin/env python3
"""The Job Feed: every role worth applying to, as one table a Google Sheet can pull in. Needs no Claude.

It joins three free sources, keeps what fallback/rules.json allows, marks the one role to apply to at each company,
and writes feed.json and feed.csv. GitHub Actions runs it every hour (.github/workflows/job-feed.yml) and publishes
the files on the `job-feed` branch; fallback/JobFeed.gs copies them into a "Job Feed" tab.

  1. site/data.js + site/elig.js  the claude-jobs board, rebuilt daily by crawl.yml (lists, employer boards, eligibility)
  2. SimplifyJobs and vanshb03     the two big GitHub intern lists, read live so new roles appear within the hour,
                                   plus zapplyjobs, aprameyak, Simba0315 and the Internship Engine (alerts/lists.py)
  3. watch-data branch new.json    career sites read every 30 minutes by watch.py
  4. startups-data branch yc.json  YC startups' job pages (Work at a Startup), read hourly by startups.py
  5. discord-data branch discord.json  job posts in Veer's Discord server, read every 15 minutes by his bot
  6. reddit-data branch reddit.json  job posts in job/career subreddits, read every 15 minutes (reddit_feed.py)
  (swelist republishes the SimplifyJobs list; Wellfound blocks automated reading, so its alert emails are read
  by JobFeed.gs instead.)

Usage: python3 -m fallback.feed [--site site] [--rules fallback/rules.json] [--state DIR] [--out DIR] [--offline]
`--state` holds seen.json (the day each role first appeared). `--offline` skips the live lists (for tests).
"""
import argparse
import csv
import datetime
import json
import os
import re
import sys
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import crawl  # noqa: E402
import identity  # noqa: E402
import places  # noqa: E402
import season  # noqa: E402
from alerts import feed as F  # noqa: E402

LIVE = [
    ("SimplifyJobs", "https://raw.githubusercontent.com/SimplifyJobs/Summer2027-Internships/dev/.github/scripts/listings.json"),
    ("vanshb03", "https://raw.githubusercontent.com/vanshb03/Summer2027-Internships/dev/.github/scripts/listings.json"),
]
COLUMNS = ["id", "pick", "new", "company", "role", "category", "type", "countries", "locations", "fit", "fit_note",
           "posted", "first_seen", "deadline", "big_name", "pay", "ats", "login", "link", "sources"]

SWE = re.compile(r"software|\bswe\b|\bsde\b|developer|full[- ]?stack|back[- ]?end|front[- ]?end|mobile|\bios\b|android|"
                 r"platform engineer|infrastructure engineer|devops|site reliability|\bsre\b|cloud engineer|systems engineer|"
                 r"programm|technology intern|\bit\b intern", re.I)
DATA = re.compile(r"data|machine learning|\bml\b|\bai\b|analytics|artificial intelligence|research scien|applied scien", re.I)
QUANT = re.compile(r"\bquant(?!um)|trader\b|trading|quantitative|\bstrats?\b|actuar", re.I)
NEWGRAD = re.compile(r"new grad|graduate|entry[- ]level|early career|junior|associate|full[- ]time|\b20(2[6-9]|3\d) start", re.I)
INTERN = F.ROLE
NOT_TECH = dict(F.BLOCK)["non-tech"]
SENIOR = dict(F.BLOCK)["senior"]
PHD = dict(F.BLOCK)["phd"]
OTHER_TERM = re.compile(r"(winter|fall|autumn|spring|summer)\W{0,3}(20\d\d)|(20\d\d)\W{0,3}(winter|fall|autumn|spring|summer)", re.I)
TRACK = re.compile(r"^(utm_.*|ref|referrer|source|src|gh_src)$", re.I)
FIT = {"M": "Match", "C": "Maybe", "U": "Unknown", "X": "Ruled out"}

# The employer system behind a link, and whether applying there means making an account first.
ATS = [
    ("Greenhouse", r"greenhouse\.io|gh_jid=", "no"), ("Lever", r"lever\.co", "no"), ("Ashby", r"ashbyhq\.com", "no"),
    ("Workable", r"workable\.com", "no"), ("SmartRecruiters", r"smartrecruiters\.com", "no"),
    ("Rippling", r"rippling\.com", "no"), ("BambooHR", r"bamboohr\.com", "no"), ("Teamtailor", r"teamtailor\.com", "no"),
    ("Recruitee", r"recruitee\.com", "no"), ("Pinpoint", r"pinpointhq\.com", "no"), ("Dover", r"dover\.com", "no"),
    ("Workday", r"myworkdayjobs\.com|workday\.com", "yes"), ("iCIMS", r"icims\.com", "yes"), ("Taleo", r"taleo\.net", "yes"),
    ("SuccessFactors", r"successfactors|sapsf|jobs\.sap\.com", "yes"), ("Oracle", r"oraclecloud\.com", "yes"),
    ("Avature", r"avature\.net", "maybe"), ("Eightfold", r"eightfold\.ai", "maybe"), ("Phenom", r"phenom", "maybe"),
    ("Jobvite", r"jobvite\.com", "no"), ("LinkedIn", r"linkedin\.com", "yes"), ("Indeed", r"indeed\.", "yes"),
    ("Handshake", r"joinhandshake\.com", "yes"),
]


def today():
    return datetime.date.today().isoformat()


def ats_of(url):
    h = (urllib.parse.urlparse(url or "").netloc + urllib.parse.urlparse(url or "").query).lower()
    for name, rx, login in ATS:
        if re.search(rx, h):
            return name, login
    return "Company site", "maybe"


def clean_url(u):
    p = urllib.parse.urlsplit((u or "").strip())
    q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True) if not TRACK.match(k)]
    return urllib.parse.urlunsplit(p._replace(query=urllib.parse.urlencode(q)))


def url_key(u):
    return identity.key_of(u) or identity.nurl(u)


def category(title, cat=""):
    if QUANT.search(title) or cat == "Quant":
        return "Quant"
    if SWE.search(title) and not re.search(r"data (engineer|scien|analy)|machine learning|\bml\b", title, re.I):
        return "Software"
    if DATA.search(title) or cat == "Data, AI & Stats":
        return "Data & AI"
    if cat == "Software":
        return "Software"
    f = crawl.field(title)
    return f if f in ("Hardware", "Product", "Analyst") else "Other"


def kind(title, typ=""):
    if typ in ("Internship", "New Grad"):
        return typ
    if INTERN.search(title):
        return "Internship"
    return "New Grad" if NEWGRAD.search(title) else ""


# ---------------- sources ----------------

def from_site(site):
    try:
        jobs, elig = F.load_site(site)
    except Exception as e:
        print("site data could not be read:", e)
        return []
    out = []
    for r in jobs:
        e = elig.get(r[18]) or []
        out.append(dict(company=r[0], title=r[1], locs=r[2], countries=r[3], type=r[4], cat=r[5], url=r[6], posted=r[7],
                        pay=r[8], tier=r[10], sponsor=r[11], srcs=list(r[12]), terms=r[17], id=r[18], seen=r[19],
                        deadline=(e[6] if len(e) > 6 else "") or r[20],
                        fit=e[0] if e else "U", fit_note=e[2] if len(e) > 2 else ""))
    return out


def from_live(errors):
    out = []
    for src, url in LIVE:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "claude-jobs-feed"})
            with urllib.request.urlopen(req, timeout=90) as r:
                data = json.loads(r.read().decode("utf-8"))
        except Exception as e:
            errors.append(f"{src}: {e}")
            continue
        for x in data:
            if not x.get("active") or not x.get("is_visible", True):
                continue
            posted = ""
            try:
                posted = datetime.datetime.fromtimestamp(int(x.get("date_posted")), datetime.timezone.utc).date().isoformat()
            except Exception:
                pass
            locs = x.get("locations") or []
            sp = x.get("sponsorship", "") or ""
            out.append(dict(company=(x.get("company_name") or "").strip(), title=(x.get("title") or "").strip(), locs=locs,
                            countries=places.countries(locs), type="", cat="", url=clean_url(x.get("url", "")), posted=posted,
                            pay="", tier="", sponsor="Citizens only" if "Citizenship" in sp else "", srcs=[src],
                            terms=[t for t in (x.get("terms") or []) if t and t != "N/A"], id="", seen="", deadline="",
                            fit="U", fit_note="Not read yet: new on " + src + "."))
    # Smaller auto-updated lists (zapplyjobs, aprameyak, Simba0315, the Internship Engine), read by the list poller's code.
    from alerts import lists as L
    for x in L.more_listings(errors=errors):
        out.append(dict(company=x["company"], title=x["title"], locs=x["locs"], countries=places.countries(x["locs"]), type="",
                        cat="", url=x["url"], posted=x["posted"], pay="", tier="", sponsor="", srcs=[x["src"]], terms=x["terms"],
                        id="", seen="", deadline="", fit="U", fit_note="Not read yet: new on " + x["src"] + "."))
    return out


def from_watch(path, label="career site"):
    """Roles found by watch.py or startups.py: a list (or {"listings": [...]}) in the SimplifyJobs listings.json shape."""
    try:
        data = json.load(open(path, encoding="utf-8"))
    except Exception:
        return []
    if isinstance(data, dict):
        data = data.get("listings") or data.get("roles") or data.get("jobs") or []
    out = []
    for x in data if isinstance(data, list) else []:
        if not isinstance(x, dict) or not x.get("url") or x.get("active") is False:
            continue
        locs = x.get("locations") or x.get("locs") or ([x["location"]] if x.get("location") else [])
        if isinstance(locs, str):
            locs = [locs]
        sp = str(x.get("sponsorship") or "")
        out.append(dict(company=x.get("company_name") or x.get("company") or "", title=x.get("title", ""), locs=locs,
                        countries=places.countries(locs), type="", cat="", url=clean_url(x["url"]),
                        posted=str(x.get("posted") or x.get("first_seen") or "")[:10], pay="", tier="",
                        sponsor="Citizens only" if re.search(r"citizen", sp, re.I) else "", srcs=[label],
                        terms=[t for t in (x.get("terms") or []) if t and t != "N/A"], id="", seen="", deadline="", fit="U",
                        fit_note=f"Not read yet: found on {label}."))
    return out


# ---------------- rules ----------------

def shown(x, show):
    """Whether a role that fails the apply rules is still listed (rules.json "show": every technical role, Dec 2026).
    Such rows never get the ★ pick; their "fit_note" starts with why they are not an apply pick."""
    if not show or x["type"] not in show.get("types", []):
        return False
    if F.AGENCIES.search(x["company"] or "") or SENIOR.search(x["title"]) or NOT_TECH.search(x["title"]):
        return False
    if x["category"] not in show.get("categories", []):
        return False
    where = [c for c in x["countries"] if c in show.get("countries", []) or c == "??"]
    if not where:
        return False
    x["countries"] = where
    return not (show.get("drop_ruled_out") and x["fit"] == "X")


def judge(x, rules):
    """The reason this role is left out, or '' to keep it."""
    t = x["title"]
    x["type"] = kind(t, x["type"])
    x["category"] = category(t, x["cat"])
    if x["type"] not in rules["types"]:
        return "type"
    if F.AGENCIES.search(x["company"] or ""):
        return "agency"
    if SENIOR.search(t) or PHD.search(t) or NOT_TECH.search(t):
        return "senior, PhD or non-tech"
    if x["category"] not in rules["categories"]:
        return "category"
    where = [c for c in x["countries"] if c in rules["countries"] or c == "??"]
    if not where:
        return "country"
    x["countries"] = where
    m = OTHER_TERM.search(t)
    if x["type"] == "Internship" and m and not any(ok.lower() in (m.group(1) or m.group(4) or "").lower() + " " + (m.group(2) or m.group(3) or "")
                                                 for ok in rules["terms_ok"]):
        return "term"
    if x["type"] == "Internship" and x["terms"]:
        if not any(any(ok.lower() in term.lower() for ok in rules["terms_ok"]) for term in x["terms"]):
            return "term"
    elif x["type"] == "Internship" and not rules.get("undated_ok", True):
        return "term"
    us_only = not set(where) & {"UK", "CA"}
    if us_only and rules.get("us_software_only") and x["category"] != "Software":
        return "US non-software"
    if us_only and not rules.get("us_citizens_only_ok") and x["sponsor"] == "Citizens only":
        return "US citizens only"
    if rules.get("drop_ruled_out") and x["fit"] == "X":
        return "ruled out"
    return ""


def score(x):
    """Higher is better, for choosing one role per company."""
    return (F.pref(x["title"], x["countries"]), {"M": 3, "C": 2, "U": 1}.get(x["fit"], 0), x["posted"] or x["first_seen"])


def build(site, rules, seen, live=True, extra=(), errors=None):
    errors = errors if errors is not None else []
    first_run = not seen
    rows, by_url = [], {}
    sources = [from_site(site)] + ([from_live(errors)] if live else []) + [from_watch(p, lab) for p, lab in extra]
    for src in sources:
        for x in src:
            if not x["url"] or not x["company"] or not x["title"]:
                continue
            k = url_key(x["url"])
            if k in by_url:  # the board already has it: just note the extra source
                have = by_url[k]
                have["srcs"] = sorted(set(have["srcs"]) | set(x["srcs"]))
                continue
            why = judge(x, rules)
            if why and not shown(x, rules.get("show")):
                by_url[k] = x  # remembered so a duplicate from another list is not judged again
                x["dropped"] = True
                continue
            x["not_pick"] = why
            x["id"] = x["id"] or identity.job_id(k)
            by_url[k] = x
            rows.append(x)
    # The same role on two lists under different links: one company + title + country counts once.
    uniq, kept = set(), []
    for x in sorted(rows, key=lambda x: bool(x.get("not_pick"))):  # an apply-rule copy wins over a listed-only one
        k = (F.norm(x["company"]), F.ntitle(x["title"]), ",".join(sorted(x["countries"])))
        if k not in uniq:
            uniq.add(k)
            kept.append(x)
    t = today()
    cutoff = (datetime.date.today() - datetime.timedelta(days=rules.get("keep_days", 120))).isoformat()
    for x in kept:
        # On the very first run a list's own posting date stands in, so the whole backlog is not marked new.
        x["first_seen"] = seen.get(x["id"]) or x["seen"] or (min(x["posted"], t) if first_run and x["posted"] else t)
        seen[x["id"]] = x["first_seen"]
    kept = [x for x in kept if max(x["posted"] or "", x["first_seen"]) >= cutoff]
    # One application per company: Software first; data only where the company has no software role.
    best = {}
    for x in kept:
        c = F.norm(x["company"])
        if x.get("not_pick"):
            continue  # listed for information only: outside the apply rules
        if c and (c not in best or score(x) > score(best[c])):
            best[c] = x
    recent = (datetime.date.today() - datetime.timedelta(days=2)).isoformat()
    out = []
    for x in kept:
        ats, login = ats_of(x["url"])
        out.append(dict(id=x["id"], pick="★" if best.get(F.norm(x["company"])) is x else "", new="NEW" if x["first_seen"] >= recent else "",
                        company=x["company"], role=x["title"], category=x["category"], type=x["type"],
                        countries=", ".join(x["countries"]), locations="; ".join(x["locs"][:4]) + (" …" if len(x["locs"]) > 4 else ""),
                        fit=FIT.get(x["fit"], "Unknown"),
                        fit_note=((f"Not an apply pick ({x['not_pick']}). " if x.get("not_pick") else "") + (x["fit_note"] or ""))[:200], posted=x["posted"] or "",
                        first_seen=x["first_seen"], deadline=x["deadline"] or "", big_name=x["tier"] or "", pay=x["pay"] or "",
                        ats=ats, login=login, link=x["url"], sources=", ".join(x["srcs"][:4])))
    out.sort(key=lambda r: (r["pick"] != "★", -int(r["first_seen"].replace("-", "")), r["company"].lower()))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default=os.path.join(ROOT, "site"))
    ap.add_argument("--rules", default=os.path.join(ROOT, "fallback", "rules.json"))
    ap.add_argument("--state", default=os.path.join(ROOT, "..", "work", "feed"))
    ap.add_argument("--out", default=os.path.join(ROOT, "..", "work", "feed"))
    ap.add_argument("--watch", action="append", default=[], help="career-site finds (watch.py new.json); repeatable")
    ap.add_argument("--yc", action="append", default=[], help="YC startup roles (startups.py yc.json); repeatable")
    ap.add_argument("--discord", action="append", default=[], help="Discord posts (discord_feed.py discord.json); repeatable")
    ap.add_argument("--reddit", action="append", default=[], help="Reddit posts (reddit_feed.py reddit.json); repeatable")
    ap.add_argument("--jobspy", action="append", default=[], help="Indeed/LinkedIn finds (jobspy_feed.py jobspy.json)")
    ap.add_argument("--offline", action="store_true")
    a = ap.parse_args(argv)
    rules = json.load(open(a.rules))
    rules["terms_ok"] = season.fill(rules["terms_ok"])
    os.makedirs(a.state, exist_ok=True)
    os.makedirs(a.out, exist_ok=True)
    sp = os.path.join(a.state, "seen.json")
    seen = json.load(open(sp)) if os.path.exists(sp) else {}
    errors = []
    extra = [(p, "career site") for p in a.watch if os.path.exists(p)] + [(p, "YC") for p in a.yc if os.path.exists(p)] + \
        [(p, "Discord") for p in a.discord if os.path.exists(p)] + [(p, "Indeed/LinkedIn") for p in a.jobspy if os.path.exists(p)] + \
        [(p, "Reddit") for p in a.reddit if os.path.exists(p)]
    rows = build(a.site, rules, seen, live=not a.offline, extra=extra, errors=errors)
    if len(rows) < 20:
        print(f"Only {len(rows)} roles: refusing to publish a feed this thin.", errors)
        return 1
    keep = {r["id"] for r in rows}
    old = (datetime.date.today() - datetime.timedelta(days=200)).isoformat()
    seen = {k: v for k, v in seen.items() if k in keep or v >= old}
    json.dump(seen, open(sp, "w"), separators=(",", ":"), sort_keys=True)
    meta = {"generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "rows": len(rows),
            "picks": sum(1 for r in rows if r["pick"]), "errors": errors, "columns": COLUMNS}
    json.dump(dict(meta, data=[[r[c] for c in COLUMNS] for r in rows]),
              open(os.path.join(a.out, "feed.json"), "w"), ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(a.out, "feed.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        for r in rows:
            w.writerow([re.sub(r"^[=+@\-]", "'", str(r[c])) for c in COLUMNS])
    print(json.dumps({k: v for k, v in meta.items() if k != "columns"}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
