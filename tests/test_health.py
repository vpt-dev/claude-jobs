"""tools/tick.py (starts overdue runs) and tools/health.py (the health issue)."""
import datetime as _dt
import json as _json
import os as _os
import sys as _sys
import tempfile as _tempfile

_sys.path.insert(0, _os.path.join(ROOT, "tools"))
import health as _health
import tick as _tick

_now = _dt.datetime(2027, 1, 10, 12, 0, tzinfo=_dt.timezone.utc)
_run = lambda mins, status="completed": {"created_at": (_now - _dt.timedelta(minutes=mins)).strftime("%Y-%m-%dT%H:%M:%SZ"), "status": status}
check(_tick.due(None, 30, _now), "tick: a workflow that never ran is due")
check(_tick.due(_run(31), 30, _now) and _tick.due(_run(28), 30, _now) and not _tick.due(_run(10), 30, _now), "tick: due once its time is up")
check(_tick.due(dict(_run(130), conclusion="failure"), 1440, _now) and not _tick.due(dict(_run(60), conclusion="failure"), 1440, _now)
      and not _tick.due(dict(_run(130), conclusion="success"), 1440, _now), "tick: a failed run is tried again after two hours")
check(not _tick.due(_run(90, "in_progress"), 30, _now), "tick: nothing is started on top of a running one")
check(_tick.due(_run(800, "queued"), 30, _now), "tick: one stuck in the queue does not block for ever")

_calls = []


def _fake_tick(path, body=None):
    _calls.append((path, body))
    if "discord" in path:
        raise OSError("down")
    return {"workflow_runs": [_run(5 if "crawl" in path else 5000)]} if body is None else None


_started = _tick.main([], call=_fake_tick, now=_now)
check("crawl.yml" not in _started and "discord.yml" not in _started and "fast-refresh.yml" in _started, "tick: starts what is due and carries on past an error")
check(all(_os.path.exists(_os.path.join(ROOT, ".github", "workflows", w)) for w in _tick.EVERY), "tick: every workflow it starts exists")
check(all("workflow_dispatch" in open(_os.path.join(ROOT, ".github", "workflows", w)).read() for w in _tick.EVERY), "tick: and can be started by hand")

_st = _tempfile.mkdtemp()
for _d in ("watch-data", "site-data"):
    _os.mkdir(_os.path.join(_st, _d))
_src = {"good": {"state": "ok", "rows": 50, "usual": 50, "last_ok": "2027-01-10"}, "weekend": {"state": "low", "rows": 1, "usual": 50, "last_ok": "2027-01-08"}}


def _site(src):
    with open(_os.path.join(_st, "site-data", "data.js"), "w") as f:
        f.write("window.HEALTH=" + _json.dumps({"sources": src, "crawl": {"date": "2027-01-08"}, "reed": {"date": "2027-01-09"}}) + ";window.JOBS=[];")


def _watch(status, mac):
    _json.dump(status, open(_os.path.join(_st, "watch-data", "status.json"), "w"))
    _json.dump({"workday_pass": mac}, open(_os.path.join(_st, "watch-data", "seen_workday.json"), "w"))
    _json.dump([{"board": b, "ats": "icims"} for b in status], open(_os.path.join(_st, "watch-data", "discovered.json"), "w"))


_site(_src)
_watch({f"site{i}": "ok 3" for i in range(12)}, "2027-01-10T10:00:00Z")
_times = {b: "2027-01-10T11:00:00Z" for b in list(_health.BRANCHES) + ["main-refresh"]}
_profile = {"target": {"season": "summer", "year": 2027}}
_keys = lambda *a, **k: [x[0] for x in _health.check(*a, **k)]
check(_keys(_st, _now, _times, {"a.yml": ["failure", "failure", "success"]}, _profile) == [], "health: quiet when all is well, and through one bad day")

_site(dict(_src, dead={"state": "low", "rows": 0, "usual": 900, "last_ok": "2027-01-02"}))
_watch({f"site{i}": "URLError timed out" for i in range(12)}, "2027-01-07T10:00:00Z")
_bad = _keys(_st, _now, dict(_times, **{"discord-data": "2027-01-05T00:00:00Z"}), {"interndock.yml": ["failure"] * 5, "a.yml": ["cancelled", "success"]}, _profile)
check(sorted(_bad) == ["branch:discord-data", "mac", "source:dead", "system:icims", "workflow:interndock.yml"], "health: names each dead feed", _bad)
_json.dump({"workday_pass": "2027-01-10T10:00:00Z", "answered": {f"site{i}": "2027-01-09" for i in range(12)}},
           open(_os.path.join(_st, "watch-data", "seen_workday.json"), "w"))
check("system:icims" not in _keys(_st, _now, _times, {}, _profile), "health: sites read yesterday and busy now are not a fault")
check("season" in _keys(_st, _dt.datetime(2027, 7, 2, tzinfo=_dt.timezone.utc), _times, {}, _profile), "health: asks for the next season once this one has begun")

_issue = {}
_posts = []


def _fake_hub(path, data=None, method=None):
    if data is None:
        return [_issue] if _issue.get("state") == "open" else []
    _posts.append((method or "POST", path))
    if path == "/issues":
        _issue.update(data, number=7, state="open")
    elif path == "/issues/7":
        _issue.update(data)


_one, _two = ("mac", "Mac is off"), ("reed", "Reed stopped")
check(_health.sync_issue([], _now, _fake_hub) == "well" and not _posts, "health: no issue while all is well")
check(_health.sync_issue([_one], _now, _fake_hub) == "opened" and _issue["title"] == _health.TITLE, "health: opens one issue")
_posts.clear()
_health.sync_issue([_one], _now, _fake_hub)
check(_posts == [("PATCH", "/issues/7")], "health: a problem already listed is not announced again")
_health.sync_issue([_one, _two], _now, _fake_hub)
check(_posts[-1] == ("POST", "/issues/7/comments"), "health: a new one is")
check(_health.sync_issue([], _now, _fake_hub) == "closed" and _issue["state"] == "closed", "health: closes when all is well")
