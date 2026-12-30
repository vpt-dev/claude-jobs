#!/usr/bin/env python3
"""Find employers' job pages on the systems ordinary US employers use, from the Common Crawl URL index.

  python3 mum/find_boards.py --out mum_boards.json [--minutes 200]

tools/cc_boards.py does this for the systems technology firms use. The boards found are read by mum/collect.py (--wide).
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "mum"), os.path.join(ROOT, "tools")]
import cc_boards as cc  # noqa: E402
import collect  # noqa: E402

QUERIES = ["recruiting.paylocity.com/recruiting/jobs/All/*", "*.isolvedhire.com", "*.applicantpro.com", "careers.hireology.com/*", "*.applytojob.com", "*.breezy.hr", "jobs.jobvite.com/*", "*.pinpointhq.com"]


def seed(url):
    b = collect.board_of(url)
    if not b or b[0] in collect.SEARCHED or cc.NOT_A_BOARD.match(b[1].split(".")[0]):
        return None
    if b[0] == "paylocity":  # the employer's name is only in the link
        m = re.search(r"/All/[0-9a-f-]{36}/([^/?]+)", urllib.parse.unquote(url), re.I)
        return dict(ats=b[0], board=b[1], company=re.sub(r"[-_ ]+", " ", m.group(1)).strip()) if m and b[1].startswith("all/") else None
    return dict(ats=b[0], board=b[1], company=cc.name(b[0], b[1].split(".")[0]))


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--minutes", type=float, default=200)
    a = ap.parse_args(argv)
    stop, found = time.time() + a.minutes * 60, {}
    if os.path.exists(a.out):
        found = {(s["ats"], s["board"].lower()): s for s in json.load(open(a.out, encoding="utf-8"))}
    crawls = [c["id"] for c in json.loads(cc.get(cc.INDEX + "/collinfo.json"))][:2]
    for crawl_id in crawls:
        for q in QUERIES:
            base = f"{cc.INDEX}/{crawl_id}-index?url={urllib.parse.quote(q, safe='*/')}&output=json&fl=url&filter=status:200"
            try:
                pages = json.loads(cc.get(base + "&showNumPages=true") or '{"pages": 0}').get("pages", 0)
            except Exception as e:
                print(crawl_id, q, "could not count pages:", e, flush=True)
                continue
            before = len(found)
            for p in range(pages):
                if time.time() > stop:
                    break
                try:
                    lines = cc.get(f"{base}&page={p}").splitlines()
                except Exception as e:
                    print(crawl_id, q, "page", p, e, flush=True)
                    continue
                for line in lines:
                    try:
                        s = seed(json.loads(line)["url"])
                    except (ValueError, KeyError):
                        continue
                    if s:
                        found.setdefault((s["ats"], s["board"].lower()), s)
                time.sleep(1)
            print(crawl_id, q, pages, "pages,", len(found) - before, "new, total", len(found), flush=True)
            json.dump(sorted(found.values(), key=lambda s: (s["ats"], s["board"])), open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=0)


if __name__ == "__main__":
    main(sys.argv[1:])
