#!/usr/bin/env python3
"""Company directory: every employer seen hiring early-career tech roles in the UK, US or Canada, with its careers site,
the hiring system behind it, whether the watcher reads that site directly, and whether Veer gets the site's own job alerts.

Also writes discovered.json: the career boards found in posting links that boards.json does not list yet. watch.py reads
it alongside boards.json, so a company that appears anywhere (a GitHub list, csjobs, an alert email, Discord) gets its own
careers site watched from the next pass on, instead of being seen only when a list copies its roles.

Sources (all read-only):
  - SimplifyJobs Summer internships + New-Grad listings.json (every posting since 2023, active or closed, with links)
  - the job feed (job-feed branch feed.json: every list, site row and alert in the last weeks)
  - the watcher's finds (watch-data new.json)
  - seeds.json (crawler boards), data/watch/boards.json, data/watch/wide_boards.json
  - data/companies/extra_boards.json (boards from public company catalogues: omkarcloud/workday-scraper tenants,
    bytebldr/jobscrap; countries unknown, so read on the slow cycle)
  - data/companies/alerts.json (career-site alerts Veer is signed up to; kept by hand from ALERT_REGISTRY.md)

Usage: python3 tools/companies.py [--state DIR] [--offline DIR]
  --state DIR    write companies.json, companies.csv and discovered.json there (default data/companies)
  --offline DIR  read the downloaded sources from DIR (simplify_intern.json, simplify_newgrad.json, feed.json, new.json)
"""
import collections
import csv
import json
import os
import re
import sys
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import places  # noqa: E402
from ats_boards import board_of as other_board_of  # noqa: E402

RAW = "https://raw.githubusercontent.com"
SOURCES = {
    "simplify_intern.json": f"{RAW}/SimplifyJobs/Summer2026-Internships/dev/.github/scripts/listings.json",
    "simplify_newgrad.json": f"{RAW}/SimplifyJobs/New-Grad-Positions/dev/.github/scripts/listings.json",
    "feed.json": f"{RAW}/vpt-dev/claude-jobs/job-feed/feed.json",
    "new.json": f"{RAW}/vpt-dev/claude-jobs/watch-data/new.json",
}
WANTED = ("UK", "US", "CA")
import datetime  # noqa: E402
# Companies with an early-career posting in the last 120 days are read on the fast cycle; the rest on the slow one.
RECENT = (datetime.date.today() - datetime.timedelta(days=120)).isoformat()
# Hiring systems watch.py can read, and whether the system offers job alerts by email on the company's own site.
# "account" = alerts need a sign-in on that site; "email" = an email address is enough (talent community / job alert form);
# "none" = the system has no candidate alerts, so the watcher is the only way to hear about new roles quickly.
ALERTS = {"workday": "account", "greenhouse": "none", "lever": "none", "ashby": "none", "smartrecruiters": "email",
          "workable": "email", "oracle": "email", "jibe": "email", "icims": "email", "eightfold": "account",
          "successfactors": "account", "bamboohr": "none", "rippling": "none", "ukg": "account", "recruitee": "none",
          "amazon": "account", "apple": "account", "tiktok": "account", "google": "account", "meta": "account", "tesla": "none",
          "avature": "account", "taleo": "account", "jobvite": "email", "phenom": "email", "dayforce": "account",
          "jazzhr": "none", "teamtailor": "email", "breezy": "none", "pinpoint": "none"}
READABLE = {"workday", "greenhouse", "lever", "ashby", "smartrecruiters", "workable", "oracle", "jibe", "icims", "eightfold",
            "successfactors", "bamboohr", "rippling", "amazon", "apple", "google", "tiktok", "recruitee", "jazzhr", "teamtailor", "jobvite", "breezy", "pinpoint"}
SUFFIX = re.compile(r"\b(inc|incorporated|ltd|limited|llc|llp|plc|corp|corporation|co|company|group|holdings|the|"
                    r"technologies|technology|labs?|canada|usa|us|uk|na|north america)\b")


def ckey(name):
    """A company's matching key: lower case, no punctuation or legal suffixes ("Royal Bank of Canada" stays distinct)."""
    s = re.sub(r"[^a-z0-9& ]", " ", (name or "").lower().replace("&", " and "))
    s = SUFFIX.sub(" ", s)
    return "".join(s.split()) or re.sub(r"\W", "", (name or "").lower())


ALIAS = {"royalbankof": "rbc", "rbcroyalbank": "rbc", "torontodominionbank": "td", "tdbank": "td", "tdsecurities": "td",
         "bankofmontreal": "bmo", "bmofinancial": "bmo", "canadianimperialbankofcommerce": "cibc", "scotiabank": "scotiabank",
         "bankofnovascotia": "scotiabank", "amazonwebservices": "amazon", "aws": "amazon", "metaplatforms": "meta",
         "facebook": "meta", "alphabet": "google", "googledeepmind": "google", "microsoftcorporation": "microsoft",
         "teslamotors": "tesla", "jpmorganchase": "jpmorgan", "jpmorganchaseandco": "jpmorgan", "jpmorganandco": "jpmorgan"}


def key(name):
    k = ckey(name)
    return ALIAS.get(k, k)


# Workday sites that never carry student roles (executive search, internal recall, staff of a university...).
WD_SKIP = re.compile(r"confidential|executive|recall|internal|employee|staff|faculty|academic|nurs|clinical|physician|retail|store|"
                     r"driver|warehouse|hourly|restaurant", re.I)


def board_of(url):
    """(ats, board) for a posting or careers link, in the form watch.py reads, else None."""
    u = (url or "").strip()
    p = urllib.parse.urlparse(u)
    h, path = p.netloc.lower().split(":")[0], p.path
    seg = [s for s in path.split("/") if s]
    m = re.match(r"^([a-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com$", h)
    if m and seg:
        lang = re.fullmatch(r"[a-z]{2}(-[a-z]{2})?", seg[0], re.I)
        site = (seg[1] if len(seg) > 1 else "") if lang else seg[0]
        if site and site.lower() not in ("job", "details", "wday", "login", "apply", "userhome") and not WD_SKIP.search(site):
            return "workday", f"{m.group(1)}.{m.group(2)}/{site}"
        return None
    if h in ("boards.greenhouse.io", "job-boards.greenhouse.io", "job-boards.eu.greenhouse.io", "boards.eu.greenhouse.io") and seg:
        if seg[0] == "embed":
            q = urllib.parse.parse_qs(p.query).get("for")
            return ("greenhouse", q[0].lower()) if q else None
        return "greenhouse", seg[0].lower()
    if h.endswith("greenhouse.io") and "for=" in p.query:
        return "greenhouse", urllib.parse.parse_qs(p.query)["for"][0].lower()
    if h in ("jobs.lever.co", "jobs.eu.lever.co") and seg:
        return "lever", seg[0].lower()
    if h == "jobs.ashbyhq.com" and seg:
        return "ashby", urllib.parse.unquote(seg[0])
    if h in ("jobs.smartrecruiters.com", "careers.smartrecruiters.com") and seg and seg[0] not in ("oneclick-ui", "sr-jobs"):
        return "smartrecruiters", seg[0]
    if h == "apply.workable.com" and seg and seg[0] not in ("api", "j"):
        return "workable", seg[0].lower()
    if h.endswith(".recruitee.com") and h.split(".")[0] not in ("www", "app", "api"):
        return "recruitee", h.split(".")[0]
    for end, ats in ((".applytojob.com", "jazzhr"), (".teamtailor.com", "teamtailor"), (".breezy.hr", "breezy"), (".pinpointhq.com", "pinpoint")):
        if h.endswith(end) and h[:-len(end)] not in ("www", "app", "api", "career", "careers"):
            return ats, h[:-len(end)]
    if h.endswith("amazon.jobs") or h.startswith("atoz.amazon"):
        return "amazon", "amazon"
    if h == "jobs.apple.com":
        return "apple", "apple"
    if h in ("www.google.com", "careers.google.com") and ("careers" in path or h.startswith("careers")):
        return "google", "google"
    if h in ("lifeattiktok.com", "careers.tiktok.com"):
        return "tiktok", "tiktok"
    if h in ("www.metacareers.com", "metacareers.com"):
        return "meta", "meta"
    if h in ("www.tesla.com", "tesla.com") and "careers" in path:
        return "tesla", "tesla"
    if h.endswith(".avature.net"):
        return "avature", h
    if h.endswith("taleo.net"):
        return "taleo", h
    if h == "jobs.jobvite.com" and seg:
        return "jobvite", seg[0].lower()
    if h == "jobs.dayforcehcm.com" and seg:
        return "dayforce", "/".join(seg[:2])
    try:
        return other_board_of(u)
    except Exception:
        return None


INDIRECT = re.compile(r"(^|\.)(go\.vansh\.nyc|csjobs\.ca|grind\.fyi|firstjobby\.com|dreamworkhq\.com|jobright\.ai|linkedin\.com|"
                      r"simplify\.jobs|indeed\.|glassdoor\.|ycombinator\.com|handshake|ziprecruiter|reed\.co\.uk|northern\.dev|"
                      r"careerpuck\.com|app\.dover\.io|builtin\.com|wellfound\.com|levels\.fyi|lnkd\.in)", re.I)


def careers_site(url):
    """The employer's own site for a posting link (scheme + host), unless the link goes through a job board."""
    p = urllib.parse.urlparse(url or "")
    if not p.netloc or INDIRECT.search(p.netloc):
        return ""
    return f"{p.scheme or 'https'}://{p.netloc.lower()}"


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def fetch(name, offline):
    if offline:
        return load_json(os.path.join(offline, name), None)
    try:
        req = urllib.request.Request(SOURCES[name], headers={"User-Agent": "claude-jobs companies"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:  # one source down must not stop the rest
        print(f"{name}: could not read ({e})", file=sys.stderr)
        return None


class Directory:
    def __init__(self):
        self.co = {}

    def get(self, name):
        k = key(name)
        if not k:
            return None
        c = self.co.get(k)
        if c is None:
            c = self.co[k] = {"names": collections.Counter(), "countries": collections.Counter(), "boards": collections.Counter(),
                              "sites": collections.Counter(), "sources": set(), "roles": 0, "roles_2027": 0, "last_seen": "", "tech_now": 0}
        c["names"][name.strip()] += 1
        return c

    def posting(self, name, title, url, locs, source, date="", count=True):
        c = self.get(name)
        if c is None:
            return
        for cc in places.countries(locs or [], hints=[url]):
            c["countries"][cc] += 1
        b = board_of(url)
        if b:
            c["boards"][b] += 1
        s = careers_site(url)
        if s:
            c["sites"][s] += 1
        c["sources"].add(source)
        if count:
            c["roles"] += 1
            if re.search(r"2027|2028", title or ""):
                c["roles_2027"] += 1
        if date and date > c["last_seen"]:
            c["last_seen"] = date

    def board(self, name, ats, board, source, countries=()):
        c = self.get(name)
        if c is None:
            return
        c["boards"][(ats, board)] += 3  # a board someone checked by hand outranks one guessed from a link
        for cc in countries:
            c["countries"][cc] += 1
        c["sources"].add(source)


def ts_date(v):
    try:
        import datetime
        return datetime.datetime.fromtimestamp(int(v), datetime.timezone.utc).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OverflowError, OSError):
        return str(v or "")[:10]


def build(offline=None, census=None):
    d = Directory()
    for name, label in (("simplify_intern.json", "simplify-intern"), ("simplify_newgrad.json", "simplify-newgrad")):
        for r in fetch(name, offline) or []:
            d.posting(r.get("company_name", ""), r.get("title", ""), r.get("url", ""), r.get("locations") or [], label,
                      ts_date(r.get("date_posted")))
    feed = fetch("feed.json", offline) or {}
    cols = feed.get("columns") or []
    if cols:
        ix = {c: i for i, c in enumerate(cols)}
        for r in feed.get("data", []):
            src = (r[ix["sources"]] or "feed").split(",")[0].strip()
            d.posting(r[ix["company"]], r[ix["role"]], r[ix["link"]], (r[ix["locations"]] or "").split(";") + (r[ix["countries"]] or "").split(","),
                      "feed:" + src, r[ix["first_seen"]] or "")
    for r in fetch("new.json", offline) or []:
        d.posting(r.get("company_name", ""), r.get("title", ""), r.get("url", ""), r.get("locations") or [], "watcher", r.get("posted", ""))
    for b in load_json(os.path.join(ROOT, "seeds.json"), []):
        d.board(b["company"], b["ats"], b["board"], "crawler", b.get("countries") or [])
    watched = {}
    for b in load_json(os.path.join(ROOT, "data", "watch", "boards.json"), []):
        d.board(b["company"], b["ats"], b["board"], "watch")
        watched[(b["ats"], b["board"].lower())] = "every 15-30 min"
    wide = {(b["ats"], b["board"].lower()) for b in load_json(os.path.join(ROOT, "data", "watch", "wide_boards.json"), [])}
    # The census (tools/census.py) read every known board, including the ones Common Crawl found: a company with at least
    # one tech or analyst role in the UK, US or Canada right now (any level) belongs on the list even if no list we read
    # has shown one of its roles yet.
    month = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()
    for v in (census or {}).values():
        cc = [c for c in WANTED if (v.get("tech_cc") or {}).get(c)]
        if not cc or (v.get("error") and v.get("last_tech", "") < month):
            continue
        c = d.get(v["company"])
        if c is None:
            continue
        d.board(v["company"], v["ats"], v["board"], "census", cc)
        c["tech_now"] += sum(v["tech_cc"].get(x, 0) for x in WANTED)
    alerts = load_json(os.path.join(ROOT, "data", "companies", "alerts.json"), {})
    alert_keys = {key(k): v for k, v in alerts.get("companies", {}).items()}
    return d, watched, wide, alert_keys


def main(argv):
    out_dir = argv[argv.index("--state") + 1] if "--state" in argv else os.path.join(ROOT, "data", "companies")
    offline = argv[argv.index("--offline") + 1] if "--offline" in argv else None
    os.makedirs(out_dir, exist_ok=True)
    census = load_json(os.path.join(out_dir, "census.json"), {}) if "--state" in argv else {}
    d, watched, wide, alert_keys = build(offline, census)
    rows, discovered = [], []
    have = set(watched) | wide
    for k, c in d.co.items():
        countries = [cc for cc in WANTED if c["countries"][cc]]
        if not countries:
            continue  # hiring only outside the UK, US and Canada (or nowhere we could place)
        name = c["names"].most_common(1)[0][0]
        ranked = c["boards"].most_common()
        # A board seen once while another is seen often is usually a list that put the wrong company on a link.
        boards = [b for b, n in ranked if n >= 2 or n * 4 >= ranked[0][1]]
        main_board = boards[0] if boards else None
        all_boards = []
        for ats, board in boards:
            bl = board.lower()
            if ats == "workday":
                bl = board.split("/")[0].lower() + "/" + board.split("/", 1)[1].lower()
            if bl in [x.lower() for _, x in all_boards]:
                continue
            all_boards.append((ats, board))
            if ats in READABLE and (ats, board.lower()) not in have and (c["roles"] or c["tech_now"]):
                have.add((ats, board.lower()))
                discovered.append({"company": name, "ats": ats, "board": board, "roles_seen": c["roles"], "countries": countries,
                                   "recent": c["last_seen"] >= RECENT})
        watch_state = "no board found"
        if any((a, b.lower()) in watched for a, b in all_boards):
            watch_state = "watched (15-30 min)"
        elif any((a, b.lower()) in wide for a, b in all_boards):
            watch_state = "watched (3 h)"
        elif any(a in READABLE for a, _ in all_boards):
            watch_state = "watched (added)"
        elif all_boards:
            watch_state = f"system not readable yet ({main_board[0]})"
        ats = main_board[0] if main_board else ""
        site = c["sites"].most_common(1)[0][0] if c["sites"] else ""
        alert = alert_keys.get(k)
        rows.append({
            "company": name, "countries": "/".join(countries), "roles_seen": c["roles"], "tech_roles_now": c["tech_now"], "roles_2027_28": c["roles_2027"],
            "last_seen": c["last_seen"], "careers_site": site, "ats": ats,
            "boards": "; ".join(f"{a}:{b}" for a, b in all_boards[:6]), "watch": watch_state,
            "site_alerts": ALERTS.get(ats, "unknown") if ats else "unknown",
            "veer_signed_up": alert or "no", "sources": ", ".join(sorted(c["sources"]))[:200],
        })
    rows.sort(key=lambda r: (-r["roles_2027_28"], -r["roles_seen"], -r["tech_roles_now"], r["company"].lower()))
    for b in load_json(os.path.join(ROOT, "data", "companies", "extra_boards.json"), []):
        if b["ats"] in READABLE and (b["ats"], b["board"].lower()) not in have:
            have.add((b["ats"], b["board"].lower()))
            discovered.append(dict(b, roles_seen=0, countries=[], recent=False))
    discovered.sort(key=lambda b: (not b["recent"], -b["roles_seen"]))
    with open(os.path.join(out_dir, "companies.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=0)
    with open(os.path.join(out_dir, "companies.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["company"])
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(out_dir, "discovered.json"), "w", encoding="utf-8") as f:
        f.write("[\n" + ",\n".join(json.dumps(b, ensure_ascii=False) for b in discovered) + "\n]\n")
    # Coverage: of the early-career roles seen in the last 30 days, how many are at companies whose own site is read.
    month = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()
    recent = [r for r in rows if r["last_seen"] >= month]
    gaps = [r for r in recent if not r["watch"].startswith("watched")]
    cover = {"built": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "companies": len(rows),
             "companies_hiring_last_30_days": len(recent), "of_those_watched_directly": len(recent) - len(gaps),
             "not_watched": [{"company": r["company"], "roles_seen": r["roles_seen"], "careers_site": r["careers_site"], "why": r["watch"]}
                             for r in sorted(gaps, key=lambda r: -r["roles_seen"])[:200]]}
    with open(os.path.join(out_dir, "coverage.json"), "w", encoding="utf-8") as f:
        json.dump(cover, f, ensure_ascii=False, indent=1)
    by = collections.Counter(r["watch"].split(" (")[0] for r in rows)
    print(json.dumps({"companies": len(rows), "discovered_boards": len(discovered),
                      "discovered_by_ats": collections.Counter(b["ats"] for b in discovered), "watch": by}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
