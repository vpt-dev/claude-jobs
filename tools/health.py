#!/usr/bin/env python3
"""Health check: is every feed still arriving, and is anything about to run out?

Several feeds failed for days in December 2026 without anyone noticing: InternDock crashed on every run, 7,000 Workday
roles left the site when they could no longer be re-read, and iCIMS, Jibe and SuccessFactors stopped answering. The numbers were
all recorded; nothing looked at them. This looks at them (health.yml, every two hours) and keeps one GitHub issue, "Job
system health", open while something is wrong. GitHub emails the owner when the issue opens or a new problem is added,
not on every check, and the issue closes itself when all is well.

Usage: python3 tools/health.py --state DIR [--issue] [--out FILE]
  --state DIR   the data branches, one folder each: watch-data, site-data, job-feed, jobspy-data, startups-data,
                interndock-data, discord-data, scout-data. times.json there holds each branch's last commit time.
  --issue       open, update or close the issue (needs GH_TOKEN and GITHUB_REPOSITORY)
"""
import collections
import datetime
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
TITLE = "Job system health"
# Hours a branch may go without a new save before it counts as stopped, and what it carries.
BRANCHES = {
    "site-data": (8, "the site's listings (30-minute refresh)"),
    "job-feed": (12, "the Job Feed tab in the Google Sheet"),
    "watch-data": (6, "the career-site watcher"),
    "jobspy-data": (24, "Indeed and LinkedIn searches"),
    "startups-data": (24, "YC startups"),
    "interndock-data": (24, "InternDock"),
    "discord-data": (24, "Discord job posts"),
    "scout-data": (72, "the daily search for new sources"),
}
MAC_HOURS = 24        # the Mac's Workday reads
DAILY_HOURS = 40      # the daily refresh on main
CRAWL_DAYS = 10       # the weekly read of employer boards
REED_DAYS = 7
SOURCE_DAYS = 4       # a list that has been empty or far smaller than usual for this long
SITE_MB = 20          # Cloudflare Pages refuses a file over 25 MB
READ_DAYS = 2
UNREAD_SHARE = 0.6    # of one hiring system's sites failing


def load(path, default=None):
    try:
        return json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return default


def when(s):
    try:
        t = datetime.datetime.fromisoformat((s or "").replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        return None


def ago(t, now):
    h = (now - t).total_seconds() / 3600
    return f"{h:.0f} hours" if h < 72 else f"{h / 24:.0f} days"


def site_health(path):
    """window.HEALTH from data.js, and the file's size in MB."""
    try:
        head = open(path, encoding="utf-8").read(400_000)
        m = re.search(r"window\.HEALTH=(\{.*?\});window\.JOBS=", head, re.S)
        return (json.loads(m.group(1)) if m else {}), os.path.getsize(path) / 1e6
    except (OSError, ValueError):
        return {}, 0


def systems(state, now):
    """Hiring system -> (sites with a result, sites failing, commonest error), from the watcher's status files. A site that
    answered in the last READ_DAYS is not failing: some ask readers to slow down for a few hours most days."""
    ats = {}
    for f in ("boards.json", "wide_boards.json"):
        for b in load(os.path.join(ROOT, "data", "watch", f), []):
            ats.setdefault(b["board"], b["ats"])
    for b in load(os.path.join(state, "watch-data", "discovered.json"), []) or []:
        ats.setdefault(b["board"], b["ats"])
    status = dict(load(os.path.join(state, "watch-data", "status.json"), {}) or {})
    status.update(load(os.path.join(state, "watch-data", "status_workday.json"), {}) or {})
    read = {}
    for f in ("seen.json", "seen_workday.json"):
        for board, day in ((load(os.path.join(state, "watch-data", f), {}) or {}).get("answered") or {}).items():
            read[board] = max(day, read.get(board, ""))
    recent = (now - datetime.timedelta(days=READ_DAYS)).strftime("%Y-%m-%d")
    out = collections.defaultdict(lambda: [0, 0, collections.Counter()])
    for board, s in status.items():
        a = out[ats.get(board, "?")]
        a[0] += 1
        if s.startswith("error busy") and board not in read:
            continue  # never read since the watcher began to note it, and only asked to wait: too early to say
        if not s.startswith("ok") and read.get(board, "") < recent:
            a[1] += 1
            a[2][re.sub(r"\s+", " ", re.sub(r"^error ", "", s))[:70]] += 1
    return {k: (n, bad, c.most_common(1)[0][0] if c else "") for k, (n, bad, c) in out.items() if k != "?"}


def check(state, now, times, runs=None, profile=None):
    """[(key, message)] for everything wrong. The key stays the same while a problem lasts."""
    bad = []
    for b, (hours, what) in BRANCHES.items():
        t = when(times.get(b))
        if t is None:
            bad.append((f"branch:{b}", f"**{what}**: the `{b}` branch could not be read."))
        elif (now - t).total_seconds() > hours * 3600:
            bad.append((f"branch:{b}", f"**{what}**: nothing saved for {ago(t, now)} (`{b}`)."))
    mac = when((load(os.path.join(state, "watch-data", "seen_workday.json"), {}) or {}).get("workday_pass"))
    if mac and (now - mac).total_seconds() > MAC_HOURS * 3600:
        bad.append(("mac", f"**Workday employers**: the Mac has not read them for {ago(mac, now)}. Workday refuses GitHub's machines, so "
                           "new Workday roles are missed until the Mac is on, awake and online."))
    daily = when(times.get("main-refresh"))
    if daily and (now - daily).total_seconds() > DAILY_HOURS * 3600:
        bad.append(("daily", f"**the daily refresh** has not published for {ago(daily, now)} (crawl.yml)."))
    for name, (n, failing, err) in sorted(systems(state, now).items()):
        if n >= 10 and failing / n >= UNREAD_SHARE:
            bad.append((f"system:{name}", f"**{name} careers sites**: {failing} of {n} cannot be read ({err})."))
    h, mb = site_health(os.path.join(state, "site-data", "data.js"))
    for src, x in sorted((h.get("sources") or {}).items()):
        t = when(x.get("last_ok"))
        if x.get("state") != "ok" and (t is None or (now - t).days >= SOURCE_DAYS):
            bad.append((f"source:{src}", f"**list {src}**: {x.get('rows', 0)} roles against the usual {x.get('usual', 0)}, since {x.get('last_ok') or 'the start'}."))
    for key, days, what in (("crawl", CRAWL_DAYS, "the weekly read of employer boards"), ("reed", REED_DAYS, "Reed (UK roles)")):
        t = when((h.get(key) or {}).get("date"))
        if t and (now - t).days > days:
            bad.append((key, f"**{what}** last ran {(now - t).days} days ago."))
    if mb > SITE_MB:
        bad.append(("size", f"**the site's data file** is {mb:.0f} MB; Cloudflare refuses files over 25 MB."))
    for wf, last in sorted((runs or {}).items()):
        done = [r for r in last if r in ("success", "failure", "timed_out", "startup_failure")]
        if len(done) >= 3 and "success" not in done[:3]:
            bad.append((f"workflow:{wf}", f"**{wf}** failed on its last {next((i for i, r in enumerate(done) if r == 'success'), len(done))} runs."))
    target = (profile or {}).get("target") or {}
    if target.get("year") and (now.year, now.month) >= (target["year"], 7):
        bad.append(("season", f"**the season** is still {target.get('season', '')} {target['year']}: set `target` in profile.json to the next one."))
    return bad


def body(bad, now):
    lines = [f"{len(bad)} thing{'s' if len(bad) != 1 else ''} to look at. Checked {now.strftime('%d %b %Y %H:%M')} UTC; this list updates itself, and the issue closes when it is empty.", ""]
    lines += [f"- {m}" for _, m in bad]
    return "\n".join(lines + ["", "<!-- keys: " + json.dumps(sorted(k for k, _ in bad)) + " -->"])


def sync_issue(bad, now, call):
    """Keep one issue in step with the problems. A comment, which GitHub emails, is written only for problems not listed before."""
    mine = [i for i in call("/issues?state=open&creator=github-actions%5Bbot%5D&per_page=50") if i["title"] == TITLE and "pull_request" not in i]
    issue = mine[0] if mine else None
    if not bad:
        if issue:
            call(f"/issues/{issue['number']}/comments", {"body": "All feeds are arriving again."})
            call(f"/issues/{issue['number']}", {"state": "closed"}, "PATCH")
            return "closed"
        return "well"
    if not issue:
        call("/issues", {"title": TITLE, "body": body(bad, now), "assignees": [os.environ.get("GITHUB_REPOSITORY", "/").split("/")[0]]})
        return "opened"
    m = re.search(r"<!-- keys: (\[.*?\]) -->", issue.get("body") or "")
    known = set(json.loads(m.group(1))) if m else set()
    call(f"/issues/{issue['number']}", {"body": body(bad, now)}, "PATCH")
    fresh = [x for x in bad if x[0] not in known]
    if fresh:
        call(f"/issues/{issue['number']}/comments", {"body": "New since the last check:\n\n" + "\n".join(f"- {m}" for _, m in fresh)})
    return "updated"


def github(path, data=None, method=None):
    import urllib.request
    req = urllib.request.Request("https://api.github.com/repos/" + os.environ["GITHUB_REPOSITORY"] + path, method=method,
                                 data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"], "Accept": "application/vnd.github+json", "User-Agent": "claude-jobs"})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
    return json.loads(raw) if raw else None


def recent_runs():
    from tick import EVERY
    out = {}
    for wf in EVERY:
        if wf == "health.yml":
            continue
        try:
            out[wf] = [r["conclusion"] for r in github(f"/actions/workflows/{wf}/runs?per_page=12&branch=main&status=completed")["workflow_runs"]]
        except Exception as e:
            print(f"{wf}: could not read its runs ({e})")
    return out


def main(argv):
    state = argv[argv.index("--state") + 1]
    now = datetime.datetime.now(datetime.timezone.utc)
    online = "GH_TOKEN" in os.environ
    bad = check(state, now, load(os.path.join(state, "times.json"), {}) or {}, recent_runs() if online else {}, load(os.path.join(ROOT, "profile.json"), {}))
    for k, m in bad:
        print(f"{k}\t{m}")
    print(f"{len(bad)} problems")
    if "--out" in argv:
        json.dump({"checked": now.strftime("%Y-%m-%dT%H:%MZ"), "ok": not bad, "problems": [{"key": k, "text": re.sub(r"[*`]", "", m)} for k, m in bad]},
                  open(argv[argv.index("--out") + 1], "w"), indent=1)
    if "--issue" in argv:
        print("issue", sync_issue(bad, now, github))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
