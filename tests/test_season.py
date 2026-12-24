"""season.py: the season comes from profile.json, and changing that one line moves every rule and search to the next one."""
import json as _json
import os as _os
import shutil as _shutil
import subprocess as _subprocess
import sys as _sys
import tempfile as _tempfile

_probe = """
import json, sys
sys.path.insert(0, ".")
import season, crawl, scout, jobspy_feed
from alerts import feed
from fallback import feed as F
rules = json.load(open("fallback/rules.json"))
t = lambda s: feed.title_check(s, "Acme")
print(json.dumps({"label": season.LABEL, "terms": season.fill(rules["terms_ok"]),
  "ok": [season.terms_ok(x) for x in (["Summer 2027"], ["Summer 2028"], ["2028 start"], [])],
  "titles": [t("Software Engineer Intern - Summer 2027"), t("Software Engineer Intern - Summer 2028"), t("Software Engineer Intern, Winter 2028"), t("Software Engineer Intern")],
  "search": [s[0] for s in jobspy_feed.SEARCHES if "20" in s[0]], "scout": [q for q in scout.GITHUB_QUERIES if "20" in q]}))
"""


def _season(year):
    d = _tempfile.mkdtemp()
    for n in ("season.py", "crawl.py", "eligibility.py", "places.py", "identity.py", "scout.py", "jobspy_feed.py", "alerts", "fallback", "data/sources.json", "data/watch"):
        src, dst = _os.path.join(ROOT, n), _os.path.join(d, n)
        _os.makedirs(_os.path.dirname(dst), exist_ok=True)
        if _os.path.isdir(src):
            _shutil.copytree(src, dst)
        elif _os.path.exists(src):
            _shutil.copy(src, dst)
    p = _json.load(open(_os.path.join(ROOT, "profile.json")))
    p["target"] = {"season": "summer", "year": year}
    _json.dump(p, open(_os.path.join(d, "profile.json"), "w"))
    r = _subprocess.run([_sys.executable, "-c", _probe], cwd=d, capture_output=True, text=True)
    _shutil.rmtree(d)
    check(r.returncode == 0, f"season {year}: loads", r.stderr[-400:])
    return _json.loads(r.stdout) if r.returncode == 0 else {}


_a, _b = _season(2027), _season(2028)
check(_a.get("terms") == ["Summer 2027", "2027 start"] and _a.get("ok") == [True, False, False, True], "season 2027: terms", _a)
check([bool(x) for x in _a.get("titles", [])] == [False, False, True, False], "season 2027: titles", _a)
check(_b.get("terms") == ["Summer 2028", "2028 start"] and _b.get("ok") == [False, True, True, True], "season 2028: terms", _b)
check(_b.get("titles", [""])[0] == "not summer 2028" and [bool(x) for x in _b["titles"]] == [True, False, True, False], "season 2028: titles", _b)
check(_b.get("search") == ["software engineer intern summer 2028"] and _b.get("scout") and not any("2027" in q for q in _b["scout"]), "season 2028: searches", _b)
