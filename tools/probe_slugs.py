#!/usr/bin/env python3
"""Guess a company's board on the one-request job systems (Greenhouse, Lever, Ashby, SmartRecruiters, Workable,
Recruitee) from its name, and print the boards that exist with their tech roles in the UK, US and Canada.

Usage: python3 tools/probe_slugs.py names.txt     (one company name per line; run where the job APIs are reachable,
                                                   e.g. a GitHub runner: the Claude container's proxy blocks them)
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import census  # noqa: E402

DROP = re.compile(r"\b(inc|ltd|llc|corp|corporation|company|co|group|technologies|technology|systems|the)\b", re.I)


def slugs(name):
    words = re.findall(r"[a-z0-9]+", name.lower())
    core = re.findall(r"[a-z0-9]+", DROP.sub(" ", name.lower()))
    out = []
    for w in (words, core):
        if w:
            out += ["".join(w), "-".join(w)]
    if core:
        out.append(core[0])
    return list(dict.fromkeys(s for s in out if len(s) > 2))


def main(argv):
    names = [l.strip() for l in open(argv[0], encoding="utf-8") if l.strip()]
    for n in names:
        found = []
        for s in slugs(n):
            for ats in ("greenhouse", "lever", "ashby", "smartrecruiters", "workable", "recruitee"):
                seed = {"company": n, "ats": ats, "board": s}
                try:
                    rows = census.READ[ats](seed)
                except Exception:
                    continue
                if not rows and ats == "smartrecruiters":
                    continue  # SmartRecruiters answers an empty list for any name
                jobs, tech, cc = census.count(rows)
                found.append({"ats": ats, "board": s, "jobs": jobs, "tech": tech, "tech_cc": cc, "as": seed.get("_name", "")})
        print(json.dumps({"company": n, "found": found}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
