"""The Workday part of the Mum tab, read from the Mac: Workday turns GitHub's machines away but answers a home connection.

watch.py calls run() at the end of a pass on the Mac (--only-workday). It reads a few boards, one at a time and slowly,
employers around the towns first and then the longest unread, and keeps the roles in mum_workday.json on the watch-data
branch, where collect.py picks them up. It stops for this pass as soon as Workday says it is busy.
"""
import json
import os
import sys
import time
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "mum"), os.path.join(ROOT, "tools")]
MINUTES = 3
TERMS = ("accounts payable", "accounting", "billing")
FOUND = "https://raw.githubusercontent.com/vpt-dev/claude-jobs/mum-data/found.json"


def queue(state_dir, saved, C):
    disc = os.path.join(state_dir, "discovered.json")
    local = json.load(open(os.path.join(ROOT, "mum", "local_boards.json"), encoding="utf-8")) + C.S["extra_boards"]
    try:
        found = C.crawl.get(FOUND, tries=1)
    except Exception:  # the list of local employers is enough to go on
        found = []
    first = {s["ats"] + ":" + s["board"]: s for s in local + found}
    # A board known to hire only outside the US is left out.
    away = {s["ats"] + ":" + s["board"] for s in (json.load(open(disc, encoding="utf-8")) if os.path.exists(disc) else []) if s.get("countries") and "US" not in s["countries"]}
    every = {k: s for k, s in C.boards(disc if os.path.exists(disc) else None, first).items() if s["ats"] == "workday" and (k in first or k not in away)}
    read = lambda k: saved.get(k, {}).get("read", 0)
    day = 86400
    # An employer from the first group comes round again after a day; the rest fill the time in between.
    return sorted(every.items(), key=lambda kv: (0 if kv[0] in first and read(kv[0]) < time.time() - day else 1, read(kv[0]), kv[0]))


def run(state_dir, minutes=MINUTES):
    import collect as C
    path = os.path.join(state_dir, "mum_workday.json")
    saved = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    terms, C.S["board_searches"] = C.S["board_searches"], TERMS
    until, n = time.time() + 60 * minutes, 0
    try:
        for key, seed in queue(state_dir, saved, C):
            if time.time() > until:
                break
            try:
                saved[key] = {"read": int(time.time()), "jobs": C.read_board(seed)}
                n += 1
            except C.watch.Busy:
                break
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    break
                saved[key] = {"read": int(time.time()), "jobs": []}  # gone or moved
            except Exception:
                saved[key] = {"read": int(time.time()), "jobs": saved.get(key, {}).get("jobs", [])}
    finally:
        C.S["board_searches"] = terms
    with open(path, "w", encoding="utf-8") as f:
        json.dump(saved, f, ensure_ascii=False, separators=(",", ":"))
    print(f"Mum tab: {n} Workday boards read, {sum(len(b['jobs']) for b in saved.values())} roles kept from {len(saved)}")
