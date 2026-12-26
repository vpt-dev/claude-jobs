#!/usr/bin/env python3
"""Fast poller for the GitHub internship lists that most Discord job bots repost (SimplifyJobs, vanshb03, speedyapply),
plus the career-site watcher's finds (watch.py, list "ats-watch").

The site reads these lists once a day. This reads them as often as it is run, finds listings it has not seen before,
keeps the ones Veer would apply to and queues them straight into alert_queue.tsv, so new roles reach the apply loop
within the hour instead of the next morning.

Usage (from the repository root):
  python3 -m alerts.lists poll [--state DIR] [--applied FILE] [--raw DIR] [--site DIR]
  python3 -m alerts.lists replay [--dry-run] [--state DIR] [--applied FILE] [--site DIR]
      look again at leads once set aside as "already applied" at companies that have no application

The first run (no lists_seen.tsv yet) records every current listing as seen and only considers listings posted in the
last two days, so the backlog the daily site already covers is not queued again.

Rules applied (from PLAYBOOK.md and Veer's notes): internships only, this season (profile.json) or undated, no quant / senior / new
grad / PhD / non-tech; UK, Canada or the US only; in the US software engineering roles only and never "U.S.
Citizenship is Required"; a data/ML role only when the site has no software intern role at that company; one role per
company, never a company already applied to or queued.

State files (default /mnt/project-files/auto-apply):
  lists_seen.tsv   key, first_seen, source, company, title: every listing already looked at
  alert_leads.tsv  each kept or filtered new listing is recorded as a lead, source "list:<name>"
  alert_queue.tsv  queued roles, group "A", same format as the email feed
"""
import datetime
import hashlib
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import identity  # noqa: E402
import places  # noqa: E402
from alerts import feed  # noqa: E402

G = "https://raw.githubusercontent.com/"
JSON_LISTS = [
    ("simplify", "SimplifyJobs/Summer2027-Internships/dev/.github/scripts/listings.json"),
    ("vanshb03", "vanshb03/Summer2027-Internships/dev/.github/scripts/listings.json"),
    # YC startups' internships, written hourly by startups.py in GitHub Actions (listings under "listings").
    ("yc", "vpt-dev/claude-jobs/startups-data/yc.json"),
    # Roles first seen on the career sites whose job alerts are switched off (watch.py, every 30 minutes).
    ("ats-watch", "vpt-dev/claude-jobs/watch-data/new.json"),
    # Job posts in Veer's Discord server, read by his own bot every 15 minutes (discord_feed.py).
    ("discord", "vpt-dev/claude-jobs/discord-data/discord.json"),
    # Job posts in job/career subreddits and Reddit searches, every 15 minutes (reddit_feed.py).
    ("reddit", "vpt-dev/claude-jobs/reddit-data/reddit.json"),
    # New internships on InternDock (interndock.com), read hourly by interndock.py in GitHub Actions.
    ("interndock", "vpt-dev/claude-jobs/interndock-data/interndock.json"),
    # Internship searches on Indeed and LinkedIn (read-only), hourly by jobspy_feed.py in GitHub Actions.
    ("jobspy", "vpt-dev/claude-jobs/jobspy-data/jobspy.json"),
]
MD_LISTS = [
    ("speedy-swe-us", "speedyapply/2027-SWE-College-Jobs/main/README.md"),
    ("speedy-swe-intl", "speedyapply/2027-SWE-College-Jobs/main/INTERN_INTL.md"),
    ("speedy-ai-us", "speedyapply/2027-AI-College-Jobs/main/README.md"),
    ("speedy-ai-intl", "speedyapply/2027-AI-College-Jobs/main/INTERN_INTL.md"),
]
# Other auto-updated lists (added 18 Dec 2026). Their tables differ, so columns are found from each table's header row.
TABLE_LISTS = [
    ("zapply", "zapplyjobs/Internships-2027/main/README.md"),
    ("aprameyak", "aprameyak/2027-tech-jobs/main/README.md"),
    # Links go to jobseveryhour.com, not the employer, so its finds come out as "lookup" rows when indirect.
    ("simba", "Simba0315/tech-internships-2027/main/README.md"),
]
# "Internship Engine": US internships read from ~5,700 employer boards every 30 minutes (JSON published in its repo).
ENGINE = ("intern-engine", "zshah101/Automated-List-Of-Summer-2027-and-Fall-2026-Tech-Internships/main/docs/api/jobs.json")
# Frogg: Canadian tech internships and co-ops (SimplifyJobs plus Canadian employers' own Greenhouse/Lever/Workday
# boards), refreshed every 30 minutes. Added 18 Dec 2026 from Veer's Discord research.
FROGG = ("frogg", "seun-ipaye/frogg-canadian-internships/main/listings.json")
# Hacker News "Ask HN: Who is hiring?" (monthly). Only top-level posts naming interns or new grads are kept.
HN_SEARCH = "https://hn.algolia.com/api/v1/search_by_date?tags=story,author_whoishiring&query=%22who%20is%20hiring%22&hitsPerPage=3"
HN_ITEM = "https://hn.algolia.com/api/v1/items/"
HN_KEEP = re.compile(r"\bintern(s|ship|ships)?\b|new[ -]?grad|graduate program|co-?op\b", re.I)
# A list the poller has never read before only counts listings posted in the last week, not its whole backlog.
NEW_SOURCE_DAYS = 7
# More lists picked 18 Dec 2026 from the most-starred job-search/internship repos still updated in December.
# Markdown or HTML tables, read by table_listings(). The third field is the country assumed for a bare town name
# ("Greenwich", "London") on a one-country list. (zapply, aprameyak, simba and zshah101 are read above.)
WIDE_TABLES = [
    ("zapply-ml", "zapplyjobs/awesome-ml-internships-2027/main/README.md", ""),
    ("dereC4", "DereC4/internships-and-newgrad/main/README.md", ""),
    ("dreamwork", "dreamworkhq/Tech-Internships-2027/main/README.md", "United States"),
    ("theoxiong", "TheoXiong7/Summer-2027-SWE-Internships/main/README.md", "United States"),
    ("kevin2023", "kevin-2023-code/Summer-2027-Tech-Internships/main/README.md", ""),
    ("resumax", "resumax/tech-internships/main/README.md", ""),
    ("applyguy", "ApplyGuy/2027-Internships/main/README.md", "United States"),
    ("eu-lorenzo", "LorenzoLaCorte/european-tech-internships-2026/main/README.md", ""),
    ("eu-simonesiega", "simonesiega/european-tech-opportunities-2027/main/README.md", ""),
    ("workopia-uk", "workopia/UK-Graduate-Jobs/main/README.md", "United Kingdom"),
    ("workopia-us", "workopia/US-New-Grad-Internship-Jobs/main/README.md", "United States"),
    # Found by the daily source scout (scout.py), 18 Dec 2026. internatlas: ~13,700 rows incl. ~1,200 Canada and ~470 UK.
    ("internatlas", "sonak11/internatlas/main/README.md", ""),
    ("toronto-radar", "krishi-shah/Toronto-AI-ML-internship-radar/main/README.md", ""),
    ("notify-intl", "notify-careers/new-grad-2027-jobs-international/main/README.md", ""),
    ("notify-ds-us", "notify-careers/summer-2027-data-science-internships-us/main/README.md", "United States"),
    ("jobbie", "jobbie-bot/Summer-2027-Tech-Internships/main/README.md", ""),
    # Source scout, 19 Dec 2026.
    ("zapply-canada", "zapplyjobs/Canada-Internships-2027/main/README.md", "Canada"),
    ("zapply-canada-jobs", "zapplyjobs/Canada-Jobs-2027/main/README.md", "Canada"),
    ("searchtern", "KSaifStack/SearchTern-Listings/main/README.md", ""),
    ("cyber-2027", "HackedRico/2027-cyber-jobs/main/README.md", ""),
    ("dreamworkhq-open", "dreamworkhq/Open-Tech-Internships-2027/main/README.md", "United States"),
    ("quantscraper-ai", "quant-scraper/AI-ML-Internships-New-Grad-2027/main/README.md", ""),
    ("cavlero-europe", "cavlero/Tech-Internships-Europe/main/README.md", ""),
    # Jobright's daily lists (newest 100 each; links to jobright.ai, so rows are looked up). 21 Dec 2026.
    ("jobright-swe", "jobright-ai/2026-Software-Engineer-Internship/master/README.md", ""),
    ("jobright-eng", "jobright-ai/2026-Engineer-Internship/master/README.md", ""),
    ("jobright-data", "jobright-ai/2026-Data-Analysis-Internship/master/README.md", ""),
    ("jobright-ba", "jobright-ai/2026-Business-Analyst-Internship/master/README.md", ""),
    # InternScout per-field lists (newest 200 each). 24 Dec 2026.
    ("internscout-swe", "bpmcginley/internships-every-major/main/fields/software-engineering.md", ""),
    ("internscout-data", "bpmcginley/internships-every-major/main/fields/data-science.md", ""),
    ("internscout-ml", "bpmcginley/internships-every-major/main/fields/machine-learning-ai.md", ""),
    ("internscout-cyber", "bpmcginley/internships-every-major/main/fields/cybersecurity.md", ""),
]
# Lists written as "#### Company" headings with "- [Title](link)<br><sup>Location&emsp;age</sup>" bullets.
HEADING_LISTS = [
    ("phd-cookllm", "cookllm/AI-PhD-Internships-2027/main/README.md"),
]
# The lists' own pages, image links and side links: never the employer's posting when another link is in the row.
OWN_HOSTS = re.compile(r"(^|\.)(github\.com|githubusercontent\.com|imgur\.com|shields\.io|trueinterview\.io|resumax\.ai|applyguy\.ai|"
                       r"swejoblists\.com|jobseveryhour\.com|workopia\.io|dreamworkhq\.com|zapply\.[a-z]+)$", re.I)
COMPANY_COL = re.compile(r"^(company|employer|name)$", re.I)
TITLE_COL = re.compile(r"^(role|title|position|job|job title)$", re.I)
LOC_COL = re.compile(r"^location", re.I)
LINK_COL = re.compile(r"apply|link|application|listing|url", re.I)
AGE_COL = re.compile(r"^(posted|age|added|date|date added|date posted)$", re.I)
# Remote-anywhere job boards with RSS feeds (fetched from the site itself, not GitHub). Their roles are open worldwide,
# which includes the UK, so they count as remote UK roles. Only intern/graduate titles are kept (judge does the rest).
RSS_LISTS = [
    ("rwfa", "https://www.realworkfromanywhere.com/rss.xml"),
]
RSS_KEEP = re.compile(r"intern|graduate|placement|co-?op\b|student", re.I)
FIRST_RUN_DAYS = 2
YC_MAX_AGE = 183
WORKABLE = re.compile(r"^https?://([a-z0-9-]+\.)?workable\.com/", re.I)
TRACK = re.compile(r"^(utm_.*|ref|referrer|source|src|gh_src)$", re.I)
SWE = re.compile(r"software|\bswe\b|\bsde\b|developer|full[- ]?stack|back[- ]?end|front[- ]?end|mobile|\bios\b|android|"
                 r"platform engineer|infrastructure engineer|devops|site reliability|\bsre\b|cloud engineer|systems engineer", re.I)
DATA = re.compile(r"data|machine learning|\bml\b|\bai\b|analytics|artificial intelligence", re.I)


def today():
    return datetime.date.today().isoformat()


def clean_url(u):
    """The employer's link without the list's tracking tags (?utm_source=Simplify&ref=Simplify)."""
    p = urllib.parse.urlsplit((u or "").strip())
    q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True) if not TRACK.match(k)]
    return urllib.parse.urlunsplit(p._replace(query=urllib.parse.urlencode(q)))


def fetch(path, raw_dir=None):
    if raw_dir:
        local = os.path.join(raw_dir, path.replace("/", "_"))
        if os.path.exists(local):
            return open(local, encoding="utf-8").read()
    req = urllib.request.Request(path if path.startswith("https://") else G + path, headers={"User-Agent": "claude-jobs-lists"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return r.read().decode("utf-8")


def strip_md(s):
    s = re.sub(r"<[^>]+>", "", s)
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", s)
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)
    return re.sub(r"\s+", " ", s).replace("🆕", "").replace("🔥", "").strip(" *")


def first_url(s):
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", s)
    s = re.sub(r"<img\b[^>]*>", "", s)
    m = re.search(r'href="([^"]+)"', s) or re.search(r"\]\((https?://[^)\s]+)\)", s)
    return m.group(1) if m else ""


def listings(raw_dir=None, errors=None):
    """Every listing as a dict: key, src, company, title, locs, url, posted (ISO date or ""), terms, sponsor."""
    out = []
    for src, path in JSON_LISTS:
        try:
            data = json.loads(fetch(path, raw_dir))
            if isinstance(data, dict):
                data = data.get("listings", [])
        except Exception as e:  # one list failing never stops the others
            (errors if errors is not None else []).append(f"{src}: {e}")
            continue
        for x in data:
            if not x.get("active") or not x.get("is_visible", True):
                continue
            posted = ""
            try:
                posted = datetime.datetime.fromtimestamp(int(x.get("date_posted")), datetime.timezone.utc).date().isoformat()
            except Exception:
                posted = str(x.get("posted") or "")[:10]  # discord.json, reddit.json and yc.json carry an ISO date instead
            out.append(dict(key=f"{src}:{x.get('id') or x.get('url')}", src=src, company=x.get("company_name", "").strip(),
                            title=x.get("title", "").strip(), locs=x.get("locations") or [], url=clean_url(x.get("url", "")),
                            posted=posted, terms=[t for t in (x.get("terms") or []) if t and t != "N/A"],
                            sponsor=x.get("sponsorship", "")))
    for src, path in MD_LISTS:
        try:
            text = fetch(path, raw_dir)
        except Exception as e:
            (errors if errors is not None else []).append(f"{src}: {e}")
            continue
        for line in text.splitlines():
            if not line.startswith("|") or "---" in line[:8]:
                continue
            c = [p.strip() for p in line.strip().strip("|").split("|")]
            if len(c) < 5 or strip_md(c[0]) == "Company":
                continue
            url = first_url(c[4] if len(c) >= 6 else c[3])
            if not url:
                continue
            m = re.match(r"(\d+)\s*d", c[-1])
            posted = (datetime.date.today() - datetime.timedelta(days=int(m.group(1)))).isoformat() if m else ""
            locs = [p.strip() for p in re.split(r";|<br\s*/?>", c[2].replace("</br>", ";")) if strip_md(p)]
            out.append(dict(key=f"speedy:{clean_url(url)}", src=src, company=strip_md(c[0]), title=strip_md(c[1]),
                            locs=[strip_md(p) for p in locs], url=clean_url(url), posted=posted, terms=[], sponsor=""))
    return out + more_listings(raw_dir, errors)


def more_listings(raw_dir=None, errors=None):
    """The lists added 18 Dec 2026 (TABLE_LISTS, RSS_LISTS and the Internship Engine), also read by fallback/feed.py."""
    out = []
    for src, path in TABLE_LISTS:
        try:
            text = fetch(path, raw_dir)
        except Exception as e:
            (errors if errors is not None else []).append(f"{src}: {e}")
            continue
        out += table_rows(src, text)
    for src, path, hint in WIDE_TABLES:
        try:
            out += table_listings(src, fetch(path, raw_dir), hint)
        except Exception as e:
            (errors if errors is not None else []).append(f"{src}: {e}")
    for src, path in HEADING_LISTS:
        if raw_dir and not os.path.exists(os.path.join(raw_dir, path.replace("/", "_"))):
            continue  # tests: fixtures only
        try:
            out += heading_rows(src, fetch(path, raw_dir))
        except Exception as e:
            (errors if errors is not None else []).append(f"{src}: {e}")
    for src, url in RSS_LISTS:
        try:
            out += rss_rows(src, fetch(url, raw_dir))
        except Exception as e:
            (errors if errors is not None else []).append(f"{src}: {e}")
    try:
        data = json.loads(fetch(ENGINE[1], raw_dir))
        for x in data.get("jobs", []) if isinstance(data, dict) else []:
            if (x.get("program") or "Internship") != "Internship" or not x.get("url"):
                continue
            season = x.get("season") or ""
            out.append(dict(key=f"{ENGINE[0]}:{x.get('id') or x['url']}", src=ENGINE[0], company=(x.get("company") or "").strip(),
                            title=(x.get("title") or "").strip(), locs=[x.get("location") or ""], url=clean_url(x["url"]),
                            posted=str(x.get("posted_at") or x.get("first_seen_at") or "")[:10],
                            terms=[season] if season else [], sponsor=""))
    except Exception as e:
        (errors if errors is not None else []).append(f"{ENGINE[0]}: {e}")
    try:
        if not raw_dir or os.path.exists(os.path.join(raw_dir, FROGG[1].replace("/", "_"))):  # tests: fixtures only
            out += frogg_rows(json.loads(fetch(FROGG[1], raw_dir)))
    except Exception as e:
        (errors if errors is not None else []).append(f"{FROGG[0]}: {e}")
    try:
        out += hn_rows(raw_dir)
    except Exception as e:
        (errors if errors is not None else []).append(f"hn-hiring: {e}")
    return out


def heading_rows(src, text):
    """Rows of a list written as company headings followed by bulleted role links (HEADING_LISTS)."""
    out, co, seen = [], "", set()
    for line in text.splitlines():
        h = re.match(r"^#{2,5}\s+(.+?)\s*(<sub>.*)?$", line)
        if h:
            co = html.unescape(strip_md(h.group(1))).strip()
            continue
        m = re.match(r"^\s*[-*]\s+\[([^\]]+)\]\((https?://[^)\s]+)\)(.*)$", line)
        if not (m and co):
            continue
        url = clean_url(m.group(2))
        if url in seen or OWN_HOSTS.search(host_of(url)):
            continue
        seen.add(url)
        sup = re.search(r"<sup>(.*?)</sup>", m.group(3) or "")
        parts = [html.unescape(p).strip() for p in re.split(r"&emsp;|\u2003", sup.group(1))] if sup else []
        locs = [x.strip() for x in parts[0].split(";") if x.strip()] if parts else []
        age = next((p for p in parts[1:] if re.fullmatch(r"\d+[dhwm]", p)), "")
        out.append(dict(key=f"{src}:{url}", src=src, company=co, title=html.unescape(m.group(1)).strip(), locs=locs,
                        url=url, posted=_age(age) if age else "", terms=[], sponsor=""))
    return out


def frogg_rows(data):
    out = []
    for x in data if isinstance(data, list) else []:
        if x.get("status") != "open" or not x.get("link"):
            continue
        term = x.get("term") or ""
        out.append(dict(key=f"{FROGG[0]}:{x['link']}", src=FROGG[0], company=(x.get("company") or "").strip(),
                        title=(x.get("role") or "").strip(), locs=[x.get("location") or "Canada"], url=clean_url(x["link"]),
                        posted=str(x.get("date_posted") or x.get("date_found") or "")[:10],
                        terms=[term] if term and term not in ("-", "–") else [], sponsor=""))
    return out


def hn_post(text):
    """One "Who is hiring" comment -> (company, title, location, url), or None when it names no intern/new-grad role."""
    import html
    t = html.unescape(re.sub(r"<p>", "\n", text or ""))
    links = re.findall(r'href="([^"]+)"', t)
    t = re.sub(r"<[^>]+>", "", t)
    if not HN_KEEP.search(t):
        return None
    head = [p.strip() for p in t.split("\n")[0].split("|")]
    company = re.sub(r"\s*\(.*?\)\s*$", "", head[0])[:80]
    title = next((p for p in head[1:] if HN_KEEP.search(p)), "")
    if not title:
        m = re.search(r"[^.|\n]{0,60}\b(intern(ship)?s?|new[ -]?grads?)\b[^.|\n]{0,40}", t, re.I)
        title = (m.group(0).strip() if m else "Internship")[:120]
    loc = next((p for p in head[1:] if re.search(r"remote|onsite|hybrid|,|\b(NY|SF|NYC|London|Toronto|USA|UK|Canada)\b", p)), "")
    return company, title, loc, (links[0] if links else "")


def hn_rows(raw_dir=None):
    """Intern / new-grad posts in the latest Hacker News "Who is hiring?" thread."""
    if raw_dir:
        return []  # tests read fixtures through hn_post
    req = lambda u: json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "claude-jobs-lists"}), timeout=60).read())
    hit = next((h for h in req(HN_SEARCH).get("hits", []) if (h.get("title") or "").lower().startswith("ask hn: who is hiring")), None)
    if not hit:
        return []
    story = req(HN_ITEM + str(hit["objectID"]))
    out = []
    for c in story.get("children") or []:
        r = hn_post(c.get("text"))
        if not r or not r[0]:
            continue
        company, title, loc, url = r
        out.append(dict(key=f"hn:{c['id']}", src="hn-hiring", company=company, title=title, locs=[loc] if loc else [],
                        url=clean_url(url) if url else f"https://news.ycombinator.com/item?id={c['id']}",
                        posted=str(c.get("created_at") or "")[:10], terms=[], sponsor=""))
    return out


def rss_rows(src, text):
    """Items of an RSS feed whose title reads "Role at Company" (company also in <author>)."""
    import email.utils
    import html
    import xml.etree.ElementTree as ET
    out = []
    for it in ET.fromstring(text).iter("item"):
        t = html.unescape((it.findtext("title") or "").strip())
        company = html.unescape((it.findtext("author") or "").strip())
        title = t[: -len(" at " + company)] if company and t.endswith(" at " + company) else t.rsplit(" at ", 1)[0]
        url = (it.findtext("link") or "").strip()
        if not url or not RSS_KEEP.search(title):
            continue
        posted = ""
        try:
            posted = email.utils.parsedate_to_datetime(it.findtext("pubDate") or "").date().isoformat()
        except Exception:
            pass
        out.append(dict(key=f"{src}:{clean_url(url)}", src=src, company=company or t.rsplit(" at ", 1)[-1], title=title.strip(),
                        locs=["Remote, United Kingdom"], url=clean_url(url), posted=posted, terms=[], sponsor=""))
    return out


HEADS = {"company": "company", "role": "title", "position": "title", "title": "title", "location": "loc", "locations": "loc",
         "posted": "posted", "date added": "posted", "date posted": "posted", "age": "posted", "apply": "url",
         "application/link": "url", "link": "url", "actions": "url", "season / term": "term", "term": "term", "season": "term"}
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}


def md_date(s):
    """ISO date from '2026-12-18', 'Dec 18', '5d', '12h' or '12m'; '' when unknown."""
    s = strip_md(s).strip().lower()
    t = datetime.date.today()
    if s in ("today", "new", "just now"):
        return t.isoformat()
    if s == "yesterday":
        return (t - datetime.timedelta(days=1)).isoformat()
    if re.match(r"\d{4}-\d\d-\d\d", s):
        return s[:10]
    m = re.match(r"(\d+)\s*(mo|m|h|d|w)\b", s)
    if m:
        n, u = int(m.group(1)), m.group(2)
        days = {"m": 0, "h": 0, "d": n, "w": 7 * n, "mo": 30 * n}[u]
        return (t - datetime.timedelta(days=days)).isoformat()
    m = re.match(r"([a-z]{3})[a-z]*\.?\s+(\d{1,2})", s)
    if m and m.group(1) in MONTHS:
        d = datetime.date(t.year, MONTHS[m.group(1)], int(m.group(2)))
        if d > t + datetime.timedelta(days=1):
            d = d.replace(year=t.year - 1)
        return d.isoformat()
    return ""


def table_rows(src, text):
    """Rows of every markdown table whose header names Company and Role, with columns matched by header name.
    Tables under a "New Grad" heading are skipped (internships only)."""
    out, cols, section = [], None, ""
    for line in text.splitlines():
        if line.startswith("#"):
            section, cols = line.lower(), None
            continue
        if not line.startswith("|"):
            cols = None
            continue
        c = [p.strip() for p in line.strip().strip("|").split("|")]
        if re.match(r"^:?-{3,}", c[0]):
            continue
        names = [strip_md(x).lower() for x in c]
        if "company" in names:
            cols = {HEADS[n]: i for i, n in enumerate(names) if n in HEADS}
            continue
        if not cols or "new grad" in section or "company" not in cols or "title" not in cols:
            continue
        get = lambda k: c[cols[k]] if k in cols and cols[k] < len(c) else ""  # noqa: E731
        links = [u for u in re.findall(r'href="([^"]+)"|\]\((https?://[^)\s]+)\)', re.sub(r"!\[[^\]]*\]\([^)]*\)", "", get("url")))]
        links = [a or b for a, b in links]
        direct = [u for u in links if not (identity.is_indirect(u) or re.search(r"(^|\.)applyguy\.ai$", urllib.parse.urlsplit(u).netloc))]
        url = (direct or links or [first_url(get("title"))])[0]
        company = strip_md(get("company"))
        if not url or not company or company in ("↳", "⤷"):
            continue
        locs = [strip_md(p) for p in re.split(r";|<br\s*/?>|</br>", get("loc")) if strip_md(p)]
        term = strip_md(get("term"))
        term = term if re.search(r"20\d\d", term) else ""  # "Summer" with no year says nothing about the cycle
        out.append(dict(key=f"{src}:{clean_url(url)}", src=src, company=company, title=strip_md(get("title")), locs=locs,
                        url=clean_url(url), posted=md_date(get("posted")), terms=[term] if term else [], sponsor=""))
    return out


def _cells(line):
    """The cells of one table row, Markdown (| a | b |) or HTML (<tr><td>a</td>...), as raw strings; [] if not a row."""
    if "<td" in line or "<th" in line:
        return re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", line, re.S)
    t = line.strip()
    if not t.startswith("|"):
        return []
    # A "|" inside a link's text or a cell's HTML is rare; split on bars that are not escaped.
    return [c.strip() for c in re.split(r"(?<!\\)\|", t.strip("|"))]


def _urls(cell):
    cell = cell.replace("&amp;", "&")
    return re.findall(r'href="(https?://[^"]+)"', cell) + re.findall(r"\]\(<?(https?://[^)\s>]+)>?\)", cell)


def _age(s):
    s = strip_md(s).lower()
    d = datetime.date.today()
    m = re.match(r"(\d+)\s*(mo|d|w|h|m)", s)
    if m:
        n, u = int(m.group(1)), m.group(2)
        return (d - datetime.timedelta(days={"mo": 30 * n, "d": n, "w": 7 * n}.get(u, 0))).isoformat()
    if s.startswith("today") or s.startswith("just"):
        return d.isoformat()
    if s.startswith("yesterday"):
        return (d - datetime.timedelta(days=1)).isoformat()
    if re.match(r"\d{4}-\d\d-\d\d", s):
        return s[:10]
    for fmt in ("%b %d, %Y", "%b %d %Y", "%B %d, %Y", "%b %d", "%d %b"):
        try:
            x = datetime.datetime.strptime(s.title(), fmt).date()
        except ValueError:
            continue
        if x.year == 1900:  # "Dec 18": this year, or last year if that date is still to come
            x = x.replace(year=d.year)
            if x > d:
                x = x.replace(year=d.year - 1)
        return x.isoformat()
    return ""


def table_listings(src, text, hint=""):
    """Rows of every table in a list README whose header names a company and a role.

    The link is the employer's posting where the row has one; otherwise the list's own page for the role, which
    identity.is_indirect() marks so the apply step finds the employer's posting first.
    """
    out, cols, last_co, seen = [], None, "", set()
    rows = re.findall(r"<tr[^>]*>.*?</tr>", text, re.S) if "<table" in text else []
    lines = text.splitlines() + rows
    for line in lines:
        c = _cells(line)
        if not c:
            continue
        names = [strip_md(x).strip(" :") for x in c]
        if any(COMPANY_COL.match(n) for n in names) and any(TITLE_COL.match(n) for n in names):
            find = lambda rx: next((i for i, n in enumerate(names) if rx.match(n)), None)  # noqa: E731
            cols = dict(co=find(COMPANY_COL), ti=find(TITLE_COL), loc=find(LOC_COL), age=find(AGE_COL),
                        link=next((i for i, n in enumerate(names) if LINK_COL.search(n)), None))
            continue
        if cols is None or re.match(r"^:?-{2,}", names[0] or "-") or len(c) <= max(cols["co"], cols["ti"]):
            continue
        if any(re.match(r"^\s*(🔴|❌|🔒)?\s*closed\s*$", strip_md(x), re.I) for x in c):
            continue  # lists that keep closed roles with a status column (internatlas)
        co = html.unescape(strip_md(c[cols["co"]])).replace("🆕", "").strip()
        if co in ("↳", "", "-"):
            co = last_co
        last_co = co
        title = re.sub(r"\s*[🆕🔥🎓🛂🇺🇸🔒]+", "", html.unescape(strip_md(c[cols["ti"]])).replace("\\", "")).strip()
        if not co or not title or co.lower() in ("company", "name"):
            continue
        get = lambda k: c[cols[k]] if cols[k] is not None and cols[k] < len(c) else None  # noqa: E731
        order = ([cols["link"]] if get("link") is not None else []) + [cols["ti"], cols["co"]] + list(range(len(c)))
        urls = [u for i in order for u in _urls(c[i])]
        direct = [u for u in urls if not OWN_HOSTS.search(host_of(u))]
        url = clean_url((direct or urls or [""])[0])
        if not url or url in seen:
            continue
        locs = []
        if get("loc") is not None:
            raw = get("loc").replace("</br>", ";")
            locs = [strip_md(p) for p in re.split(r";|<br\s*/?>|\s{2,}", raw) if strip_md(p)]
            if hint:
                locs = [p if "," in p or "remote" in p.lower() else f"{re.sub(r' \\+\\d+$', '', p)}, {hint}" for p in locs]
        posted = _age(get("age")) if get("age") is not None else ""
        seen.add(url)
        out.append(dict(key=f"{src}:{url}", src=src, company=co, title=title, locs=locs, url=url, posted=posted,
                        terms=[], sponsor=""))
    return out


def host_of(u):
    return urllib.parse.urlsplit(u or "").netloc.lower()


def countries(locs):
    out = set()
    for loc in locs:
        codes, _ = places.classify(loc)
        out |= set(codes)
        if re.search(r"remote in usa|\bus\b.*remote|remote.*\bus\b", loc, re.I):
            out.add("US")
    return out


def judge(x, site_swe):
    """'' when Veer would apply, otherwise the reason not to. Also returns the countries that count."""
    why = feed.title_check(x["title"], x["company"])
    if why:
        return why, set()
    if x["terms"] and not feed.terms_ok(x["terms"]):
        return feed.season.NOT_NOW, set()
    # YC postings carry no term; one up for over six months is most likely from an earlier cycle.
    if x["src"] == "yc" and x["posted"] and x["posted"] < (datetime.date.today() - datetime.timedelta(days=YC_MAX_AGE)).isoformat():
        return "YC posting over six months old", set()
    where = countries(x["locs"]) & {"UK", "CA", "US"}
    if not where:
        return "not UK, Canada or US", set()
    swe = bool(SWE.search(x["title"]))
    if not (where & {"UK", "CA"}):
        if not swe:
            return "US role that is not software engineering", where
        if re.search(r"Citizenship is Required|citizen/visa only", x["sponsor"], re.I):
            return "US citizens only", where
    if not swe and DATA.search(x["title"]) and feed.norm(x["company"]) in site_swe:
        return "company has a software intern role", where
    if not swe and not DATA.search(x["title"]):
        return "not software or data", where
    if WORKABLE.search(x["url"]):
        return "Workable posting (handover: avoid Workable)", where
    if identity.no_read(x["url"]) or identity.is_indirect(x["url"]):
        return "", where  # kept, but the employer's own posting still has to be found
    return "", where


def site_swe_companies(site):
    try:
        jobs, _ = feed.load_site(site)
    except Exception:
        return set()
    return {feed.norm(r[0]) for r in jobs if r[4] == "Internship" and SWE.search(r[1])}


def load_seen(state):
    return {r[0] for r in feed.read_tsv(os.path.join(state, "lists_seen.tsv")) if r and r[0] != "key"}


def seen_sources(state):
    return {r[2] for r in feed.read_tsv(os.path.join(state, "lists_seen.tsv")) if len(r) > 2 and r[0] != "key"}


def poll(state, extra=None, raw_dir=None, site=None):
    errors = []
    all_rows = listings(raw_dir, errors)
    if not all_rows:
        return {"error": "no list could be read", "errors": errors}
    seen_path = os.path.join(state, "lists_seen.tsv")
    first_run = not os.path.exists(seen_path)
    seen = load_seen(state)
    cutoff = (datetime.date.today() - datetime.timedelta(days=FIRST_RUN_DAYS)).isoformat()
    fresh = [x for x in all_rows if x["key"] not in seen]
    # A listing can appear on several lists; the same employer link counts once.
    by_url, unique = set(), []
    for x in fresh:
        u = identity.key_of(x["url"]) or identity.nurl(x["url"])
        if u not in by_url:
            by_url.add(u)
            unique.append(x)
    # A list read for the first time (a new source) only adds its last week, not its whole backlog.
    known = seen_sources(state)
    new_cut = (datetime.date.today() - datetime.timedelta(days=NEW_SOURCE_DAYS)).isoformat()
    consider = [x for x in unique if (x["posted"] and x["posted"] >= cutoff) or
                (not first_run and (x["src"] in known or (x["posted"] and x["posted"] >= new_cut)))]
    site_swe = site_swe_companies(site or os.path.join(ROOT, "site"))
    # One application per company: a company with an application, or queued for one, takes no other role. A skip is
    # about one vacancy (wrong field, wrong dates, closed), so it only rules out that role, not the company's next
    # one; an attempt waiting on Veer holds the company's new roles behind it under their own status.
    done = feed.applied_companies(state, extra)
    blocked, us_only, tried = feed.log_blocks(state)
    leads = feed.load_leads(state)
    lead_keys = {l["key"] for l in leads}
    summary = {"first_run": first_run, "listings": len(all_rows), "new": len(fresh), "considered": len(consider),
               "queued": [], "lookup": [], "filtered": 0, "dup": 0, "errors": errors}
    keep, alts = {}, []
    for x in consider:
        why, where = judge(x, site_swe)
        key = feed.norm(x["company"]) + "|" + feed.ntitle(x["title"])
        status = f"filtered:{why}" if why else ""
        c = feed.norm(x["company"])
        if not why:
            if c in done:
                status = "dup:already applied"
            elif c in blocked:
                status = blocked[c]
            elif (c, feed.ntitle(x["title"])) in tried:
                status = "dup:this role was already looked at"
            elif c in us_only and not (where & {"UK", "CA"}):
                status = "filtered:the company asked for US work rights before"
        if status:
            summary["filtered" if status.startswith("filtered") else "dup"] += 1
            if key not in lead_keys and not why.startswith("not UK"):
                lead_keys.add(key)
                leads.append(dict(key=key, first_seen=today(), email_id="", source="list:" + x["src"], company=x["company"],
                                  title=x["title"], location="/".join(x["locs"]), board_id="", status=status,
                                  note=x["url"], updated=today()))
            continue
        x["where"] = where
        if c in keep and rank(x) <= rank(keep[c]):
            alts.append(x)
        else:
            if c in keep:
                alts.append(keep[c])
            keep[c] = x
    for c, x in keep.items():
        key = feed.norm(x["company"]) + "|" + feed.ntitle(x["title"])
        indirect = identity.no_read(x["url"]) or identity.is_indirect(x["url"])
        if not indirect:
            rid = hashlib.sha1(x["url"].encode()).hexdigest()[:12]
            note = f"from {x['src']} list, posted {x['posted'] or 'undated'}"
            feed.append_queue(state, ["A", rid, x["company"], x["title"], "/".join(x["locs"]), x["url"], note])
            done.add(c)
            summary["queued"].append(f"{x['company']}\t{x['title']}\t{'/'.join(x['locs'])}\t{x['url']}")
        else:
            summary["lookup"].append(f"{key}\t{x['company']}\t{x['title']}\t{x['url']}")
        if key not in lead_keys:
            lead_keys.add(key)
            leads.append(dict(key=key, first_seen=today(), email_id="", source="list:" + x["src"], company=x["company"],
                              title=x["title"], location="/".join(x["locs"]), board_id="",
                              status="lookup" if indirect else "queued", note=x["url"], updated=today()))
    # The company's other good roles are kept as leads, so one can be queued if the first falls through.
    for x in alts:
        key = feed.norm(x["company"]) + "|" + feed.ntitle(x["title"])
        if key not in lead_keys:
            lead_keys.add(key)
            leads.append(dict(key=key, first_seen=today(), email_id="", source="list:" + x["src"], company=x["company"],
                              title=x["title"], location="/".join(x["locs"]), board_id="",
                              status="alt:another role at this company was queued", note=x["url"], updated=today()))
    # Leads and the queue are written before the listings are recorded as seen, so a run that stops loses nothing.
    feed.save_leads(state, leads)
    with open(seen_path, "a", encoding="utf-8") as f:
        if first_run:
            f.write("key\tfirst_seen\tsource\tcompany\ttitle\n")
        for x in fresh:
            f.write("\t".join(str(v).replace("\t", " ") for v in (x["key"], today(), x["src"], x["company"], x["title"])) + "\n")
    return summary


def rank(x):
    return (feed.pref(x["title"], x.get("where") or ()), x["posted"] or "")


def replay(state, extra=None, site=None, dry=False):
    """Look again at leads once marked "dup:already applied" although the company has no application.

    Until Dec 2026 any company in the apply log counted as applied, so a company whose earlier role was skipped had
    its later roles set aside. Each such lead is judged again under today's rules: list leads that pass are queued
    (the best one per company) or printed for lookup, email leads go back to "new" for the next resolve step, and
    the rest take the status that is true of them now (wait:, filtered:, or still dup:)."""
    leads = feed.load_leads(state)
    done = feed.applied_companies(state, extra)
    blocked, us_only, tried = feed.log_blocks(state)
    site_swe = site_swe_companies(site or os.path.join(ROOT, "site"))
    summary = {"looked_at": 0, "queued": [], "lookup": [], "new": 0, "still_dup": 0, "wait": 0, "filtered": 0, "alt": 0}
    keep, alts = {}, []
    for l in leads:
        if l["status"] != "dup:already applied":
            continue
        summary["looked_at"] += 1
        c = feed.norm(l["company"])
        if c in done:
            summary["still_dup"] += 1
            continue
        if c in blocked:
            l.update(status=blocked[c], updated=today())
            summary["wait" if blocked[c].startswith("wait") else "still_dup"] += 1
            continue
        if (c, feed.ntitle(l["title"])) in tried:
            l.update(status="dup:this role was already looked at", updated=today())
            summary["still_dup"] += 1
            continue
        if not l["source"].startswith("list:"):
            l.update(status="new", updated=today())  # an email lead: the resolve step matches it to the site
            summary["new"] += 1
            continue
        x = dict(src=l["source"][5:], company=l["company"], title=l["title"], locs=[p for p in l["location"].split("/") if p],
                 url=l["note"], posted=l["first_seen"], terms=[], sponsor="", lead=l)
        why, where = judge(x, site_swe)
        if not why and c in us_only and not (where & {"UK", "CA"}):
            why = "the company asked for US work rights before"
        if why or not x["url"].startswith("http"):
            l.update(status=f"filtered:{why or 'no link kept'}", updated=today())
            summary["filtered"] += 1
            continue
        x["where"] = where
        if c in keep and rank(x) <= rank(keep[c]):
            alts.append(x)
        else:
            if c in keep:
                alts.append(keep[c])
            keep[c] = x
    for x in alts:
        x["lead"].update(status="alt:another role at this company was queued", updated=today())
        summary["alt"] += 1
    for c, x in keep.items():
        row = f"{x['company']}\t{x['title']}\t{'/'.join(x['locs'])}\t{x['url']}"
        if identity.no_read(x["url"]) or identity.is_indirect(x["url"]):
            x["lead"].update(status="lookup", updated=today())
            summary["lookup"].append(f"{x['lead']['key']}\t{row}")
        else:
            if not dry:
                rid = hashlib.sha1(x["url"].encode()).hexdigest()[:12]
                feed.append_queue(state, ["A", rid, x["company"], x["title"], "/".join(x["locs"]), x["url"],
                                          f"replayed {today()}: from {x['src']} list, first seen {x['posted']}, set aside while an earlier role there was skipped"])
            x["lead"].update(status="queued", updated=today())
            summary["queued"].append(row)
    if not dry:
        feed.save_leads(state, leads)
    return summary


def main(argv):
    args = list(argv)

    def opt(name, default=None):
        if name in args:
            i = args.index(name)
            v = args[i + 1]
            del args[i:i + 2]
            return v
        return default
    state = opt("--state", feed.STATE)
    extra = opt("--applied")
    raw = opt("--raw")
    site = opt("--site")
    if args and args[0] == "replay":
        s = replay(state, extra, site, dry="--dry-run" in args)
        print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in s.items()}))
        for r in s["queued"]:
            print("QUEUED\t" + r)
        for r in s["lookup"]:
            print("LOOKUP\t" + r)
        return 0
    if not args or args[0] != "poll":
        print(__doc__)
        return 1
    s = poll(state, extra, raw, site)
    print(json.dumps({k: v for k, v in s.items() if k not in ("queued", "lookup")}))
    for r in s.get("queued", []):
        print("QUEUED\t" + r)
    for r in s.get("lookup", []):
        print("LOOKUP\t" + r)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
