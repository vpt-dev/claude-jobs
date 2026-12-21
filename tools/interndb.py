#!/usr/bin/env python3
"""InternDB (interndb.io): find the careers boards of the employers it lists that we do not watch yet.

InternDB is a review site: students write up internships they did (pay, interview steps) at about 1,300 employers,
mostly in Canada and the US. It has no job postings (its pages are /companies, /companies/<name>, /reviews, /about-us),
so there is nothing to read as a feed. What it does have is a list of employers known to take tech interns, and some
of those have never shown up in a list, alert or board we read. Once a week this:

  1. reads the list (one request: api.interndb.io/api/v1/companies; the site's robots.txt allows everything),
  2. for each employer, guesses its board address on Greenhouse, Lever and Ashby and skips the ones already known
     (boards.json, seeds.json, discovered.json, wide_boards.json, extra_boards.json, cc_boards.json, census.json),
  3. asks the job system whether the unknown ones exist and have at least one posting. A Greenhouse board must also
     carry the employer's name. Lever and Ashby do not name the employer, so only long, distinctive names are tried there,
  4. writes the boards found to interndb_boards.json in the --state folder (same shape as cc_boards.json). The census
     (tools/census.py) reads each one; an employer with a tech or analyst role in the UK, US or Canada then joins the
     company directory and its board goes to the watcher (tools/companies.py).

interndb.json in the same folder keeps what was tried (retried after RETRY_DAYS) and lists the employers that are
neither in the company directory nor found here, most reviewed first: those sit on systems that cannot be guessed
(Workday, Taleo, their own site) and need their careers site adding by hand.

Usage: python3 tools/interndb.py --state DIR [--max N] [--offline FILE]
  --max N         probe at most N employers this run (the rest wait for the next run)
  --offline FILE  read the company list from FILE instead of the site
"""
import concurrent.futures
import datetime
import json
import os
import re
import sys
import time
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import census  # noqa: E402  (universe(): every board already known)
import companies  # noqa: E402  (key(): the company directory's name matching)
import crawl  # noqa: E402

LIST = "https://api.interndb.io/api/v1/companies?q=&sortBy=mostReviews"
RETRY_DAYS = 30
WORKERS = 4
# Lever and Ashby boards carry no employer name, so a short or everyday word could be someone else's board.
MIN_UNNAMED = 8
GENERIC = {"confidential", "stealth", "frontier", "centauri", "infotech", "discover", "continental", "guardian", "interstate",
           "symphony", "catalyst", "momentum", "paramount", "keystone", "pinnacle", "national", "american", "universal"}
LEGAL = re.compile(r"\b(inc|incorporated|ltd|limited|llc|llp|plc|corp|corporation|co|company)\b\.?$")


def words(name):
    s = re.sub(r"[^a-z0-9 ]", "", (name or "").lower().replace("&", " and ").replace("-", " "))
    s = LEGAL.sub("", s.strip()).strip()
    return s.split()


def addresses(name):
    """Board addresses worth asking for, most trustworthy first: "greenhouse:hubspot", "lever:credit-karma" ..."""
    w = words(name)
    flat, dashed = "".join(w), "-".join(w)
    if len(flat) < 3:
        return []
    out = ["greenhouse:" + flat]
    if len(flat) >= MIN_UNNAMED and flat not in GENERIC:
        for ats in ("ashby", "lever"):
            out.append(f"{ats}:{flat}")
            if dashed != flat:
                out.append(f"{ats}:{dashed}")
    return out


def same_name(a, b):
    """Whether a board's own name is this employer ("Coursera" / "Coursera, Inc.", "Fidelity" / "Fidelity Investments";
    not "Check" / "Checkr")."""
    a, b = words(a), words(b)
    if not a or not b:
        return False
    short, long = sorted((a, b), key=len)
    return long[:len(short)] == short or "".join(a) == "".join(b)


def exists(company, addr, get=None):
    """True if the board is there and is this employer's, False if not, None if the job system could not be asked."""
    get = get or crawl.get
    ats, board = addr.split(":", 1)
    try:
        if ats == "greenhouse":
            if not same_name((get(f"https://boards-api.greenhouse.io/v1/boards/{board}") or {}).get("name", ""), company):
                return False
            return bool((get(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs") or {}).get("jobs"))
        if ats == "lever":
            return bool(get(f"https://api.lever.co/v0/postings/{board}?mode=json&limit=1"))
        if ats == "ashby":
            return bool((get(f"https://api.ashbyhq.com/posting-api/job-board/{board}") or {}).get("jobs"))
    except urllib.error.HTTPError as e:
        return False if e.code in (400, 404, 410) else None
    except Exception:
        return None
    return False


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def known_boards(state):
    known = {b["key"] for b in census.universe(state)}
    known |= set(load(os.path.join(state, "census.json"), {}))
    return known


def in_directory(name, dir_keys):
    """The directory spells names its own way ("HubSpot" is there as "Hubspotjobs", "Loblaw" as "Loblaw Companies")."""
    k = companies.key(name)
    if k in dir_keys:
        return True
    return len(k) >= 6 and any(d.startswith(k) for d in dir_keys)


def run(state, rows, limit=None, get=None, today=None, pause=0.2):
    today = today or datetime.date.today()
    saved = load(os.path.join(state, "interndb.json"), {})
    tried = saved.get("tried", {})
    found = {f"{b['ats']}|{b['board'].lower()}": b for b in load(os.path.join(state, "interndb_boards.json"), [])}
    known = known_boards(state) | set(found)
    recent = (today - datetime.timedelta(days=RETRY_DAYS)).isoformat()
    plan, has_board = [], set()
    for r in rows:
        name = (r.get("name") or "").strip()
        todo = []
        for addr in addresses(name):
            if addr.replace(":", "|") in known:
                has_board.add(name)  # already read by the census or the watcher
                todo = []
                break
            if tried.get(addr, "") < recent:
                todo.append(addr)
        if todo and name not in has_board:
            plan.append((name, todo))
    if limit is not None:
        plan = plan[:limit]

    def one(item):
        name, todo = item
        asked = []
        for addr in todo:
            ok = exists(name, addr, get)
            asked.append((addr, ok))
            if pause:
                time.sleep(pause)
            if ok:
                break
        return name, asked

    new = 0
    with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
        for name, asked in pool.map(one, plan):
            for addr, ok in asked:
                if ok is None:
                    continue  # the job system did not answer: ask again next run
                tried[addr] = today.isoformat()
                if ok:
                    ats, board = addr.split(":", 1)
                    found[f"{ats}|{board}"] = {"company": name, "ats": ats, "board": board, "seen": today.isoformat(), "source": "interndb"}
                    has_board.add(name)
                    new += 1
    has_board |= {b["company"] for b in found.values()}
    dir_keys = {companies.key(c.get("company", "")) for c in load(os.path.join(state, "companies.json"), [])}
    unmatched = []
    for r in rows:
        name = (r.get("name") or "").strip()
        if not name or name in has_board or in_directory(name, dir_keys):
            continue
        stats = r.get("countryStats") or {}
        where = "/".join(c for c in ("Canada", "US") if (stats.get(c) or {}).get("reviewCount"))
        unmatched.append({"company": name, "reviews": r.get("reviewCount") or 0, "reviewed_in": where})
    unmatched.sort(key=lambda u: (-u["reviews"], u["company"].lower()))
    boards = sorted(found.values(), key=lambda b: (b["ats"], b["board"]))
    with open(os.path.join(state, "interndb_boards.json"), "w", encoding="utf-8") as f:
        f.write("[\n" + ",\n".join(json.dumps(b, ensure_ascii=False) for b in boards) + "\n]\n")
    summary = {"updated": today.isoformat(), "companies": len(rows), "probed_this_run": len(plan), "boards_found": len(boards),
               "new_this_run": new, "not_covered": len(unmatched)}
    with open(os.path.join(state, "interndb.json"), "w", encoding="utf-8") as f:
        json.dump(dict(summary, unmatched=unmatched, tried=dict(sorted(tried.items()))), f, ensure_ascii=False, indent=0)
    return summary


def main(argv):
    state = argv[argv.index("--state") + 1] if "--state" in argv else os.path.join(ROOT, "data", "companies")
    limit = int(argv[argv.index("--max") + 1]) if "--max" in argv else None
    rows = load(argv[argv.index("--offline") + 1], None) if "--offline" in argv else crawl.get(LIST)
    if not isinstance(rows, list) or len(rows) < 100:
        raise SystemExit("InternDB company list missing or too short: nothing changed")
    print(json.dumps(run(state, rows, limit)), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
