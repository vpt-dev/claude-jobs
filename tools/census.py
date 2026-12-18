#!/usr/bin/env python3
"""Company census: read every known careers board once a week and record whether the company has at least one tech or
analyst role (any level) in the UK, US or Canada.

Boards come from data/watch/boards.json, data/watch/wide_boards.json, data/companies/extra_boards.json, seeds.json
and, in the --state folder, discovered.json and cc_boards.json (tools/cc_boards.py: every board the Common Crawl index
has seen). Results go to census.json in the --state folder:

  {"greenhouse|stripe": {"company": "Stripe", "ats": "greenhouse", "board": "stripe", "jobs": 412, "tech": 260,
                         "tech_cc": {"US": 180, "UK": 20, "CA": 12}, "checked": "2026-12-18", "error": ""}}

tools/companies.py adds every company with tech_cc in the UK, US or Canada to the company list, and gives its board
to the watcher. A run reads boards never checked first, then the ones checked longest ago (each about every
RECHECK_DAYS), until --minutes runs out, saving as it goes. A service that answers 429 is left alone for the rest of
the run. Workday is not read here: it refuses automated readers (see career-site-watcher notes).

Usage: python3 tools/census.py --state DIR [--minutes 45] [--workers 16]
"""
import collections
import concurrent.futures
import datetime
import itertools
import json
import os
import re
import sys
import threading
import time
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import crawl  # noqa: E402
import places  # noqa: E402

RECHECK_DAYS = 7
PER_SERVICE = 4   # boards read at once per job system (Greenhouse answered 429 to 16 at once)
MAX_429 = 12
RETRY_FAILED_DAYS = 2
WANTED = ("UK", "US", "CA")
SKIP_ATS = {"workday", "amazon", "apple", "google", "tiktok", "meta", "tesla", "avature", "taleo", "jobvite", "dayforce",
            # Multi-page HTML or search readers (minutes per board). Their few hundred boards are big employers that are
            # already in boards.json and watched; reading them here held up the thousands of one-request boards.
            "oracle", "icims", "jibe", "eightfold", "successfactors", "ukg"}
# One request per board: titles and places only. (The watcher's readers also fetch descriptions; not needed here.)


def greenhouse(s):
    d = crawl.get(f"https://boards-api.greenhouse.io/v1/boards/{s['board']}/jobs")
    return [crawl.job(s, j.get("title", ""), [(j.get("location") or {}).get("name", "")], j.get("absolute_url", ""),
                      hints=[o.get("location") or o.get("name") for o in j.get("offices") or []]) for j in d.get("jobs", [])]


def smartrecruiters(s):
    out, off = [], 0
    while off < 1000:
        d = crawl.get(f"https://api.smartrecruiters.com/v1/companies/{s['board']}/postings?limit=100&offset={off}")
        for j in d.get("content", []):
            l = j.get("location") or {}
            out.append(crawl.job(s, j.get("name", ""), [", ".join(x for x in [l.get("city"), l.get("region")] if x)], "",
                                 hints=["iso:" + l["country"]] if l.get("country") else ()))
            if not s.get("_name") and (j.get("company") or {}).get("name"):
                s["_name"] = j["company"]["name"]
        off += 100
        if off >= d.get("totalFound", 0):
            break
    return out


def workable(s):
    d = crawl.get(f"https://apply.workable.com/api/v1/widget/accounts/{s['board']}")
    if d.get("name"):
        s["_name"] = d["name"]
    out = []
    for j in d.get("jobs", []):
        out.append(crawl.job(s, j.get("title", ""), [", ".join(x for x in [j.get("city"), j.get("state")] if x)], "",
                             hints=[j.get("country")]))
    return out


READ = dict(crawl.FETCH, greenhouse=greenhouse, smartrecruiters=smartrecruiters, workable=workable)


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def universe(state):
    seen, out = set(), []
    lists = [os.path.join(ROOT, "data", "watch", "boards.json"), os.path.join(ROOT, "seeds.json"),
             os.path.join(state, "discovered.json"), os.path.join(ROOT, "data", "watch", "wide_boards.json"),
             os.path.join(ROOT, "data", "companies", "extra_boards.json"), os.path.join(state, "cc_boards.json")]
    for p in lists:
        for b in load(p, []):
            if not isinstance(b, dict) or b.get("ats") not in READ or b["ats"] in SKIP_ATS or not b.get("board"):
                continue
            k = f"{b['ats']}|{b['board'].lower()}"
            if k not in seen:
                seen.add(k)
                out.append({"company": b.get("company") or b["board"], "ats": b["ats"], "board": b["board"], "key": k})
    return out


def count(rows):
    jobs, tech, cc = len(rows), 0, collections.Counter()
    for r in rows:
        if not crawl.TECH.search(r.get("title") or ""):
            continue
        tech += 1
        for c in places.countries(r.get("locations") or [], r.get("hints") or []):
            if c in WANTED:
                cc[c] += 1
    return jobs, tech, dict(cc)


def main(argv):
    state = argv[argv.index("--state") + 1] if "--state" in argv else os.path.join(ROOT, "data", "companies")
    minutes = float(argv[argv.index("--minutes") + 1]) if "--minutes" in argv else 45
    workers = int(argv[argv.index("--workers") + 1]) if "--workers" in argv else 16
    stop = time.time() + minutes * 60
    path = os.path.join(state, "census.json")
    census = load(path, {})
    today = datetime.date.today()
    fresh = (today - datetime.timedelta(days=RECHECK_DAYS)).isoformat()
    retry = (today - datetime.timedelta(days=RETRY_FAILED_DAYS)).isoformat()
    todo = []
    for b in universe(state):
        c = census.get(b["key"])
        if c is None:
            todo.append(("", b))
        elif c.get("error") and c.get("checked", "") <= retry and not c["error"].startswith("gone"):
            todo.append((c["checked"], b))
        elif c.get("checked", "") <= fresh:
            todo.append((c["checked"], b))
    todo.sort(key=lambda t: t[0])
    # Take the job systems in turn, so the workers are spread across services instead of queueing at one of them.
    lanes = collections.defaultdict(list)
    for t in todo:
        lanes[t[1]["ats"]].append(t)
    todo = [t for group in itertools.zip_longest(*lanes.values()) for t in group if t]
    print(f"{len(todo)} boards due of {len(census)} in the census", flush=True)
    busy = collections.Counter()
    lock, save_lock = threading.Lock(), threading.Lock()
    done = [0]

    def save():
        with lock:
            snap = dict(census)
        with save_lock, open(path + ".tmp", "w", encoding="utf-8") as f:
            f.write("{\n" + ",\n".join(json.dumps(k) + ": " + json.dumps(v, ensure_ascii=False) for k, v in sorted(snap.items())) + "\n}\n")
            f.close()
            os.replace(path + ".tmp", path)

    gates = collections.defaultdict(lambda: threading.Semaphore(PER_SERVICE))
    pause_until = collections.defaultdict(float)

    def one(b):
        ats = b["ats"]
        if time.time() > stop or busy[ats] >= MAX_429:
            return
        seed = {"company": b["company"], "ats": ats, "board": b["board"]}
        err = ""
        with gates[ats]:
            wait = pause_until[ats] - time.time()
            if wait > 0:
                time.sleep(wait)
            try:
                rows = READ[ats](seed)
            except urllib.error.HTTPError as e:
                rows = None
                if e.code == 429:
                    with lock:
                        busy[ats] += 1
                        # Back off the whole service for a while, longer each time it asks; give up on it for this run
                        # after MAX_429 asks.
                        pause_until[ats] = time.time() + 30 * busy[ats]
                    return  # not recorded: try again next run
                err = f"gone {e.code}" if e.code in (404, 410) else f"http {e.code}"
            except Exception as e:  # one broken board must not stop the census
                rows, err = None, f"{type(e).__name__}: {str(e)[:80]}"
        old = census.get(b["key"], {})
        rec = {"company": seed.get("_name") or old.get("company") or b["company"], "ats": b["ats"], "board": b["board"],
               "checked": today.isoformat(), "error": err}
        if rows is not None:
            rec["jobs"], rec["tech"], rec["tech_cc"] = count(rows)
            if rec["tech_cc"]:
                rec["last_tech"] = today.isoformat()
        elif old.get("last_tech"):
            rec["last_tech"] = old["last_tech"]
        with lock:
            census[b["key"]] = rec
            done[0] += 1
            n = done[0]
        if n % 500 == 0:
            save()
            print(f"{n} read, busy: {dict(busy)}", flush=True)

    with concurrent.futures.ThreadPoolExecutor(workers) as ex:
        list(ex.map(one, [b for _, b in todo]))
    save()
    ok = [v for v in census.values() if not v.get("error")]
    hit = [v for v in ok if v.get("tech_cc")]
    left = len(todo) - done[0]
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"left={left}\nread={done[0]}\n")
    print(json.dumps({"read_this_run": done[0], "still_due": left, "in_census": len(census), "readable": len(ok),
                      "with_tech_roles_in_uk_us_ca": len(hit), "busy": dict(busy),
                      "by_ats": collections.Counter(v["ats"] for v in hit)}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
