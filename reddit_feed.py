#!/usr/bin/env python3
"""Job posts from Reddit: the newest posts in job and career subreddits plus Reddit-wide searches, read every
15 minutes by .github/workflows/reddit.yml.

Most of these subreddits are discussion, so a post is kept only when it offers a job:
  * it links an employer's posting (an applicant-tracking system such as Greenhouse, Lever, Ashby, Workday, or a
    careers/jobs page), or it is tagged [Hiring]; and
  * it names an early-career role (intern, co-op, placement, new grad, graduate scheme, ...) in a technical field.
Posts asking for jobs ([For Hire], resume reviews, "chance me") are dropped. One listing per employer link; a
[Hiring] post with no link becomes one listing pointing at the Reddit post (the list poller treats reddit.com as an
indirect link, so such a lead is looked up rather than applied to blindly). Monthly "who's hiring" threads are read
comment by comment.

Output: reddit.json on the reddit-data branch, in the SimplifyJobs listings.json shape (like discord.json), so
fallback/feed.py (the Job Feed sheet) and alerts/lists.py (the apply queue, Veer's rules) read it like the others.

How Reddit is reached, best first:
  1. Reddit's API with an app-only token, when the repository secrets REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET exist.
  2. Reddit's public JSON pages.
  3. Reddit's public RSS feeds (no comments).
Reddit refuses some cloud addresses; the first way that answers is used, and status.via records which one.

Needs an approved Reddit app: Reddit refused every unauthenticated read in tests on 18 Dec 2026 (GitHub runners and
Veer's home Mac alike). Ask Reddit for Data API access, then add REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET as repository
secrets; the workflow starts reading on its next quarter hour.

Usage: python3 reddit_feed.py --out reddit.json [--sources reddit_sources.json]
       python3 reddit_feed.py --parse posts.json   (judge saved posts, for tests)
"""
import argparse
import base64
import datetime
import html
import html.parser
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.abspath(__file__))
UA = "linux:claude-jobs-reader:v1.0 (personal job feed; github.com/vpt-dev/claude-jobs)"
GROUP = 25             # subreddits per request (r/a+b+c/new): ~10 requests read all of them
PAUSE = 10             # seconds between requests: unauthenticated Reddit allows about 10 a minute; this stays at 6
SEARCH_EVERY = 3300    # Reddit-wide searches cover a week, so once an hour is enough
BACKOFF = 3600         # after any 429, no request at all for an hour (Veer's home connection must never get blocked)
KEEP_DAYS = 60
THREAD_EVERY = 3600    # re-read a "who's hiring" thread's comments at most hourly

URL = re.compile(r"https?://[^\s<>()\[\]\"'|*]+")
ATS = re.compile(r"greenhouse\.io|lever\.co|ashbyhq\.com|myworkdayjobs\.com|myworkdaysite\.com|workable\.com|smartrecruiters\.com|"
                 r"icims\.com|jobvite\.com|bamboohr\.com|rippling\.com|oraclecloud\.com|successfactors\.|eightfold\.ai|avature\.net|"
                 r"taleo\.net|recruitee\.com|teamtailor\.com|breezy\.hr|jazzhr\.com|applytojob\.com|personio\.|pinpointhq\.com|"
                 r"wellfound\.com|angel\.co|ycombinator\.com/companies/[^/]+/jobs|workatastartup\.com|dover\.com|gem\.com|"
                 r"jobs\.[a-z0-9-]+\.[a-z.]+|careers\.[a-z0-9-]+\.[a-z.]+|linkedin\.com/jobs|indeed\.[a-z.]+/viewjob|"
                 r"brightnetwork\.co\.uk|gradcracker\.com|joinhandshake\.com|uber\.com/global/en/careers", re.I)
JOB_PATH = re.compile(r"/(careers?|jobs?|join-[\w-]+|positions?|job-openings|join-?us|opportunities|positions|openings|vacanc(y|ies)|students|"
                      r"early-?careers?|university|internships?|graduates?|apply)(/|$|\?|-)", re.I)
NOT_JOB = re.compile(r"(^|\.)(reddit\.com|redd\.it|imgur\.com|youtube\.com|youtu\.be|discord\.(gg|com)|twitter\.com|x\.com|"
                     r"github\.com|leetcode\.com|levels\.fyi|glassdoor\.[a-z.]+|teamblind\.com|wikipedia\.org|medium\.com|"
                     r"docs\.google\.com|forms\.gle|preview\.redd\.it|i\.redd\.it|v\.redd\.it)$", re.I)
HIRE_TAG = re.compile(r"\[\s*hiring\s*\]|\(\s*hiring\s*\)|^\s*hiring\s*[:\-|]|\bwe(?:'re| are) hiring\b|\bnow hiring\b|"
                      r"\bis hiring\b|\bapplications? (?:are )?(?:now )?open\b|\bopen roles?\b", re.I)
SEEKING = re.compile(r"\[\s*(for hire|seeking|resume|chance|question|discussion|meta|offer|rant|vent)\b|\bfor hire\b|"
                     r"resume review|review my resume|rate my|chance me|^\s*(how|should|is it|am i|any(one)? )\b|\bwhich offer\b|"
                     r"\bvs\.?\b.*\boffer|ghosted|rejected|\bdid any(one|body)\b|\bhas any(one|body)\b|\bheard back\b", re.I)
ROLE = re.compile(r"\bintern(ship)?s?\b|\bco-?op\b|\bplacements?\b|year in industry|industrial (placement|year)|\bnew[- ]?grads?\b|"
                  r"\bgraduate (scheme|programme|program|role|position|engineer|analyst|developer)|\bgrad (scheme|role|program)|"
                  r"early[- ]career|\bapprentice(ship)?\b|\bentry[- ]level\b|\bjunior\b|summer 20\d\d|\bstudents?\b|\bPhD\b|"
                  r"\bresidency\b|\bfellowship\b", re.I)
TECH = re.compile(r"software|engineer|developer|\bdev\b|programm|\bdata\b|machine learning|\bml\b|\bai\b|\bquant|analyst|"
                  r"research|scientist|\bswe\b|\bsde\b|back[- ]?end|front[- ]?end|full[- ]?stack|devops|\bcloud\b|security|"
                  r"cyber|infrastructure|platform|mobile|\bios\b|android|embedded|firmware|hardware|robotics|product manag|"
                  r"technolog|\btech\b|computer|python|java|c\+\+|rust|golang|typescript|react", re.I)
HIRING_THREAD = re.compile(r"who'?s hiring|hiring thread|job (postings?|board|openings?) (thread|megathread)|"
                           r"(monthly|weekly) (jobs?|hiring|internship) (thread|post)|internship (megathread|thread)", re.I)
SEASON = re.compile(r"(summer|fall|autumn|winter|spring)\s*20\d\d|20\d\d\s*(summer|fall|winter|spring)", re.I)
TAGS = re.compile(r"^\s*(\[[^\]]{1,30}\]\s*|\([^)]{1,20}\)\s*|hiring\s*[:\-|]\s*)+", re.I)

# Places a post may name -> a location places.classify reads. Ambiguous names (Cambridge, Birmingham AL, ...) left out.
PLACES = {
    "london": "London, UK", "manchester": "Manchester, UK", "edinburgh": "Edinburgh, UK", "glasgow": "Glasgow, UK",
    "bristol": "Bristol, UK", "leeds": "Leeds, UK", "belfast": "Belfast, UK", "oxford": "Oxford, UK", "reading, uk": "Reading, UK",
    "united kingdom": "United Kingdom", "uk": "United Kingdom", "england": "United Kingdom", "scotland": "United Kingdom",
    "toronto": "Toronto, ON", "vancouver": "Vancouver, BC", "montreal": "Montreal, QC", "montréal": "Montreal, QC",
    "waterloo": "Waterloo, ON", "ottawa": "Ottawa, ON", "calgary": "Calgary, AB", "edmonton": "Edmonton, AB",
    "mississauga": "Mississauga, ON", "markham": "Markham, ON", "canada": "Canada", "canadian": "Canada",
    "new york": "New York, NY", "nyc": "New York, NY", "san francisco": "San Francisco, CA", "bay area": "San Francisco, CA",
    "seattle": "Seattle, WA", "austin": "Austin, TX", "boston": "Boston, MA", "chicago": "Chicago, IL",
    "los angeles": "Los Angeles, CA", "mountain view": "Mountain View, CA", "palo alto": "Palo Alto, CA",
    "sunnyvale": "Sunnyvale, CA", "san jose": "San Jose, CA", "menlo park": "Menlo Park, CA", "redmond": "Redmond, WA",
    "atlanta": "Atlanta, GA", "denver": "Denver, CO", "dallas": "Dallas, TX", "houston": "Houston, TX", "miami": "Miami, FL",
    "washington dc": "Washington, DC", "washington, dc": "Washington, DC", "philadelphia": "Philadelphia, PA",
    "pittsburgh": "Pittsburgh, PA", "united states": "United States", "usa": "United States", "us": "United States",
}
CASE_SENSITIVE = {"uk", "us", "usa", "nyc"}   # "us"/"uk" only as capitals, never the word "us"
PLACE_RE = re.compile(r"(?<![A-Za-z])(" + "|".join(sorted((re.escape(k) for k in PLACES), key=len, reverse=True)) + r")(?![A-Za-z])", re.I)


class _Html(html.parser.HTMLParser):
    """Text and links out of the HTML that RSS entries and *_html fields carry."""
    def __init__(self):
        super().__init__()
        self.text, self.links = [], []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href") or ""
            if href.startswith("http"):
                self.links.append(href)
                self.text.append(" " + href + " ")
        if tag in ("p", "br", "li", "div", "tr", "h1", "h2", "h3"):
            self.text.append("\n")

    def handle_data(self, d):
        self.text.append(d)


def html_text(h):
    p = _Html()
    p.feed(h or "")
    return "".join(p.text), p.links


def host(u):
    return urllib.parse.urlsplit(u).netloc.lower().split(":")[0]


def is_job_link(u):
    h = host(u)
    if not h or NOT_JOB.search(h):
        return False
    return bool(ATS.search(h + urllib.parse.urlsplit(u).path)) or bool(JOB_PATH.search(urllib.parse.urlsplit(u).path))


def job_links(text):
    out = []
    for u in URL.findall(text or ""):
        u = html.unescape(u).rstrip(".,;:!?")
        if is_job_link(u) and u not in out:
            out.append(u)
    return out


def company_from_url(u):
    """Greenhouse/Lever/Ashby/... put the employer's slug in the link; a careers.acme.com link names acme."""
    p = urllib.parse.urlsplit(u)
    h, parts = p.netloc.lower(), [x for x in p.path.split("/") if x]
    slug = ""
    if re.search(r"greenhouse\.io|lever\.co|ashbyhq\.com|workable\.com|smartrecruiters\.com|jobvite\.com|rippling\.com|"
                 r"pinpointhq|wellfound\.com|dover\.com", h) and parts:
        slug = parts[0] if parts[0] not in ("embed", "job_app", "company", "en", "en-us") else (parts[1] if len(parts) > 1 else "")
        if "wellfound" in h and len(parts) > 1:
            slug = parts[1]
        if "boards.greenhouse.io" in h and parts[0] == "embed":
            slug = urllib.parse.parse_qs(p.query).get("for", [""])[0]
    elif "ycombinator.com" in h and len(parts) > 1:
        slug = parts[1]
    elif re.search(r"myworkdayjobs|myworkdaysite|icims\.com|bamboohr|recruitee|teamtailor|breezy\.hr|applytojob|avature|"
                   r"eightfold|personio", h):
        slug = re.sub(r"^(careers?|jobs)-", "", h.split(".")[0])
    elif not re.search(r"linkedin|indeed|brightnetwork|gradcracker|joinhandshake|oraclecloud|successfactors|taleo", h):
        labels = [x for x in h.split(".") if x not in ("www", "jobs", "careers", "career", "apply", "boards", "co", "uk", "com",
                                                       "ca", "io", "ai", "org", "net", "us", "app")]
        slug = labels[-1] if labels else ""
    slug = re.sub(r"\d+$", "", slug or "")
    return " ".join(w.capitalize() for w in re.split(r"[-_]+", slug) if w) if len(slug) > 1 else ""


def strip_md(s):
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1 \2", s or "")
    s = re.sub(r"[*_`~>#]+", "", s)
    return re.sub(r"\s+", " ", s).strip(" -–—:•|")


def title_and_company(post_title, line):
    """'[Hiring] Software Engineer Intern at Acme (Toronto)' -> ('Software Engineer Intern', 'Acme')."""
    t = TAGS.sub("", strip_md(line or post_title))
    t = URL.sub("", t).strip(" -–—:•|")
    company = ""
    m = re.match(r"(.+?)\s+(?:is hiring|hiring)\s*(?:for|:|-)?\s*(.*)$", t, re.I)
    if m and len(m.group(1)) < 50:
        company, t = m.group(1), m.group(2) or t
    m = re.match(r"(.+?)\s+(?:@|at)\s+([A-Z][\w&.\- ]{1,40}?)(?:\s*[(\-|,–—]|$)", t)
    if m and not company:
        t, company = m.group(1), m.group(2)
    m = re.match(r"([A-Z][\w&.\- ]{1,40}?)\s*[|–—:]\s*(.+)$", t)
    if m and not company and ROLE.search(m.group(2)):
        company, t = m.group(1), m.group(2)
    m = re.match(r"(.+?)\s+[-–—]\s+([A-Z][\w&.' ]{1,40})$", t)
    if m and not company and (ROLE.search(m.group(1)) or TECH.search(m.group(1))) and not ROLE.search(m.group(2)):
        t, company = m.group(1), m.group(2)
    # Places and work mode in brackets are kept as locations, not in the title.
    t = re.sub(r"\s*\([^)]*\)\s*$", lambda m: "" if find_places(m.group(0)) or re.search(r"remote|hybrid|on-?site", m.group(0), re.I)
               else m.group(0), t)
    return t.strip(" -–—:•|,")[:150], company.strip(" -–—:•|,")


def find_places(text):
    out = []
    for m in PLACE_RE.finditer(text or ""):
        k = m.group(1)
        if k.lower() in CASE_SENSITIVE and k != k.upper():
            continue
        loc = PLACES[k.lower()]
        if loc not in out:
            out.append(loc)
    # A city already says the country; drop the bare country names it implies.
    cities = [x for x in out if "," in x]
    if cities:
        out = cities
    return out[:6]


def judge(post):
    """Why a post is not a job offer, or '' when it is."""
    head = post["title"]
    body = head + "\n" + post.get("text", "")
    if SEEKING.search(head) or post.get("flair", "").lower() in ("for hire", "seeking", "resume", "question", "discussion"):
        return "asking, not offering"
    if not (job_links(body + " " + post.get("link", "")) or HIRE_TAG.search(head) or "hiring" in post.get("flair", "").lower()):
        return "no employer link or [Hiring] tag"
    if not ROLE.search(body):
        return "not an early-career role"
    if not TECH.search(body):
        return "not technical"
    return ""


def listings_of(post, region=""):
    """A kept post -> one listing per employer link (or one for the post itself)."""
    if judge(post):
        return []
    text = post.get("text", "")
    links = job_links((post.get("link") or "") + "\n" + text)
    places = find_places(post["title"] + "\n" + text) or ([region] if region else [])
    terms = sorted({t.group(0).title() for t in SEASON.finditer(post["title"] + " " + text)})
    lines = [l for l in re.split(r"\n+", text) if l.strip()]
    out = []
    for u in links or [post["permalink"]]:
        line = post["title"]
        if len(links) > 1:  # a list of roles: each link's own line names its role
            here = next((l for l in lines if u in html.unescape(l) or u in l), "")
            if here and ROLE.search(here + " " + post["title"]) and TECH.search(here + " " + post["title"]):
                line = here
            else:
                continue
        title, company = title_and_company(post["title"], line)
        if u != post["permalink"]:
            slug = company_from_url(u)
            company = company or slug
            if slug:  # "Software Engineer Intern, Ramp" -> "Software Engineer Intern"
                title = re.sub(r"[,\-–—|]\s*" + re.escape(slug) + r"\s*$", "", title, flags=re.I).strip(" ,-–—|")
        if len(title) < 6:
            title = TAGS.sub("", strip_md(post["title"]))[:150]
        if not title:
            continue
        out.append({
            "company_name": company or "(see post)", "title": title, "url": u,
            "locations": find_places(line) or places, "terms": terms, "posted": post["created"][:10],
            "source": "Reddit: r/" + post["sub"], "active": True,
            "reddit": {"sub": post["sub"], "id": post["id"], "permalink": post["permalink"], "author": post.get("author", "")},
        })
    return out


# ---------------- reading Reddit ----------------

class TooMany(Exception):
    """Reddit said slow down: stop this run at once."""


class Reader:
    def __init__(self):
        self.token = None
        self.via = None
        self.calls = 0
        self.dead = set()   # ways Reddit refused outright (403) this run are not tried again
        self.api_only = False
        cid, sec = os.environ.get("REDDIT_CLIENT_ID", "").strip(), os.environ.get("REDDIT_CLIENT_SECRET", "").strip()
        if cid and sec:
            try:
                req = urllib.request.Request("https://www.reddit.com/api/v1/access_token",
                                             data=b"grant_type=client_credentials",
                                             headers={"User-Agent": UA, "Authorization": "Basic " +
                                                      base64.b64encode(f"{cid}:{sec}".encode()).decode()})
                with urllib.request.urlopen(req, timeout=30) as r:
                    self.token = json.load(r).get("access_token")
                self.api_only = bool(self.token)  # with a token, never fall back to the public pages
            except Exception as e:
                print("Reddit app token refused, using public pages:", e)

    def _get(self, url, auth=False):
        if self.calls:
            time.sleep(1 if auth else PAUSE)
        self.calls += 1
        h = {"User-Agent": UA}
        if auth:
            h["Authorization"] = "Bearer " + self.token
        with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30) as r:
            return r.read().decode("utf-8", "replace")

    def ways(self, path, query):
        q = urllib.parse.urlencode(dict(query, limit=100, raw_json=1))
        rq = urllib.parse.urlencode(dict(query, limit=100))
        w = []
        if self.token:
            w.append(("api", f"https://oauth.reddit.com{path}?{q}", True))
            if self.api_only:
                return w
        w += [("json", f"https://www.reddit.com{path}.json?{q}", False),
              ("json-old", f"https://old.reddit.com{path}.json?{q}", False),
              ("rss", f"https://www.reddit.com{path}/.rss?{rq}", False),
              ("rss-old", f"https://old.reddit.com{path}/.rss?{rq}", False)]
        w = [x for x in w if x[0] not in self.dead]
        if self.via:  # the way that answered last goes first
            w.sort(key=lambda x: x[0] != self.via)
        return w

    def posts(self, path, query, errors, codes=None):
        last = None
        for name, url, auth in self.ways(path, query):
            try:
                body = self._get(url, auth)
                posts = parse_rss(body) if name.startswith("rss") else parse_json(json.loads(body))
                self.via = name
                print(f"  {name}: {len(posts)} posts  {path} {query.get('q', '')}")
                return posts
            except Exception as e:
                last = f"{name}: {getattr(e, 'code', '')} {e}".strip()
                code = getattr(e, "code", 0)
                if codes is not None:
                    codes.append(code)
                if code == 403 or isinstance(e, ET.ParseError):  # blocked, or a "blocked" HTML page instead of a feed
                    self.dead.add(name)
                if code == 429:
                    raise TooMany(last)
                if code == 404 and self.via:
                    break  # the address is wrong for every way: a subreddit that doesn't exist
                print("  refused", last[:200])
        errors.append(f"{path} {query.get('q', '')}: {last}")
        return []

    def comments(self, post_id, errors):
        last = "no way left"
        for name, url, auth in self.ways(f"/comments/{post_id}", {"sort": "new", "depth": 1}):
            if name.startswith("rss"):
                continue
            try:
                data = json.loads(self._get(url.replace("limit=100", "limit=500"), auth))
                return [c["data"] for c in data[1]["data"]["children"] if c.get("kind") == "t1"]
            except Exception as e:
                last = f"{name}: {e}"
        errors.append(f"comments {post_id}: {last}")
        return []


def parse_json(data):
    out = []
    for c in (data.get("data") or {}).get("children", []):
        d = c.get("data") or {}
        if c.get("kind") != "t3":
            continue
        link = d.get("url_overridden_by_dest") or ""
        out.append(dict(id=d.get("id", ""), sub=d.get("subreddit", ""), title=html.unescape(d.get("title", "")),
                        text=html.unescape(d.get("selftext", "")), link=link if not d.get("is_self") else "",
                        permalink="https://www.reddit.com" + d.get("permalink", ""), author=d.get("author", ""),
                        flair=d.get("link_flair_text") or "",
                        created=datetime.datetime.fromtimestamp(d.get("created_utc", 0), datetime.timezone.utc).isoformat()))
    return out


def parse_rss(body):
    ns = {"a": "http://www.w3.org/2005/Atom"}
    root = ET.fromstring(body)
    out = []
    for e in root.findall("a:entry", ns):
        eid = (e.findtext("a:id", "", ns) or "").replace("t3_", "")
        link = (e.find("a:link", ns).get("href") if e.find("a:link", ns) is not None else "")
        cat = e.find("a:category", ns)
        text, links = html_text(e.findtext("a:content", "", ns))
        text = re.sub(r"submitted by\s+/u/\S+.*$", "", text, flags=re.S)
        ext = next((u for u in links if not NOT_JOB.search(host(u))), "")
        out.append(dict(id=eid, sub=cat.get("term", "") if cat is not None else "", title=e.findtext("a:title", "", ns),
                        text=text, link=ext, permalink=link,
                        author=(e.findtext("a:author/a:name", "", ns) or "").replace("/u/", ""), flair="",
                        created=e.findtext("a:published", "", ns) or e.findtext("a:updated", "", ns)))
    return out


def comment_post(c, thread):
    """A top-level comment in a "who's hiring" thread, judged like a post. Its first line usually names the role."""
    body = html.unescape(c.get("body", ""))
    first = next((l for l in body.split("\n") if l.strip()), "")
    return dict(id=c.get("id", ""), sub=thread["sub"], title=strip_md(first)[:200], text=body, link="",
                permalink="https://www.reddit.com" + c.get("permalink", ""), author=c.get("author", ""), flair="hiring",
                created=datetime.datetime.fromtimestamp(c.get("created_utc", 0), datetime.timezone.utc).isoformat())


def read_all(rd, cfg, errors, posts, missing, threads, now, last_search):
    """Newest posts of every subreddit, the searches (hourly) and new comments in "who's hiring" threads."""
    week_ago = (datetime.date.today() - datetime.timedelta(days=7)).isoformat()
    # A subreddit Reddit says is gone (404), private or banned is skipped for a week, then tried again.
    subs = [s["name"] for s in cfg["subs"] if missing.get(s["name"], "") < week_ago]
    for i in range(0, len(subs), GROUP):
        group, codes = subs[i:i + GROUP], []
        got = rd.posts("/r/" + "+".join(group) + "/new", {}, errors, codes)
        if not got and (404 in codes or (403 in codes and rd.via)):
            errors.pop()  # one bad name spoils a combined feed: read the group one by one to find it
            for name in group:
                one = []
                got_one = rd.posts(f"/r/{name}/new", {}, errors, one)
                if not got_one and any(c in (403, 404) for c in one):
                    errors.pop()
                    missing[name] = datetime.date.today().isoformat()
                got += got_one
        for p in got:
            posts[p["id"]] = p
    for q in (cfg.get("searches", []) if now - last_search > SEARCH_EVERY else []):
        for p in rd.posts("/search", {"q": q, "sort": "new", "t": "week", "type": "link"}, errors):
            posts.setdefault(p["id"], p)
    if rd.via and not rd.via.startswith("rss"):  # comments need JSON
        for p in posts.values():
            if HIRING_THREAD.search(p["title"]) and now - threads.get(p["id"], {}).get("read", 0) > THREAD_EVERY:
                threads[p["id"]] = {"title": p["title"], "sub": p["sub"], "read": now}
        for tid, t in threads.items():
            if t.get("read", 0) != now and now - t.get("read", 0) <= THREAD_EVERY:
                continue
            if now - t.get("first", t.setdefault("first", now)) > 40 * 86400:
                continue  # a month-old thread stops getting new posts
            t["read"] = now
            for c in rd.comments(tid, errors):
                cp = comment_post(c, t)
                posts[cp["id"]] = cp


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", default=os.path.join(ROOT, "reddit_sources.json"))
    ap.add_argument("--out", default="reddit.json")
    ap.add_argument("--parse", help="judge a saved list of posts (parse_json/parse_rss shape) instead of calling Reddit")
    a = ap.parse_args(argv)
    if a.parse:
        posts = json.load(open(a.parse))
        print(json.dumps([x for p in posts for x in listings_of(p, p.get("region", ""))], indent=1, ensure_ascii=False))
        return 0
    cfg = json.load(open(a.sources))
    region = {s["name"].lower(): s.get("region", "") for s in cfg["subs"]}
    old, threads, prev = {}, {}, {}
    if os.path.exists(a.out):  # keep what earlier runs found, so a post stays listed after it leaves the newest 100
        prev = json.load(open(a.out))
        old = {x["url"]: x for x in prev.get("listings", [])}
        threads = prev.get("threads", {})
    missing, now, last_search, backoff_until = prev.get("missing", {}), time.time(), prev.get("last_search", 0), 0
    if prev.get("backoff_until", 0) > now:
        print("Backing off after a 429 until", time.strftime("%H:%MZ", time.gmtime(prev["backoff_until"])))
        return 0
    rd, errors, posts = Reader(), [], {}
    try:
        read_all(rd, cfg, errors, posts, missing, threads, now, last_search)
        if now - last_search > SEARCH_EVERY:
            last_search = now
    except TooMany as e:
        errors.append(f"429, stopped and backing off an hour: {e}")
        backoff_until = now + BACKOFF
    kept, dropped = 0, {}
    for p in posts.values():
        why = judge(p)
        if why:
            dropped[why] = dropped.get(why, 0) + 1
            continue
        for x in listings_of(p, region.get(p["sub"].lower(), "")):
            kept += 1
            old.setdefault(x["url"], x)
    cut = (datetime.date.today() - datetime.timedelta(days=KEEP_DAYS)).isoformat()
    keep = sorted((x for x in old.values() if x.get("posted", "") >= cut), key=lambda x: x.get("posted", ""), reverse=True)[:3000]
    status = {"generated": time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime()), "via": rd.via, "posts_read": len(posts),
              "job_posts": kept, "dropped": dropped, "errors": errors, "missing": missing,
              "backoff_until": backoff_until, "last_search": last_search}
    json.dump(dict(status, threads={k: v for k, v in threads.items() if now - v.get("first", now) < 45 * 86400},
                   listings=keep), open(a.out, "w"), ensure_ascii=False, indent=0)
    print(json.dumps(status))
    return 1 if not rd.via else 0  # nothing answered: Reddit refused this connection


if __name__ == "__main__":
    sys.exit(main())
