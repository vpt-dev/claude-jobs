#!/usr/bin/env python3
"""Find career sites on the hiring systems watch.py learned in Dec 2026 and add them to data/watch/boards.json.

Usage: python3 tools/ats_boards.py [--site site] [--dry-run]

Reads every posting link on the board (site/data.js), works out which system and which company site it points to
(Oracle, iCIMS Jibe, classic iCIMS, Eightfold, SuccessFactors, UKG, BambooHR, Rippling), and appends the sites
boards.json does not list yet, highest priority first: big tech and quant firms, then the companies with the most
early-career postings, then the best paid. Existing lines are never changed or reordered. Run it again after a
refresh to pick up new companies.
"""
import collections
import json
import os
import re
import sys
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOARDS = os.path.join(ROOT, "data", "watch", "boards.json")
EIGHTFOLD = {"apply.careers.microsoft.com": "apply.careers.microsoft.com|microsoft.com", "careers.qualcomm.com": "qualcomm.eightfold.ai|qualcomm.com",
             "explore.jobs.netflix.net": "explore.jobs.netflix.net|netflix.com"}


def board_of(url):
    """(ats, board) for a posting link on one of the systems above, else None."""
    p = urllib.parse.urlparse(url or "")
    h, path, q = p.netloc.lower(), p.path, p.query
    m = re.match(r"/hcmUI/CandidateExperience/[a-z-]+/sites/([^/]+)/", path)
    if h.endswith("oraclecloud.com") and m:
        return "oracle", f"{h}/{m.group(1)}"
    if re.search(r"(^|&)icims=1", q) and re.match(r"/jobs/\d+", path):
        return "jibe", h
    if h.endswith(".icims.com") and re.match(r"/jobs/\d+", path):
        return "icims", h
    if h.endswith(".eightfold.ai"):
        return "eightfold", f"{h}|{h.split('.')[0]}.com"
    if h in EIGHTFOLD:
        return "eightfold", EIGHTFOLD[h]
    if "ats=successfactors" in q or (re.match(r"/job/[^/]+/\d{6,}/?$", path) and not h.endswith(("icims.com", "oraclecloud.com"))):
        return "successfactors", h
    m = re.match(r"/([A-Z0-9]+)/JobBoard/([0-9a-f-]{36})/", path)
    # UKG reader answers 404/403 from GitHub (17 Dec): off until fixed.
    if False and m and (h.endswith("ultipro.com") or h.endswith("ultipro.ca") or h.endswith("ukg.net")):
        return "ukg", f"{h}/{m.group(1)}/{m.group(2)}"
    if h.endswith(".bamboohr.com") and h.split(".")[0] not in ("www", "api"):
        return "bamboohr", h.split(".")[0]
    m = re.match(r"/([a-z0-9-]+)/jobs/", path)
    if h == "ats.rippling.com" and m:
        return "rippling", m.group(1)
    return None


def main(argv):
    site = argv[argv.index("--site") + 1] if "--site" in argv else os.path.join(ROOT, "site")
    s = open(os.path.join(site, "data.js"), encoding="utf-8").read()
    jobs = json.loads(s[s.index("window.JOBS=") + 12:].rstrip().rstrip(";"))
    names, count, tier, pay = collections.defaultdict(collections.Counter), collections.Counter(), {}, collections.Counter()
    for r in jobs:
        b = board_of(r[6])
        if not b:
            continue
        names[b][r[0]] += 1
        count[b] += 1
        tier[b] = tier.get(b) or r[10]
        try:
            pay[b] = max(pay[b], int((r[8] or {}).get("annual") or 0) if isinstance(r[8], dict) else 0)
        except (TypeError, ValueError):
            pass
    boards = json.load(open(BOARDS, encoding="utf-8"))
    have = {(b["ats"], b["board"]) for b in boards}
    jibe_cos = {names[b].most_common(1)[0][0] for b in names if b[0] == "jibe"}
    new = []
    for b in sorted(names, key=lambda b: (not tier.get(b), -count[b], -pay[b], b)):
        company = names[b].most_common(1)[0][0]
        if b in have or (b[0] == "icims" and company in jibe_cos):
            continue  # a company with a Jibe site is read there; its classic iCIMS site lists the same roles
        new.append({"company": company, "ats": b[0], "board": b[1]})
    print(json.dumps(collections.Counter(b["ats"] for b in new)), len(new), "new boards")
    for b in new[:25]:
        print(" ", b["ats"], b["board"], "-", b["company"])
    if "--dry-run" not in argv and new:
        with open(BOARDS, "w", encoding="utf-8") as f:
            json.dump(boards + new, f, indent=1, ensure_ascii=False)
            f.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
