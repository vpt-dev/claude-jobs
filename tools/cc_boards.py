#!/usr/bin/env python3
"""Find every company careers board on the open web, from the Common Crawl URL index (index.commoncrawl.org).

Common Crawl visits billions of pages a month. Its index can be asked for every URL it saw under a job-system host
(boards.greenhouse.io/*, jobs.lever.co/*, *.myworkdayjobs.com ...). Each URL names a company's board, so the set of
boards seen is close to every company that uses those systems, not only the ones that showed up in a list we read.

Writes cc_boards.json (one {"company", "ats", "board", "seen"} per board) to the --state folder, merging with what an
earlier run found, so a run cut short by the time limit still adds what it got. tools/census.py then reads each board
to see whether it has tech or analyst roles in the UK, US or Canada; tools/companies.py lists those companies.

Usage: python3 tools/cc_boards.py --state DIR [--minutes 320] [--crawls 2]
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import companies  # noqa: E402  (board_of: the same link parser the company directory uses)

INDEX = "https://index.commoncrawl.org"
UA = "claude-jobs board census (github.com/vpt-dev/claude-jobs)"
# (url pattern for the index, what it finds). "*.x" asks for every subdomain of x.
QUERIES = [
    ("boards.greenhouse.io/*", "greenhouse"), ("job-boards.greenhouse.io/*", "greenhouse"),
    ("jobs.lever.co/*", "lever"), ("jobs.ashbyhq.com/*", "ashby"),
    ("jobs.smartrecruiters.com/*", "smartrecruiters"), ("careers.smartrecruiters.com/*", "smartrecruiters"),
    ("apply.workable.com/*", "workable"), ("*.recruitee.com", "recruitee"), ("*.bamboohr.com", "bamboohr"),
    ("ats.rippling.com/*", "rippling"), ("*.myworkdayjobs.com", "workday"),
    ("*.icims.com", "icims"),
]
NOT_A_BOARD = re.compile(r"^(www|api|app|help|support|status|static|cdn|assets|blog|docs|marketing|careers|jobs|embed|"
                         r"login|signin|auth|admin|demo|test|sandbox|static\d*)$", re.I)


def get(url, tries=6):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return ""  # "no captures" for this pattern in this crawl
            if e.code not in (429, 500, 502, 503, 504) or i == tries - 1:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if i == tries - 1:
                raise
        time.sleep(10 * (i + 1))  # the index is a shared free service: back off hard when it is busy


def board(url, ats):
    if ats == "bamboohr":
        h = urllib.parse.urlparse(url).netloc.lower().split(":")[0]
        sub = h[: -len(".bamboohr.com")] if h.endswith(".bamboohr.com") else ""
        return ("bamboohr", sub) if sub and "." not in sub and not NOT_A_BOARD.match(sub) else None
    if ats == "rippling":
        seg = [s for s in urllib.parse.urlparse(url).path.split("/") if s]
        if seg and re.fullmatch(r"[a-z]{2}-[A-Z]{2}", seg[0]):
            seg = seg[1:]
        return ("rippling", seg[0].lower()) if seg and seg[0] not in ("api", "static") else None
    b = companies.board_of(url)
    if not b or b[0] != ats:
        return None
    if ats in ("recruitee", "icims") and NOT_A_BOARD.match(b[1].split(".")[0].replace("careers-", "")):
        return None
    return b


def name(ats, b):
    if ats == "workday":
        s = b.split(".")[0]
    elif ats == "icims":
        s = b.split(".")[0].replace("careers-", "").replace("jobs-", "")
    else:
        s = b
    s = re.sub(r"[-_]+", " ", urllib.parse.unquote(s)).strip()
    return s if any(ch.isupper() for ch in s) else s.title()


def main(argv):
    state = argv[argv.index("--state") + 1] if "--state" in argv else "."
    minutes = float(argv[argv.index("--minutes") + 1]) if "--minutes" in argv else 320
    crawls = int(argv[argv.index("--crawls") + 1]) if "--crawls" in argv else 2
    stop = time.time() + minutes * 60
    path = os.path.join(state, "cc_boards.json")
    found = {}
    if os.path.exists(path):
        for b in json.load(open(path, encoding="utf-8")):
            found[(b["ats"], b["board"].lower())] = b
    before = len(found)
    colls = [c["id"] for c in json.loads(get(INDEX + "/collinfo.json"))][:crawls]
    print("crawls:", colls, flush=True)

    def save():
        rows = sorted(found.values(), key=lambda b: (b["ats"], b["board"].lower()))
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            f.write("[\n" + ",\n".join(json.dumps(b, ensure_ascii=False) for b in rows) + "\n]\n")
        os.replace(path + ".tmp", path)

    for coll in colls:
        for pattern, ats in QUERIES:
            if time.time() > stop:
                break
            q = f"{INDEX}/{coll}-index?url={urllib.parse.quote(pattern, safe='*/')}&output=json&fl=url&filter=status:200"
            try:
                pages = json.loads(get(q + "&showNumPages=true") or '{"pages": 0}').get("pages", 0)
            except Exception as e:
                print(f"{coll} {pattern}: could not count pages ({e})", flush=True)
                continue
            new = 0
            for p in range(pages):
                if time.time() > stop:
                    break
                try:
                    body = get(f"{q}&page={p}")
                except Exception as e:
                    print(f"{coll} {pattern} page {p}: {e}", flush=True)
                    continue
                for line in body.splitlines():
                    try:
                        url = json.loads(line)["url"]
                    except (ValueError, KeyError):
                        continue
                    b = board(url, ats)
                    if not b:
                        continue
                    k = (b[0], b[1].lower())
                    if k not in found:
                        found[k] = {"company": name(*b), "ats": b[0], "board": b[1], "seen": coll}
                        new += 1
                time.sleep(1)
            print(f"{coll} {pattern}: {pages} pages, {new} new boards (total {len(found)})", flush=True)
            save()
    save()
    by = {}
    for b in found.values():
        by[b["ats"]] = by.get(b["ats"], 0) + 1
    print(json.dumps({"boards": len(found), "new_this_run": len(found) - before, "by_ats": by}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
