# The release check (tests/release_check.py): files that disagree are not published. Run through tests/run.py.
import json as _json
import os as _os
import shutil as _shutil
import sys as _sys
import tempfile as _tempfile

_sys.path.insert(0, _os.path.join(ROOT, "tests"))
_sys.path.insert(0, _os.path.join(ROOT, "pipeline"))
import release_check as _rc  # noqa: E402
import targets as _tg  # noqa: E402


def _job(i, co, title, ctry, cat="Software", typ="Internship", due=""):
    return [co, title, [], ctry, typ, cat, f"https://boards.greenhouse.io/x/jobs/{i}", "", "", 0, "", "", [], 0, 0, 0, 0, [], f"id{i:010d}", "2026-12-01", due, "", [], "", []]


def _site(d, jobs, elig, picks, roles, dates=("2026-12-18",) * 3):
    with open(_os.path.join(d, "data.js"), "w") as f:
        f.write(f'window.SNAP="{dates[0]}";window.HEALTH=null;window.JOBS={_json.dumps(jobs)};')
    with open(_os.path.join(d, "elig.js"), "w") as f:
        f.write(f"window.ELIG={_json.dumps(elig)};\nwindow.ELIG_INFO={_json.dumps({'date': dates[1]})};\nwindow.PICKS={_json.dumps(sorted(picks))};\n")
    with open(_os.path.join(d, "apply_feed.json"), "w") as f:
        _json.dump({"built": dates[2], "roles": roles}, f)


_E = lambda s="U", closed="": [s, "none", "reason for it", "", "", "", "", 0, "", closed, "greenhouse", "none"]
_jobs = [_job(1, "Acme", "Software Engineer Intern", ["UK"]), _job(2, "Acme", "Data Intern", ["CA"], "Data, AI & Stats"),
         _job(3, "Beta", "Software Engineer Intern", ["US"]), _job(4, "Beta", "Data Intern", ["US"], "Data, AI & Stats"),
         _job(5, "Gamma", "Software Engineer", ["UK"], typ="New Grad"), _job(6, "Delta", "Software Engineer Intern", ["??"])]
check([_rc.expected(j) for j in _jobs] == [_tg.in_scope(j) for j in _jobs] == [True, True, True, False, False, True],
      "release: the check's scope rule and the pipeline's agree on the sample")
_ids = [j[18] for j in _jobs]
_elig = {_ids[0]: _E("M"), _ids[1]: _E("X"), _ids[2]: _E("U"), _ids[5]: _E("C", "2026-12-10")}
_role = lambda i, pick, state: {"id": _ids[i], "company": _jobs[i][0], "state": state, "pick": pick, "hold": ""}
_roles = [_role(0, True, "M"), _role(2, True, "U")]
_d = _tempfile.mkdtemp()
try:
    _site(_d, _jobs, _elig, {_ids[0], _ids[2]}, _roles)
    check(_rc.check_site(_d) == [], "release: a consistent site passes", str(_rc.check_site(_d)))
    _less = {k: v for k, v in _elig.items() if k != _ids[2]}
    _site(_d, _jobs, _less, {_ids[0]}, [_roles[0]])
    check(any("have no judgement" in b for b in _rc.check_site(_d)), "release: a role in scope without a judgement blocks the release", str(_rc.check_site(_d)))
    _site(_d, _jobs, dict(_elig, **{_ids[3]: _E("U")}), {_ids[0], _ids[2]}, _roles + [_role(3, False, "U")])
    check(any("outside the scope" in b for b in _rc.check_site(_d)), "release: a judgement outside the scope is reported separately", str(_rc.check_site(_d)))
    _site(_d, _jobs, dict(_elig, **{_ids[0]: _E("M")[:9]}), {_ids[0], _ids[2]}, _roles)
    check(any("12 fields" in b for b in _rc.check_site(_d)), "release: the older nine-field judgements block the release", str(_rc.check_site(_d)))
    _site(_d, _jobs, _elig, {_ids[0], _ids[2]}, _roles, ("2026-12-18", "2026-12-16", "2026-12-18"))
    check(any("different builds" in b for b in _rc.check_site(_d)), "release: files from different builds block the release", str(_rc.check_site(_d)))
    _site(_d, _jobs, _elig, {_ids[0]}, _roles)
    check(any("different picks" in b for b in _rc.check_site(_d)), "release: picks must agree across files", str(_rc.check_site(_d)))
    _site(_d, _jobs, _elig, {_ids[0], _ids[2]}, [_roles[0], dict(_roles[1], hold="the same link is listed under another employer")])
    check(any("held links" in b for b in _rc.check_site(_d)), "release: a held link is never a pick", str(_rc.check_site(_d)))
    _site(_d, _jobs, _elig, {_ids[0], _ids[2]}, _roles)
    with open(_os.path.join(_d, "apply_feed.json"), "w") as _f:
        _f.write("<!doctype html><title>Jobs</title>")
    check(any("not the feed" in b for b in _rc.check_site(_d)), "release: a page where the feed should be blocks the release", str(_rc.check_site(_d)))
    # After publishing: the deployed files must be these files; a web page answering for the feed is named as such.
    _site(_d, _jobs, _elig, {_ids[0], _ids[2]}, _roles)
    _local = lambda n: open(_os.path.join(_d, n), "rb").read()
    check(_rc.check_live(_d, "https://x.invalid", wait=0, fetch=_local) == [], "release: live files equal to the build pass")
    _page = lambda n: b"<!doctype html><title>Jobs</title>" if n.endswith(".json") else _local(n)
    check(any("not JSON" in b for b in _rc.check_live(_d, "https://x.invalid", wait=0, fetch=_page)), "release: the board served in place of the feed is caught")
    _old = lambda n: _json.dumps({"built": "2026-12-16", "roles": []}).encode() if n.endswith(".json") else b"window.SNAP=1;"
    _got = _rc.check_live(_d, "https://x.invalid", wait=0, fetch=_old)
    check(len(_got) == 3 and any("2026-12-16" in b for b in _got), "release: an older deployment is caught", str(_got))
finally:
    _shutil.rmtree(_d)
