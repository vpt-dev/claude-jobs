#!/usr/bin/env python3
"""Source scout: once a day, find out where people are finding internships and jobs, so new sources can be added
before Veer has to point at them.

This does not collect jobs. It collects signals about *sources*:
  1. GitHub: job and internship list repositories (search by topic and words), with their stars saved every day,
     so new repos and repos whose stars are rising fast stand out. Each repo is marked "known" when its name already
     appears in this repository (a list we already read), otherwise "new".
  2. Reddit: recent posts in career subreddits that talk about where to find roles (job boards, lists, trackers,
     Discord servers, alerts). Every link and site named in them is counted, marked known or new.
  3. Hacker News: recent stories and comments about internships and job boards, same counting.

Output: scout.json on the scout-data branch (history in scout_history.json). A daily Claude run reads it, checks the
new candidates by hand (and Blind / LinkedIn / Discord through public search), and reports to Veer. Without Claude,
scout.json is still readable: "new" rows are the leads.

Runs in GitHub Actions (.github/workflows/scout.yml). Only public, logged-out pages and APIs are read.

Usage: python3 scout.py --state DIR [--quick]
"""
import argparse
import datetime
import glob
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from season import YEAR

ROOT = os.path.dirname(os.path.abspath(__file__))
UA = "linux:claude-jobs-scout:v1.0 (personal job-source scout; github.com/vpt-dev/claude-jobs)"

# GitHub searches for job/internship list repos. Kept broad: the point is to notice what we don't read yet.
GITHUB_QUERIES = [
    f"internships {YEAR}", f"summer {YEAR} internships", f"new grad {YEAR}", f"{YEAR} jobs", "internship tracker",
    "canada internships", "canadian tech internships", "uk internships", "london internships", "europe internships",
    f"co-op {YEAR}", f"placement {YEAR}", "quant internships", "ai internships", "ml internships", "phd internships",
    "topic:internships", "topic:new-grad", "topic:job-board", "topic:job-search", "topic:jobs", "topic:job-listings",
    f"topic:summer-{YEAR}-internships", "topic:internship", "topic:newgrad", "job alerts bot", "career page tracker",
]
GITHUB_MIN_STARS = 3
# A repo that looks like a list of roles (what the feed can read), not a tool or a course.
LIST_LIKE = re.compile(r"intern|new[- ]?grad|co-?op|placement|graduate|entry[- ]level|early[- ]career|jobs? (list|board)|"
                       r"(list|tracker|directory|collection) of .*(jobs|roles|internships)|updated (daily|hourly|every)|"
                       r"auto-?(updated|refreshing)|20(2[6-9]|3\d)", re.I)
# Reddit: subreddits where students talk about the search, and searches about where roles are found.
SUBREDDITS = ["csMajors", "cscareerquestions", "cscareerquestionsCAD", "cscareerquestionsuk", "cscareerquestionsEU",
              "internships", "ukgraduates", "UniUK", "PersonalFinanceCanada", "uwaterloo", "UofT", "quant",
              "datascience", "MachineLearning", "careerguidance", "jobs", "recruitinghell", "GradSchool", "f1visa"]
REDDIT_QUERIES = [
    "internship job board", "where to find internships", "internship list github", "internship tracker",
    "found my internship", "job board recommendation", "new grad list", "discord internships", "job alerts",
    "best site for jobs", "simplify alternative", f"internships {YEAR}",
]
HN_QUERIES = ["internship", "job board", "new grad jobs", "who is hiring intern"]

URL = re.compile(r"https?://[^\s<>()\[\]\"'|*,]+")
GH_REPO = re.compile(r"github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9_.-]+)")
# Sites that are not job sources in themselves.
GENERIC = re.compile(r"(^|\.)(reddit\.com|redd\.it|redditmedia\.com|redditstatic\.com|imgur\.com|youtube\.com|youtu\.be|"
                     r"twitter\.com|x\.com|google\.com|goo\.gl|bit\.ly|wikipedia\.org|medium\.com|substack\.com|"
                     r"news\.ycombinator\.com|ycombinator\.com|amazon\.com|apple\.com|microsoft\.com|facebook\.com|"
                     r"instagram\.com|tiktok\.com|archive\.org|nytimes\.com|bloomberg\.com|wsj\.com|cnbc\.com|"
                     r"gstatic\.com|googleusercontent\.com|cloudfront\.net|amazonaws\.com|forms\.gle|"
                     r"chatgpt\.com|openai\.com|claude\.ai|anthropic\.com|leetcode\.com|neetcode\.io|github\.io)$", re.I)
# Known source names counted even without a link (how often people name each site).
NAMED = ["simplify", "linkedin", "handshake", "indeed", "glassdoor", "wellfound", "otta", "welcome to the jungle",
         "levels.fyi", "jobright", "hiring cafe", "hiringcafe", "trueup", "built in", "builtin", "workatastartup",
         "y combinator", "bright network", "gradcracker", "targetjobs", "ratemyplacement", "prospects", "cv library",
         "reed", "totaljobs", "jobs.ac.uk", "eluta", "workopolis", "talent.com", "job bank", "jobbank", "waterlooworks",
         "clnx", "blind", "discord", "github", "pitt csc", "speedyapply", "vansh", "ouckah", "intern list", "interndb",
         "interndock", "trackr", "teal", "huntr", "lensa", "ziprecruiter", "dice", "hackernews", "who's hiring",
         "career fair", "referral", "cold email", "jobspy", "careerjet", "adzuna", "monster", "uplink", "joinrise"]


def fetch(url, tries=2, accept=None):
    for i in range(tries):
        try:
            h = {"User-Agent": UA}
            if accept:
                h["Accept"] = accept
            tok = os.environ.get("GITHUB_TOKEN")
            if tok and url.startswith("https://api.github.com/"):
                h["Authorization"] = "Bearer " + tok
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=40) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            err = e
            if getattr(e, "code", 0) in (403, 404, 451):
                break
            time.sleep(4 * (i + 1))
    raise err


def known_text():
    """Everything this repository already mentions (lists, boards, sources), lowercased, for 'known' checks."""
    parts = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if not d.startswith(".") or d == ".github"]
        for f in files:
            path = os.path.join(base, f)
            if f == "scout.py" or not f.endswith((".py", ".json", ".md", ".sh", ".yml", ".txt", ".js", ".gs", ".tsv")):
                continue
            if os.path.getsize(path) > 8_000_000:
                continue
            try:
                parts.append(open(path, encoding="utf-8", errors="ignore").read().lower())
            except OSError:
                pass
    return "\n".join(parts)


def domain(u):
    try:
        d = urllib.parse.urlparse(u).netloc.lower().split(":")[0]
    except ValueError:
        return ""
    return d[4:] if d.startswith("www.") else d


def is_known(key, known):
    k = key.lower().strip("/")
    return bool(k) and k in known


# ---------------------------------------------------------------- GitHub
def github(known, history, today, quick=False):
    seen, status = {}, {"ok": 0, "failed": 0}
    since = (datetime.date.fromisoformat(today) - datetime.timedelta(days=45)).isoformat()
    for q in GITHUB_QUERIES[:4] if quick else GITHUB_QUERIES:
        url = ("https://api.github.com/search/repositories?per_page=50&sort=updated&q="
               + urllib.parse.quote(f"{q} pushed:>={since} stars:>={GITHUB_MIN_STARS}"))
        try:
            items = json.loads(fetch(url)).get("items", [])
            status["ok"] += 1
        except Exception as e:  # noqa: BLE001
            status["failed"] += 1
            status["last_error"] = str(e)[:200]
            items = []
        for r in items:
            name = r["full_name"]
            if name in seen:
                seen[name]["queries"].append(q)
                continue
            seen[name] = {"repo": name, "url": r["html_url"], "stars": r["stargazers_count"],
                          "created": r["created_at"][:10], "pushed": r["pushed_at"][:10],
                          "description": (r.get("description") or "")[:200], "topics": r.get("topics", [])[:8],
                          "known": is_known(name, known), "queries": [q],
                          "list_like": bool(LIST_LIKE.search(name + " " + (r.get("description") or "")))}
        time.sleep(2.5)  # search API: 30 requests a minute with a token, 10 without
    out = []
    for name, r in seen.items():
        h = history.setdefault(name, {})
        h[today] = r["stars"]
        for k in sorted(h)[:-60]:  # keep 60 days
            del h[k]
        def ago(n):
            d = (datetime.date.fromisoformat(today) - datetime.timedelta(days=n)).isoformat()
            old = [h[k] for k in sorted(h) if k <= d]
            return r["stars"] - old[-1] if old else None
        r["delta_1d"], r["delta_7d"] = ago(1), ago(7)
        r["first_seen_by_scout"] = min(h)
        out.append(r)
    out.sort(key=lambda r: (not r["list_like"], -(r["delta_7d"] or 0), -r["stars"]))
    return out, status


# ---------------------------------------------------------------- Reddit
def reddit_token():
    """App-only OAuth token when REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET exist (Reddit refuses most cloud addresses
    without one: GitHub runners get 403/429 on the public JSON and RSS)."""
    cid, sec = os.environ.get("REDDIT_CLIENT_ID"), os.environ.get("REDDIT_CLIENT_SECRET")
    if not (cid and sec):
        return None
    import base64
    req = urllib.request.Request("https://www.reddit.com/api/v1/access_token", data=b"grant_type=client_credentials",
                                 headers={"User-Agent": UA, "Authorization": "Basic " + base64.b64encode(f"{cid}:{sec}".encode()).decode()})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read()).get("access_token")
    except Exception:  # noqa: BLE001
        return None


def reddit_json(path, token):
    if token:
        req = urllib.request.Request("https://oauth.reddit.com" + path, headers={"User-Agent": UA, "Authorization": "bearer " + token})
        with urllib.request.urlopen(req, timeout=40) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    return json.loads(fetch("https://www.reddit.com" + path.replace("?", ".json?", 1) if "?" in path else path + ".json", tries=1))


def reddit_posts(quick=False):
    """Recent matching posts: public JSON first, RSS if Reddit refuses JSON from this address."""
    posts, status = {}, {"via": None, "ok": 0, "failed": 0}
    subs = "+".join(SUBREDDITS)
    token = reddit_token()
    status["oauth"] = bool(token)
    for q in REDDIT_QUERIES[:3] if quick else REDDIT_QUERIES:
        qs = urllib.parse.urlencode({"q": q, "restrict_sr": "1", "sort": "new", "t": "month", "limit": "50"})
        got = False
        for via in (["json", "rss"] if status["via"] != "rss" else ["rss"]):
            try:
                if via == "json":
                    data = reddit_json(f"/r/{subs}/search?{qs}", token)
                    for c in data.get("data", {}).get("children", []):
                        d = c["data"]
                        posts.setdefault(d["id"], {
                            "id": d["id"], "sub": d.get("subreddit"), "title": d.get("title", ""),
                            "text": (d.get("selftext") or "")[:4000], "url": "https://www.reddit.com" + d.get("permalink", ""),
                            "link": d.get("url", ""), "score": d.get("score", 0), "comments": d.get("num_comments", 0),
                            "date": datetime.datetime.fromtimestamp(d.get("created_utc", 0), datetime.timezone.utc).date().isoformat(), "q": q})
                else:
                    xml = fetch(f"https://www.reddit.com/r/{subs}/search.rss?{qs}", tries=1, accept="application/atom+xml")
                    ns = {"a": "http://www.w3.org/2005/Atom"}
                    for e in ET.fromstring(xml).findall("a:entry", ns):
                        link = e.find("a:link", ns).get("href", "")
                        pid = re.search(r"/comments/([a-z0-9]+)", link)
                        content = html.unescape(re.sub(r"<[^>]+>", " ", (e.findtext("a:content", "", ns) or "")))
                        hrefs = " ".join(re.findall(r'href="([^"]+)"', html.unescape(e.findtext("a:content", "", ns) or "")))
                        posts.setdefault(pid.group(1) if pid else link, {
                            "id": pid.group(1) if pid else link, "sub": (e.find("a:category", ns).get("term") if e.find("a:category", ns) is not None else ""),
                            "title": e.findtext("a:title", "", ns), "text": (content + " " + hrefs)[:4000], "url": link,
                            "link": "", "score": None, "comments": None,
                            "date": (e.findtext("a:updated", "", ns) or "")[:10], "q": q})
                status["via"], got = via, True
                status["ok"] += 1
                break
            except Exception as e:  # noqa: BLE001
                status["last_error"] = f"{via}: {str(e)[:150]}"
        if not got:
            status["failed"] += 1
        time.sleep(7)
    # Top threads by comments: read their comments too (JSON only), where people actually name their sources.
    if status["via"] == "json" and not quick:
        for p in sorted(posts.values(), key=lambda p: -(p["comments"] or 0))[:12]:
            try:
                data = reddit_json(urllib.parse.urlparse(p["url"]).path.rstrip("/") + "?limit=200&depth=3", token)
                bodies = []
                def walk(node):
                    if isinstance(node, dict):
                        if node.get("kind") == "t1":
                            bodies.append(node["data"].get("body", ""))
                        for v in node.values():
                            walk(v)
                    elif isinstance(node, list):
                        for v in node:
                            walk(v)
                walk(data[1] if len(data) > 1 else data)
                p["comment_text"] = "\n".join(bodies)[:20000]
            except Exception:  # noqa: BLE001
                pass
            time.sleep(7)
    return list(posts.values()), status


# ---------------------------------------------------------------- Hacker News
def hn_posts(today, quick=False):
    out, status = [], {"ok": 0, "failed": 0}
    since = int(time.time()) - 14 * 86400
    for q in HN_QUERIES[:1] if quick else HN_QUERIES:
        url = ("https://hn.algolia.com/api/v1/search_by_date?hitsPerPage=100&numericFilters=created_at_i>%d&query=%s"
               % (since, urllib.parse.quote(q)))
        try:
            for h in json.loads(fetch(url)).get("hits", []):
                text = " ".join(filter(None, [h.get("title"), h.get("story_text"), h.get("comment_text"), h.get("url")]))
                out.append({"id": h.get("objectID"), "title": h.get("title") or h.get("story_title") or "",
                            "text": html.unescape(text)[:4000], "url": f"https://news.ycombinator.com/item?id={h.get('objectID')}",
                            "date": (h.get("created_at") or "")[:10], "q": q})
            status["ok"] += 1
        except Exception as e:  # noqa: BLE001
            status["failed"] += 1
            status["last_error"] = str(e)[:200]
        time.sleep(1)
    return out, status


# ---------------------------------------------------------------- mentions
def mentions(posts, known):
    """Count the sites, GitHub repos and named sources in posts. One count per post (not per repeat)."""
    sites, repos, named = {}, {}, {}
    for p in posts:
        text = " ".join([p.get("title", ""), p.get("text", ""), p.get("link", ""), p.get("comment_text", "")])
        low = text.lower()
        doms, rps = set(), set()
        for u in URL.findall(html.unescape(text)):
            m = GH_REPO.search(u)
            if m and m.group(2).lower() not in ("issues", "pulls", "blob"):
                rps.add(m.group(1) + "/" + re.sub(r"(\.git)?[.)]*$", "", m.group(2)))
                continue
            d = domain(u)
            if d and not GENERIC.search(d):
                doms.add(d)
        for d in doms:
            s = sites.setdefault(d, {"site": d, "posts": 0, "known": is_known(d, known), "examples": []})
            s["posts"] += 1
            if len(s["examples"]) < 3:
                s["examples"].append(p["url"])
        for r in rps:
            s = repos.setdefault(r, {"repo": r, "posts": 0, "known": is_known(r, known), "examples": []})
            s["posts"] += 1
            if len(s["examples"]) < 3:
                s["examples"].append(p["url"])
        for n in NAMED:
            if re.search(r"\b" + re.escape(n) + r"\b", low):
                named[n] = named.get(n, 0) + 1
    srt = lambda d: sorted(d.values(), key=lambda x: (x["known"], -x["posts"]))  # noqa: E731
    return srt(sites), srt(repos), dict(sorted(named.items(), key=lambda kv: -kv[1]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", default="scout-state")
    ap.add_argument("--quick", action="store_true", help="few requests (for test runs on a branch)")
    a = ap.parse_args()
    os.makedirs(a.state, exist_ok=True)
    today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    hist_path = os.path.join(a.state, "scout_history.json")
    history = json.load(open(hist_path)) if os.path.exists(hist_path) else {}
    known = known_text()

    repos, gh_status = github(known, history, today, a.quick)
    rposts, r_status = reddit_posts(a.quick)
    hposts, h_status = hn_posts(today, a.quick)
    sites, linked_repos, named = mentions(rposts + hposts, known)
    for r in linked_repos:  # add stars to repos people link
        h = history.get(r["repo"], {})
        r["stars"] = h[max(h)] if h else None

    out = {
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "status": {"github": gh_status, "reddit": r_status, "hn": h_status},
        "github_new": [r for r in repos if not r["known"]],
        "github_rising_known": [r for r in repos if r["known"] and (r["delta_7d"] or 0) > 0][:30],
        "sites_mentioned": sites[:150],
        "repos_mentioned": linked_repos[:80],
        "named_counts": named,
        "posts": [{k: p.get(k) for k in ("sub", "title", "url", "date", "score", "comments", "q")} for p in
                  sorted(rposts, key=lambda p: -(p["comments"] or 0))[:120]] +
                 [{k: p.get(k) for k in ("title", "url", "date", "q")} | {"sub": "HN"} for p in hposts[:60]],
    }
    json.dump(history, open(hist_path, "w"), indent=0, sort_keys=True)
    json.dump(out, open(os.path.join(a.state, "scout.json"), "w"), indent=1, ensure_ascii=False)
    print(f"github: {len(repos)} repos ({len(out['github_new'])} new) {gh_status}")
    print(f"reddit: {len(rposts)} posts {r_status}")
    print(f"hn: {len(hposts)} posts {h_status}")
    print(f"sites: {len(sites)} ({sum(1 for s in sites if not s['known'])} new); repos linked: {len(linked_repos)}")
    if gh_status["ok"] == 0:
        sys.exit("GitHub search failed completely")


if __name__ == "__main__":
    main()
