#!/usr/bin/env python3
"""Try one read of a few boards per hiring system and print what came back (rows, or the error). For checking from a
GitHub runner which readers work there. Usage: python3 tools/probe_readers.py"""
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import crawl  # noqa: E402
import watch  # noqa: E402

PROBES = [("amazon", "amazon"), ("apple", "apple"), ("google", "google"), ("tiktok", "tiktok"),
          ("workday-sitemap", "rbc.wd3/RBCEARLYTALENT1"), ("workday-sitemap", "nvidia.wd5/NVIDIAExternalCareerSite"),
          ("workday", "rbc.wd3/RBCEARLYTALENT1"), ("icims", "careers-sig.icims.com"), ("jibe", "careers.rivian.com"),
          ("successfactors", "jobs.scotiabank.com")]


def main():
    for ats, board in PROBES:
        seed = {"company": board, "ats": ats.replace("-sitemap", ""), "board": board}
        t = time.time()
        try:
            rows = watch.workday_sitemap(seed) if ats == "workday-sitemap" else crawl.FETCH[ats](seed)
            want = [r for r in rows if crawl.wanted(r["title"])]
            print(f"{ats:16} {board:40} ok {len(rows)} rows, {len(want)} wanted, {time.time() - t:.1f}s; e.g. {[r['title'] for r in want[:3]]}")
        except Exception as e:
            print(f"{ats:16} {board:40} ERROR {type(e).__name__} {str(e)[:150]} ({time.time() - t:.1f}s)")
            traceback.print_exc(limit=2)


if __name__ == "__main__":
    main()
