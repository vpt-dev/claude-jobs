#!/usr/bin/env python3
"""Hourly watcher for career sites whose job alerts are switched off (mostly Workday).

Usage: python3 watch.py [--state DIR] [--dry-run] [--workday-every MIN] [--only-workday | --skip-workday]

Reads every board in data/watch/boards.json through the same public endpoints crawl.py uses, keeps early-career
technology roles (internships, placements, new grad) in the UK, Canada or the US, and records each posting's link
the first time it is seen. Roles seen for the first time are written to data/watch/new.json in the same shape as
the SimplifyJobs listings.json, so the hourly list poller (alerts/lists.py) reads it like any other intern list and
applies Veer's rules, dedupes and queues.

The first time a board is read, its current roles are only recorded as seen (the daily site crawl already covers
that backlog); only roles that appear after that are reported as new.

Files: data/watch/boards.json lists the boards to watch (company, ats, board; add or remove lines to change the list).
The state below lives in --state DIR. GitHub Actions keeps it on the "watch-data" branch, not main, so the
every-30-minutes commits do not rebuild the website each time:
  seen.json     {"boards": {board: first read}, "urls": {posting link: first seen}}: never report a role twice;
                also "last_read"/"last_try" per board (Workday boards are read in order of last try) and "busy", the
                number of 429 answers in a row per board; "answered" is the day each board was last read successfully
  new.json      roles first seen in the last 45 days, newest first (what the poller reads)
  status.json   per board: "ok N" or the last error, so broken boards can be fixed
  roles.json    {posting link: role}: every wanted role open now on the boards read, new or not. The site build shows
                these, so a role that was already up when its board was first read is on the site as well.
The Mac (--only-workday) keeps its own copies, named *_workday.json, and each run reads the other's. Until 24 Dec 2026
both wrote the same files; when they saved at the same time git kept one side's finds and dropped the other's (877 of
4,585 roles were lost that way, for good, because seen.json still listed them).
--dry-run       read and report, change no files.
--workday-every MIN   read the Workday boards only when the last Workday pass was at least MIN minutes ago, so the
                other boards can be read every 15 minutes while Workday (which answers 429 to fast readers) stays slow.
--workday-minutes N   stop starting Workday boards after N minutes (default 25), so one run never overlaps the next;
                the boards left over are read first next time.
--only-workday / --skip-workday   read only / all but the Workday boards. Any service that answers 429 has the rest
                of its boards left for the next pass.
Exit status 3 means every Workday board refused this connection (429), so a fresh connection is worth trying.
"""
import collections
import concurrent.futures as cf
import datetime
import hashlib
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request

import crawl

HERE = os.path.dirname(os.path.abspath(__file__))
MAC = "_workday"  # the ending of the state files the Mac writes
DIR = os.path.join(HERE, "data", "watch")  # boards.json; state files go to --state DIR (default the same folder)
STATE = DIR
KEEP_DAYS = 45  # the site's daily build reads new.json too (pipeline/fetch.sh), so finds stay a while
NAMES = {"UK": "United Kingdom", "CA": "Canada", "US": "United States"}
# Workday answers "429 Too Many Requests" when asked too fast, so Workday boards are read one request at a time,
# with a pause, a short list of search terms and at most a few pages each. A board that still answers 429 is left
# for the next run, and after a few 429s in a row the rest of the Workday boards wait for the next run too.
WD_TERMS = ("intern", "co-op", "graduate", "new grad", "early career", "phd")
WD_PAGES = 3
WD_PAUSE = 2.0
WD_GIVE_UP = 4      # 429s in a row from sites that usually answer: Workday is turning this connection away
WD_MAX_BUSY = 8     # 429s in one pass, all told: never keep knocking on a connection that is refused
WD_HOSTS = 3        # Workday hosts read at the same time (one board at a time on each)


# Hiring systems added Dec 2026 that are searched by keyword (crawl.SEARCH_TERMS): each board costs several requests.
SEARCHED = {"oracle", "jibe", "eightfold", "ukg", "successfactors", "avature", "icims", "amazon", "apple", "google", "tiktok"}
SEARCH_EVERY = 55  # minutes: about hourly, given the 15-minute passes
# Searching stops after this many minutes in a pass and the sites left over are first in the next one: on 24 Dec 2026, reading
# them all in one pass held up the 15-minute boards, the save and every other workflow (tools/tick.py) for over 45 minutes.
SEARCH_MINUTES = 8
# iCIMS and Jibe (its sister system) stopped answering on 17 Dec 2026. That was an iCIMS outage for everyone after a security
# incident, not GitHub being refused; every 3 hours is kept because there are over 500 of these sites.
# Avature lists 6 to 10 roles a page, so a site costs up to 24 requests: every 2 hours.
ATS_EVERY = {"icims": 180, "jibe": 180, "avature": 120}
# data/watch/wide_boards.json: ~11,000 smaller Greenhouse/Ashby/Lever/SmartRecruiters boards from open-jobs
# (tools/wide_boards.py). Each is read about every WIDE_EVERY minutes, at most WIDE_PER_PASS per pass, longest-unread first.
WIDE_EVERY = 180
WIDE_PER_PASS = 1200


class Busy(Exception):
    pass


SEEN_BOARDS = set()  # boards read before: only their new pages are needed


WD_QUICK_PAGES = 5   # newest-first pages read at most per quick check
WD_DEEP_EVERY = 24 * 60  # minutes: each Workday board also gets the full early-career keyword search about daily
DEEP_DUE = {}  # board -> True when its keyword search is due this pass (set by main)
WD_FULL_EVERY = 7  # days: and once a week that search reads every page, so roles that are still open keep their place
FULL_DUE = {}  # board -> True when that is due (set by main)


_SITEMAP_LOC = re.compile(r"<loc>\s*(https://[^<]+?/job/([^/<]+)/([^/<]+?)_([A-Za-z0-9-]+))\s*</loc>")


def workday_sitemap(seed):
    """The site's siteMap.xml (published for search engines, allowed by its robots.txt): the 100 newest postings.
    Titles and places come from the link (".../job/Toronto-Ontario-Canada/2027-Summer-Software-Intern_R123")."""
    host, site = seed["board"].split("/", 1)
    time.sleep(WD_PAUSE)
    try:
        xml = crawl._text(f"https://{host}.myworkdayjobs.com/{site}/siteMap.xml", headers={"Accept": "application/xml,text/xml"})
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise Busy() from e
        raise
    out = []
    for url, place, slug, _req in _SITEMAP_LOC.findall(xml):
        title = re.sub(r"^XMLNAME-", "", slug)
        title = re.sub(r"-{2,}", " - ", title).replace("-", " ")
        r = crawl.job(seed, title, [place.replace("-", " ")], url)
        tenant = host.split(".")[0]
        r["_detail"] = ("workday", f"https://{host}.myworkdayjobs.com/wday/cxs/{tenant}/{site}{url.split('/' + site, 1)[-1]}")
        out.append(r)
    return out


def workday(seed, seen_urls=None):
    host, site = seed["board"].split("/", 1)
    tenant = host.split(".")[0]
    base = f"https://{host}.myworkdayjobs.com"
    out, seen = [], set()
    # Quick check (Dec 2026): with no search words, Workday lists a site's postings newest first, so one request shows
    # everything posted since the last pass on all but the busiest sites. A board read before gets the quick check, and
    # the keyword search below only about once a day; a board read for the first time gets the keyword search.
    if seen_urls is not None and not DEEP_DUE.get(seed["board"]):
        for page in range(WD_QUICK_PAGES):
            time.sleep(WD_PAUSE)
            try:
                d = crawl.get(f"{base}/wday/cxs/{tenant}/{site}/jobs", {"appliedFacets": {}, "limit": 20, "offset": 20 * page, "searchText": ""}, tries=1)
            except urllib.error.HTTPError as e:
                if e.code != 429:
                    raise
                if page:
                    break
                return workday_sitemap(seed)  # the job search refused us: the sitemap lists the 100 newest postings

            posts = d.get("jobPostings", [])
            for j in posts:
                path = j.get("externalPath", "")
                if path and path not in seen:
                    seen.add(path)
                    r = crawl.job(seed, j.get("title", ""), [j.get("locationsText", "")], f"{base}/{site}{path}", crawl._days_ago(j.get("postedOn")))
                    r["_detail"] = ("workday", f"{base}/wday/cxs/{tenant}/{site}{path}")
                    out.append(r)
            # Keep paging only while the page ends in postings from today or yesterday (a very busy site).
            if len(posts) < 20 or not re.search(r"today|yesterday", (posts[-1].get("postedOn") or ""), re.I):
                break
        return out
    # A board may set "terms"/"pages": early-talent-only sites (RBC, CIBC campus) are read in full with [""],
    # since their student titles ("Summer Data Analyst (4 months)") often carry none of WD_TERMS.
    for term in seed.get("terms") or WD_TERMS:
        for page in range(seed.get("pages") or WD_PAGES):
            time.sleep(WD_PAUSE)
            try:
                d = crawl.get(f"{base}/wday/cxs/{tenant}/{site}/jobs",
                              {"appliedFacets": {}, "limit": 20, "offset": 20 * page, "searchText": term}, tries=1)
            except urllib.error.HTTPError as e:
                if e.code != 429:
                    raise
                if out:
                    out[-1]["_cut"] = True  # part of the search is better than none; it does not count as a full one
                    return out
                rows = workday_sitemap(seed)  # refused from the start: the sitemap's 100 newest postings instead
                for r in rows:
                    r["_partial"] = True  # tells main() the keyword search is still owed
                return rows
            posts = d.get("jobPostings", [])
            fresh = False
            for j in posts:
                path = j.get("externalPath", "")
                if path and path not in seen:
                    seen.add(path)
                    fresh = fresh or f"{base}/{site}{path}" not in (seen_urls or ())
                    r = crawl.job(seed, j.get("title", ""), [j.get("locationsText", "")], f"{base}/{site}{path}", crawl._days_ago(j.get("postedOn")))
                    r["_detail"] = ("workday", f"{base}/wday/cxs/{tenant}/{site}{path}")
                    out.append(r)
            if len(posts) < 20 or (seen_urls is not None and not fresh):
                break  # the last page, or nothing on this page is new: the next page will not be either
    return out



def greenhouse_light(seed):
    """Greenhouse without descriptions: the watcher only needs titles, places and links, and with ~500 boards read
    every half hour the full descriptions (crawl.greenhouse) would be hundreds of MB a pass."""
    d = crawl.get(f"https://boards-api.greenhouse.io/v1/boards/{seed['board']}/jobs")
    return [crawl.job(seed, j.get("title", ""), [(j.get("location") or {}).get("name", "")], j.get("absolute_url", ""),
                      j.get("first_published") or j.get("updated_at"), hints=[o.get("location") or o.get("name") for o in j.get("offices") or []])
            for j in d.get("jobs", [])]


FETCH = dict(crawl.FETCH, greenhouse=greenhouse_light)


def load(name, default):
    try:
        return json.load(open(os.path.join(DIR, name), encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def load_json(path, default):
    try:
        return json.load(open(path, encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def board_name(board):
    """A company name for a board found without one: "cadence.wd1/University_CST" -> "Cadence"."""
    labels = [x for x in re.split(r"[./|]", board) if x not in ("careers", "jobs", "apply", "www")]
    return (labels or [board])[0].replace("-", " ").replace("_", " ").title()


def load_state(name, default):
    try:
        return json.load(open(os.path.join(STATE, name), encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_state(name, data):
    p = os.path.join(STATE, name)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, sort_keys=True, ensure_ascii=False)
        f.write("\n")
    os.replace(p + ".tmp", p)


# Systems whose reader returns everything the board lists, so a role missing from a good read has been taken down.
WHOLE_BOARD = {"greenhouse", "lever", "ashby", "smartrecruiters", "workable", "recruitee", "bamboohr", "rippling",
               "jazzhr", "teamtailor", "breezy", "pinpoint"}
# The others are searched by keyword (or, for Workday, mostly newest first), so a role can be open and not come up in a
# search. It is dropped once its site has been searched in full this many days after the role last came up. Time in
# which the site could not be read does not count, so a few weeks with the Mac off do not empty the list; LOST_DAYS does.
UNSEEN_DAYS = 10
LOST_DAYS = 60
FORGET_DAYS = 180


def merge_seen(mine, other):
    """What either watcher has seen: the first sighting and the latest read win. "busy" and "last_try" stay each reader's
    own, because they describe how a site answers that connection, and "full" goes with its roles file."""
    out = dict(mine)
    for part, pick in (("boards", min), ("urls", min), ("last_read", max), ("last_deep", max), ("answered", max)):
        d = dict(mine.get(part) or {})
        for k, v in (other.get(part) or {}).items():
            d[k] = pick(d[k], v) if k in d else v
        out[part] = d
    out["workday_pass"] = max(mine.get("workday_pass", ""), other.get("workday_pass", ""))
    return out


def merge_new(*lists):
    """One list of finds, newest first, each role once with its earliest first_seen."""
    by_id = {}
    for x in (x for l in lists for x in l if isinstance(x, dict) and x.get("id")):
        had = by_id.get(x["id"])
        if had is None or x.get("first_seen", "") < had.get("first_seen", ""):
            by_id[x["id"]] = x
    return sorted(by_id.values(), key=lambda x: x.get("first_seen", ""), reverse=True)


def update_roles(roles, seed, rows, seen_urls, today):
    """Fold one good read of a board into roles.json's {link: role}."""
    src = f"{seed['ats']}:{seed['board']}"
    here = set()
    for r in rows:
        here.add(r["url"])
        x = listing(r, (seen_urls.get(r["url"]) or today)[:10])
        old = roles.get(r["url"]) or {}  # its first "posted" is kept: Workday soon says only "30+ days ago"
        # a posting is opened once, when new: later passes see only the list's "3 Locations" or no place at all
        locs = old["locations"] if r["countries"] == ["??"] and old.get("locations") else x["locations"]
        roles[r["url"]] = {"company_name": x["company_name"], "title": x["title"], "locations": locs, "url": r["url"],
                           "category": x["category"], "type": x["type"], "posted": min(filter(None, (x["posted"], old.get("posted"))), default=""),
                           "first_seen": min(x["first_seen"], old.get("first_seen") or x["first_seen"]), "last_seen": today, "source": src}
    return here


def prune_roles(roles, whole, full, today):
    """Drop roles taken down: gone from a board read whole in this pass (`whole`: source -> links on it), or not come up
    in later full searches of their site (`full`: board -> day of the last one)."""
    def before(day, n):
        return (datetime.date.fromisoformat(day[:10]) - datetime.timedelta(days=n)).isoformat()
    keep = {}
    for u, x in roles.items():
        src, last = x.get("source", ""), x.get("last_seen", "")
        board = src.partition(":")[2]
        if src in whole:
            gone = u not in whole[src]
        else:
            gone = last < before(today, LOST_DAYS) or (board in full and last < before(full[board], UNSEEN_DAYS))
        if not gone:
            keep[u] = x
    return keep


def save_roles(name, roles):
    """One role a line, sorted by link, so git stores only the lines that changed."""
    p = os.path.join(STATE, name)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        f.write("{\n" + ",\n".join(json.dumps(u, ensure_ascii=False) + ":" + json.dumps(roles[u], ensure_ascii=False, separators=(",", ":"), sort_keys=True)
                                   for u in sorted(roles)) + "\n}\n")
    os.replace(p + ".tmp", p)


# A system whose sites stop answering at all (iCIMS and Jibe since 17 Dec 2026) used to cost up to an hour a pass, one
# timeout per site. After this many sites in a row with no answer, the rest of that system waits for the next pass.
DEAD_AFTER = 12
NO_ANSWER = collections.Counter()
NO_ANSWER_LOCK = threading.Lock()


def answered(ats, err):
    """Keep count of sites in a row on one system that gave no answer at all (an HTTP error is an answer)."""
    with NO_ANSWER_LOCK:
        if re.match(r"URLError|TimeoutError|ConnectionResetError|RemoteDisconnected", err):
            NO_ANSWER[ats] += 1
        elif not err.startswith(("busy", "no answer")):
            NO_ANSWER[ats] = 0


BUSY_ATS = collections.Counter()  # job-board services that answered 429 this pass, and how often: the rest of their boards wait
# Systems where every employer has its own site: one that turns readers away says little about the others, so it takes three.
# (On 24 Dec 2026 one Eightfold site that always answers 429 was first in line in every pass and kept all 24 from being read.)
OWN_SITES = {"successfactors", "eightfold", "avature", "oracle", "jibe", "icims"}
ASKED = "busy 429 (this site asked to slow down)"


def read_board(seed, seen_urls):
    """read_board_once, keeping count of systems whose sites do not answer."""
    out = read_board_once(seed, seen_urls)
    if seed["ats"] != "workday":
        answered(seed["ats"], out[2])
    return out


def read_board_once(seed, seen_urls):
    """(seed, rows, error). Rows are wanted roles in UK/CA/US; postings not seen before get their detail page read."""
    if seed["ats"] != "workday" and BUSY_ATS[seed["ats"]] >= (3 if seed["ats"] in OWN_SITES else 1):
        return seed, [], "busy 429 (service asked to slow down; left for the next pass)"
    if seed["ats"] != "workday" and NO_ANSWER[seed["ats"]] >= DEAD_AFTER:
        return seed, [], "no answer (this system's sites are not answering; left for the next pass)"
    try:
        # Paging stops at the first page with nothing new, except on a first read and in the weekly full search.
        rows = workday(seed, seen_urls if seed["board"] in SEEN_BOARDS and not FULL_DUE.get(seed["board"]) else None) if seed["ats"] == "workday" else FETCH[seed["ats"]](seed)
    except Busy:
        return seed, [], "busy 429 (left for the next run)"
    except urllib.error.HTTPError as e:
        if e.code == 429:
            BUSY_ATS[seed["ats"]] += 1  # never keep knocking on a service that asks us to slow down
            return seed, [], ASKED
        return seed, [], f"HTTPError {e.code} {str(e)[:80]}".strip()
    except Exception as e:
        return seed, [], f"{type(e).__name__} {getattr(e, 'code', '')} {str(e)[:80]}".strip()
    out, urls = [], set()
    for r in rows:
        if not r["url"] or r["url"] in urls or not crawl.wanted(r["title"]):
            continue
        urls.add(r["url"])
        r["countries"] = crawl.countries(r["locations"], r["hints"])  # [] = somewhere else, ["??"] = cannot tell
        if not r["countries"]:
            continue  # recognisably somewhere else
        if r["url"] not in seen_urls and r.get("_detail") and r["countries"] != ["US"]:
            try:
                time.sleep(WD_PAUSE)
                crawl.detail(r)  # "3 Locations" -> the real places
                r["countries"] = crawl.countries(r["locations"], r["hints"])
            except Exception:
                pass
        if not r["countries"]:
            continue  # the posting itself says somewhere else
        out.append(r)
    return seed, out, ""


def listing(r, first_seen):
    """A role in the SimplifyJobs listings.json shape that alerts/lists.py reads."""
    locs = list(r["locations"])
    named = " ".join(locs)
    for c in r.get("countries") or []:
        if c in NAMES and NAMES[c] not in named:
            locs.append(NAMES[c])  # so the poller can tell the country even when the board only says "Toronto"
    ts = int(datetime.datetime.fromisoformat(first_seen).replace(tzinfo=datetime.timezone.utc).timestamp())
    return {"id": "watch-" + hashlib.sha1(r["url"].encode()).hexdigest()[:12], "company_name": r["company"], "title": r["title"],
            "locations": locs, "url": r["url"], "date_posted": ts, "first_seen": first_seen, "posted": r.get("posted") or "",
            "source": f"{r['ats']}:{r['board']}", "active": True,
            # tags so readers can filter: the apply side keeps its own rules (software, internships, no quant)
            "category": crawl.field(r["title"]), "type": "Internship" if crawl.INTERN.search(r["title"]) else "New Grad", "is_visible": True, "terms": [], "sponsorship": ""}


def main(argv):
    global STATE
    dry = "--dry-run" in argv
    if "--state" in argv:
        STATE = argv[argv.index("--state") + 1]
        os.makedirs(STATE, exist_ok=True)
    wd_every = int(argv[argv.index("--workday-every") + 1]) if "--workday-every" in argv else 0
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    stamp = now.isoformat().replace("+00:00", "")
    boards = load("boards.json", [])
    # Boards found automatically in posting links (tools/companies.py, run daily into the state folder). Companies with an
    # early-career posting in the last 120 days are read like boards.json; the rest like the wide boards (every few hours).
    have = {(b["ats"], b["board"].lower()) for b in boards}
    found_boards = load_state("discovered.json", None)
    if found_boards is None:
        found_boards = load_json(os.path.join(DIR, "..", "companies", "discovered.json"), [])
    for b in found_boards:
        if b["ats"] in FETCH and (b["ats"], b["board"].lower()) not in have:
            have.add((b["ats"], b["board"].lower()))
            boards.append(dict(b, discovered=True, slow=not b.get("recent", True), company=b.get("company") or board_name(b["board"])))
    mac = "--only-workday" in argv
    mine, theirs = (MAC, "") if mac else ("", MAC)
    seen = merge_seen(load_state(f"seen{mine}.json", {"boards": {}, "urls": {}}), load_state(f"seen{theirs}.json", {}))
    status = load_state(f"status{mine}.json", {})
    # The Mac lists only its own finds; GitHub's runner folds them into new.json, the one list everything else reads.
    new = load_state(f"new{mine}.json", []) if mac else merge_new(load_state("new.json", []), load_state(f"new{MAC}.json", []))
    roles = load_state(f"roles{mine}.json", {})
    if mac:
        seen["workday_pass"] = load_state(f"seen{MAC}.json", {}).get("workday_pass", "")  # a few boards read by the runner are not a pass
    today, whole, full, plain = stamp[:10], {}, seen.setdefault("full", {}), seen.setdefault("unplaced", {})
    seen_urls = seen["urls"]
    SEEN_BOARDS.update(seen["boards"])
    results = []
    if "--only-workday" in argv:  # Veer's Mac: only Workday needs a home connection; the rest is read from GitHub
        boards = [b for b in boards if b["ats"] == "workday"]
    if "--skip-workday" in argv:
        boards = [b for b in boards if b["ats"] != "workday"]
    other = [b for b in boards if b["ats"] != "workday" and not b.get("slow")]
    slow_other = [dict(b, wide=True) for b in boards if b["ats"] != "workday" and b.get("slow")]
    # Systems read by keyword search (several requests a board) are read at most every SEARCH_EVERY minutes each,
    # so the 15-minute passes stay short and polite; the one-request boards (Greenhouse, Lever...) are read every pass.
    last = seen.setdefault("last_read", {})
    due = (now - datetime.timedelta(minutes=SEARCH_EVERY)).isoformat().replace("+00:00", "")
    slow_due = {a: (now - datetime.timedelta(minutes=m)).isoformat().replace("+00:00", "") for a, m in ATS_EVERY.items()}
    other = [b for b in other if b["ats"] not in SEARCHED or last.get(b["board"], "") <= slow_due.get(b["ats"], due)]
    if "--only-workday" not in argv:
        have = {(b["ats"], b["board"].lower()) for b in boards if not b.get("slow")}
        wide_due = (now - datetime.timedelta(minutes=WIDE_EVERY)).isoformat().replace("+00:00", "")
        wide = [dict(b, wide=True) for b in slow_other + load("wide_boards.json", []) if (b["ats"], b["board"].lower()) not in have
                and last.get(b["board"], "") <= wide_due]
        other += sorted(wide, key=lambda b: last.get(b["board"], ""))[:WIDE_PER_PASS]
    # The one-request boards first, then the searched sites, the ones read longest ago first, until their time is up.
    other.sort(key=lambda b: (b["ats"] in SEARCHED, last.get(b["board"], "") if b["ats"] in SEARCHED else ""))
    search_began = []

    def left(seed):
        if seed["ats"] not in SEARCHED:
            return False
        search_began.append(time.time())
        return search_began[-1] > search_began[0] + 60 * SEARCH_MINUTES

    with cf.ThreadPoolExecutor(6) as pool:  # 6 at a time: ~1,300 boards over a few minutes, spread over 5 services
        for out in pool.map(lambda s: None if left(s) else read_board(s, seen_urls), other):
            if out is None:
                continue
            seed, rows, err = out
            results.append(out)
            if (seed["ats"] in SEARCHED and err == ASKED) or (  # to the back of the line, so it cannot hold up the others
                    (seed["ats"] in SEARCHED or seed.get("wide")) and not err.startswith(("busy", "no answer"))):  # a site that errors also waits
                last[seed["board"]] = stamp
    # Workday boards one at a time, the ones tried longest ago first, so a board that keeps answering 429 goes to the back
    # of the queue instead of blocking the rest (sorting by the last good read kept those few at the front of every run).
    if "busy" not in seen:  # first run of this version: sites whose last read was a 429 count as turning runners away
        seen["busy"] = {b: 2 for b, v in status.items() if v.startswith("error busy")}
    tried, streak = seen.setdefault("last_try", {}), seen["busy"]
    slow_due = (now - datetime.timedelta(minutes=WIDE_EVERY)).isoformat().replace("+00:00", "")
    deep = seen.setdefault("last_deep", {})
    deep_due = (now - datetime.timedelta(minutes=WD_DEEP_EVERY)).isoformat().replace("+00:00", "")
    wd = sorted((b for b in boards if b["ats"] == "workday" and (not b.get("slow") or last.get(b["board"], "") <= slow_due)),
                key=lambda b: tried.get(b["board"]) or seen.get("last_read", {}).get(b["board"], ""))
    full_due = (now - datetime.timedelta(days=WD_FULL_EVERY)).date().isoformat()
    last_wd = seen.get("workday_pass", "")
    if wd_every and last_wd and last_wd > (now - datetime.timedelta(minutes=wd_every)).isoformat().replace("+00:00", ""):
        print(f"Workday boards: last pass {last_wd}, next one due after {wd_every} minutes")
        wd = []
    for b in wd:
        DEEP_DUE[b["board"]] = deep.get(b["board"], "") <= deep_due
        FULL_DUE[b["board"]] = DEEP_DUE[b["board"]] and full.get(b["board"], "") <= full_due
    # Workday sites live on a few dozen shared hosts (wd1, wd3, wd5...). Each host is read one board at a time with a pause,
    # and at most WD_HOSTS hosts at once, so no host sees more than one request every WD_PAUSE seconds from here.
    groups = collections.defaultdict(list)
    for b in wd:
        groups[b["board"].split("/")[0].split(".")[-1]].append(b)
    wd_deadline = time.time() + 60 * (int(argv[argv.index("--workday-minutes") + 1]) if "--workday-minutes" in argv else 25)
    lock = threading.Lock()
    tally = {"all_busy": 0, "ok": 0}
    host_busy, reading, wd_results = collections.Counter(), set(), []
    waited = lambda host: tried.get(groups[host][0]["board"]) or last.get(groups[host][0]["board"], "")

    def next_board():
        """The board that has waited longest, on a host nobody is reading. Until 25 Dec 2026 the hosts were taken whole,
        biggest first, so the time ran out before the small ones (wd103, wd115, wd504...) and 108 sites were never read."""
        with lock:
            if time.time() > wd_deadline or tally["all_busy"] >= WD_MAX_BUSY:
                return None, None  # the boards left are first in line next time
            free = [h for h in groups if groups[h] and h not in reading and host_busy[h] < WD_GIVE_UP]
            if not free:
                return None, None  # every host left has its own reader already
            host = min(free, key=waited)
            reading.add(host)
            return host, groups[host].pop(0)

    def read_hosts(_):
        while True:
            host, seed = next_board()
            if not host:
                return
            known_busy = streak.get(seed["board"], 0) >= 2  # this site turns readers away on its own; it says nothing about the rest
            was_deep = DEEP_DUE.get(seed["board"]) or seed["board"] not in SEEN_BOARDS
            seed, rows, err = read_board(seed, seen_urls)
            was_deep = was_deep and not any(r.get("_partial") for r in rows)
            with lock:
                reading.discard(host)
                tried[seed["board"]] = stamp
                if err.startswith("busy"):
                    streak[seed["board"]] = streak.get(seed["board"], 0) + 1
                    tally["all_busy"] += 1
                    host_busy[host] += not known_busy
                else:
                    streak.pop(seed["board"], None)
                    tally["ok"] += 1
                    host_busy[host] = 0
                if not err:
                    last[seed["board"]] = stamp
                    if was_deep:
                        deep[seed["board"]] = stamp
                wd_results.append((dict(seed, full=was_deep and FULL_DUE.get(seed["board"], True) and not any(r.get("_cut") for r in rows)), rows, err))

    with cf.ThreadPoolExecutor(WD_HOSTS) as pool:
        list(pool.map(read_hosts, range(WD_HOSTS)))
    results.extend(wd_results)
    if any(groups.values()):
        print(f"Workday boards: {len(wd_results)} read, {sum(map(len, groups.values()))} left for the next run")
    wd_ok = tally["ok"]
    if wd_ok:
        seen["workday_pass"] = stamp  # a pass refused outright (429s) does not count, so another reader may try
    found = []
    wide_names = {b["board"] for b in other if b.get("wide")}
    for seed, rows, err in results:
        board = seed["board"]
        status[board] = f"error {err}" if err else f"ok {len(rows)}"
        if err:
            print(f"{board}\t{status[board]}")
            continue
        seen.setdefault("answered", {})[board] = today  # unlike last_read, never set by a read that failed (tools/health.py reads it)
        here = update_roles(roles, seed, rows, seen_urls, today)
        if seed["ats"] in WHOLE_BOARD:
            whole[f"{seed['ats']}:{board}"] = here
        elif seed["ats"] != "workday" or seed.get("full"):
            full[board] = today
        baseline = board not in seen["boards"]
        # Until 24 Dec 2026 roles whose place could not be told ("Remote", "2 Locations") were dropped here. The ones already
        # up when a board is next read are old news: they go to roles.json, and only later ones count as new.
        first_plain = board not in plain
        plain.setdefault(board, today)
        if baseline:
            seen["boards"][board] = stamp[:10]
        for r in rows:
            if r["url"] in seen_urls:
                continue
            seen_urls[r["url"]] = stamp[:10]
            if not baseline and not (first_plain and r["countries"] == ["??"]):
                found.append(listing(r, stamp))
        if board not in wide_names or rows:  # ~1,200 wide boards a pass: only the ones with roles are printed
            print(f"{board}\t{status[board]}{' (first read: recorded as seen)' if baseline else ''}")
    cutoff = (now - datetime.timedelta(days=KEEP_DAYS)).isoformat()
    new = [x for x in merge_new(found, new) if x.get("first_seen", "") >= cutoff[:19]]
    roles = prune_roles(roles, whole, full, today)
    # Links are remembered so a role is never reported twice; one long gone need not be (the file would pass GitHub's limit in a year or two).
    forget = (now - datetime.timedelta(days=FORGET_DAYS)).date().isoformat()
    seen["urls"] = seen_urls = {u: d for u, d in seen_urls.items() if d >= forget or u in roles}
    for x in found:
        print(f"NEW\t{x['company_name']}\t{x['title']}\t{'/'.join(x['locations'])}\t{x['url']}")
    bad = [b for b, _, e in results if e]
    print(json.dumps({"boards": len(results), "failed": len(bad), "new": len(found), "listed": len(new), "open": len(roles)}))
    if not dry:
        if mac:  # only what the Mac reads: the rest is in the runner's copy
            wd_boards = {b["board"] for b in boards}
            for part in ("boards", "last_read", "last_deep", "full", "unplaced", "answered"):
                seen[part] = {k: v for k, v in (seen.get(part) or {}).items() if k in wd_boards}
            seen["urls"] = {u: d for u, d in seen_urls.items() if ".myworkdayjobs.com/" in u}
        save_state(f"seen{mine}.json", seen)
        save_state(f"status{mine}.json", status)
        save_state(f"new{mine}.json", new)
        save_roles(f"roles{mine}.json", roles)
    # Exit 3: Workday read nothing on this connection. The GitHub workflow then moves to a fresh runner (another address).
    return 3 if wd and not wd_ok else 0


if __name__ == "__main__":
    code = main(sys.argv[1:])
    if code == 0 and "--only-workday" in sys.argv and "--dry-run" not in sys.argv:  # the Mac also reads the Mum tab's Workday boards
        try:
            sys.path.insert(0, os.path.join(HERE, "mum"))
            import workday as mum_workday
            mum_workday.run(STATE)
        except Exception as e:  # never at the cost of the watcher itself
            print(f"Mum tab: {type(e).__name__} {e}")
    sys.exit(code)
