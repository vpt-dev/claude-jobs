#!/usr/bin/env python3
"""Start the scheduled workflows that are overdue.

GitHub starts this repository's scheduled runs only four to six times a day whatever the cron line says (measured 19-24 Dec
2026: the "30-minute" refresh ran about every six hours). The career-site watcher (watch.yml) is always running, so it
runs this every five minutes. A workflow is started when its last run began longer ago than the time below and none is
queued or running. The cron lines stay as a fallback for when the watcher itself is down.

Usage: python3 tools/tick.py [--dry-run]     (needs GH_TOKEN with actions: write, and GITHUB_REPOSITORY)
"""
import datetime
import json
import os
import sys
import urllib.request

EVERY = {  # minutes between starts
    "fast-refresh.yml": 30,
    "discord.yml": 30,
    "job-feed.yml": 60,
    "interndock.yml": 60,
    "health.yml": 120,
    "jobspy.yml": 120,     # Indeed and LinkedIn searches: often enough for a 26-hour window, without pressing them
    "startups.yml": 240,   # reads every hiring YC company's page, about 15 minutes a run
    "mum.yml": 360,        # the Mum tab: about 45 minutes a run
    "companies.yml": 480,
    "crawl.yml": 24 * 60,  # the daily refresh
}
RETRY = 120  # minutes until a failed run is tried again: the daily refresh would otherwise wait a day
SLACK = 3  # minutes early that still counts as due, so a pass that ends just before the time does not wait for the next one
API = "https://api.github.com/repos/"


def call(path, body=None):
    req = urllib.request.Request(API + os.environ["GITHUB_REPOSITORY"] + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"], "Accept": "application/vnd.github+json",
                                          "User-Agent": "claude-jobs"})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
    return json.loads(raw) if raw else None


def due(run, every, now):
    """Whether to start a workflow whose latest run is `run` (None = never ran)."""
    if not run:
        return True
    began = datetime.datetime.fromisoformat(run["created_at"].replace("Z", "+00:00"))
    age = (now - began).total_seconds() / 60
    if run["status"] != "completed":
        return age > 12 * 60  # one stuck in the queue for half a day no longer holds the next one back
    if run.get("conclusion") in ("failure", "timed_out"):
        every = min(every, RETRY)
    return age >= every - SLACK


def main(argv, call=call, now=None):
    now = now or datetime.datetime.now(datetime.timezone.utc)
    started = []
    for wf, every in EVERY.items():
        try:
            runs = call(f"/actions/workflows/{wf}/runs?per_page=1&branch=main")["workflow_runs"]
            if due(runs[0] if runs else None, every, now):
                if "--dry-run" not in argv:
                    call(f"/actions/workflows/{wf}/dispatches", {"ref": "main"})
                started.append(wf)
        except Exception as e:  # one workflow that cannot be started must not hold up the rest, or the watcher
            print(f"{wf}: {type(e).__name__} {e}")
    print("started:", ", ".join(started) or "none due")
    return started


if __name__ == "__main__":
    main(sys.argv[1:])
