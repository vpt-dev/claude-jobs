#!/usr/bin/env python3
"""Build data/watch/wide_boards.json: the Greenhouse, Ashby, Lever and SmartRecruiters boards listed by open-jobs
(github.com/elliottdehn/open-jobs, CC0; its slugs.json, last exported 2026-09-08) that boards.json does not already watch.

watch.py reads these "wide" boards less often than boards.json (each about every WIDE_EVERY minutes), so tens of
thousands of small employers are covered without slowing the 15-minute passes over the companies that matter most.
Workable is left out (handover: avoid Workable); Workday is left out (its 429 limits are already the bottleneck).

Usage: python3 tools/wide_boards.py /path/to/open-jobs/slugs.json
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEEP = ("greenhouse", "ashby", "lever", "smartrecruiters")


def name(slug):
    s = re.sub(r"[-_]+", " ", slug).strip()
    return s if any(ch.isupper() for ch in s) else s.title()


def main(argv):
    src = json.load(open(argv[0], encoding="utf-8"))["ats"]
    boards = json.load(open(os.path.join(HERE, "data", "watch", "boards.json"), encoding="utf-8"))
    have = {(b["ats"], b["board"].lower()) for b in boards}
    out = []
    for ats in KEEP:
        for slug in sorted(set(src.get(ats, [])), key=str.lower):
            if (ats, slug.lower()) in have or re.fullmatch(r"[0-9a-f]{20,}|\d+", slug):  # opaque ids carry no company name
                continue
            have.add((ats, slug.lower()))
            out.append({"company": name(slug), "ats": ats, "board": slug})
    path = os.path.join(HERE, "data", "watch", "wide_boards.json")
    with open(path, "w", encoding="utf-8") as f:
        f.write("[\n" + ",\n".join(json.dumps(b, ensure_ascii=False) for b in out) + "\n]\n")
    print(len(out), "wide boards written to", path)


if __name__ == "__main__":
    main(sys.argv[1:])
