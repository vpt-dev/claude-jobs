# watch.py: two watchers (GitHub's runner and the Mac) share the watch-data branch, so neither may lose the other's finds;
# roles already up on a first read, or with no clear place, must still reach the site (roles.json).
import json as _json, os as _os, shutil as _shutil, tempfile as _tempfile
import crawl as _crawl
import watch as _w

_board = lambda ats, b, co, **k: dict({"ats": ats, "board": b, "company": co}, **k)
_job = lambda seed, title, loc, url, posted="": _crawl.job(seed, title, [loc], url, posted)
_d = _tempfile.mkdtemp()
_data = _os.path.join(_d, "data"); _state = _os.path.join(_d, "state"); _os.makedirs(_data); _os.makedirs(_state)
_json.dump([_board("greenhouse", "acme", "Acme"), _board("workday", "big.wd5/Ext", "Big"), _board("icims", "x.icims.com", "X")],
           open(_os.path.join(_data, "boards.json"), "w"))
_open = {"gh": [("Software Engineer Intern", "London, UK", "https://boards.greenhouse.io/acme/jobs/1"),
                ("Data Intern", "Remote", "https://boards.greenhouse.io/acme/jobs/2"),
                ("Software Intern", "Berlin, Germany", "https://boards.greenhouse.io/acme/jobs/3")],
         "wd": [("Software Intern", "Toronto, ON, Canada", "https://big.wd5.myworkdayjobs.com/Ext/job/T/A_1")]}
_calls = []


def _wd(seed, seen_urls=None):
    _calls.append(seen_urls is None)
    return [_job(seed, *x) for x in _open["wd"]]


_keep = (_w.DIR, _w.STATE, _w.FETCH, _w.workday, _w.WD_PAUSE)
_w.DIR, _w.WD_PAUSE, _w.workday = _data, 0, _wd
_w.FETCH = {"greenhouse": lambda s: [_job(s, *x) for x in _open["gh"]], "icims": lambda s: []}


def _run(*args):
    import contextlib, io
    _w.SEEN_BOARDS.clear(); _w.DEEP_DUE.clear(); _w.FULL_DUE.clear(); _w.BUSY_ATS.clear(); _w.NO_ANSWER.clear()
    with contextlib.redirect_stdout(io.StringIO()):
        return _w.main(["--state", _state, *args])


_get = lambda n: _json.load(open(_os.path.join(_state, n)))
_run("--skip-workday"); _run("--only-workday")
_r = _get("roles.json")
check(sorted(u[-1] for u in _r) == ["1", "2"], "watch: roles up on the first read are kept, an unclear place too, elsewhere not", str(sorted(_r)))
check(_get("new.json") == [] and _get("new_workday.json") == [], "watch: a first read reports nothing as new")
check(sorted(_os.listdir(_state)) == ["new.json", "new_workday.json", "roles.json", "roles_workday.json", "seen.json", "seen_workday.json", "status.json", "status_workday.json"],
      "watch: each watcher writes only its own files", str(sorted(_os.listdir(_state))))

# Both find something at the same time: whoever saves last, both finds end up in new.json.
_open["gh"].append(("Platform Intern", "Leeds, UK", "https://boards.greenhouse.io/acme/jobs/4"))
_open["wd"].append(("AI Intern", "Toronto, ON, Canada", "https://big.wd5.myworkdayjobs.com/Ext/job/T/B_2"))
_before = {n: open(_os.path.join(_state, n)).read() for n in _os.listdir(_state)}
_run("--only-workday")
check(all(open(_os.path.join(_state, n)).read() == v for n, v in _before.items() if "_workday" not in n), "watch: the Mac leaves the runner's files alone")
_run("--skip-workday"); _run("--skip-workday")
check(sorted(x["title"] for x in _get("new.json")) == ["AI Intern", "Platform Intern"], "watch: the runner's list carries both finds, once", str([x["title"] for x in _get("new.json")]))
check([x["title"] for x in _get("new_workday.json")] == ["AI Intern"], "watch: the Mac's list holds its own finds")
check(all("myworkdayjobs.com" in u for u in _get("seen_workday.json")["urls"]), "watch: the Mac's file holds only Workday links")

# A role taken down leaves roles.json at once when its board is read whole.
_open["gh"].pop(0); _run("--skip-workday")
check("https://boards.greenhouse.io/acme/jobs/1" not in _get("roles.json"), "watch: a role taken down is dropped")
_w.FETCH["greenhouse"] = lambda s: (_ for _ in ()).throw(_w.urllib.error.URLError("down")); _run("--skip-workday")
check(len(_get("roles.json")) == 2, "watch: a board that cannot be read keeps its roles", str(len(_get("roles.json"))))

_x = lambda src, last: {"source": src, "last_seen": last}
_rs = {"a": _x("workday:b1", "2027-01-01"), "b": _x("workday:b2", "2027-01-01"), "c": _x("workday:b1", "2027-01-18"), "d": _x("lever:gone", "2026-10-01")}
check(sorted(_w.prune_roles(_rs, {}, {"b1": "2027-01-20"}, "2027-01-20")) == ["b", "c"],
      "watch: a searched site drops a role after later full searches miss it, not while the site goes unread")
_p = _w.merge_new([{"id": "1", "first_seen": "2026-12-02"}], [{"id": "1", "first_seen": "2026-12-01"}, {"id": "2", "first_seen": "2026-12-03"}])
check([(x["id"], x["first_seen"]) for x in _p] == [("2", "2026-12-03"), ("1", "2026-12-01")], "watch: lists of finds merge by role, earliest sighting kept")
check(_calls[0] is True and _calls[1] is False, "watch: Workday is searched in full the first time, then only for new pages", str(_calls))

# A system that has stopped answering costs a dozen tries a pass, not hundreds.
_n = []
_w.NO_ANSWER.clear()
_w.FETCH["icims"] = lambda s: (_n.append(1), (_ for _ in ()).throw(_w.urllib.error.URLError("no such host")))[0]
_errs = [_w.read_board(_board("icims", f"s{i}.icims.com", "S"), {})[2] for i in range(40)]
check(len(_n) == _w.DEAD_AFTER and _errs[-1].startswith("no answer"), "watch: a dead system is left after a dozen sites", str(len(_n)))
_w.NO_ANSWER.clear()
_w.DIR, _w.STATE, _w.FETCH, _w.workday, _w.WD_PAUSE = _keep
_shutil.rmtree(_d)

# A place read from the posting itself is kept when later passes only see the list's vague one.
_sd = {"company": "Acme", "ats": "avature", "board": "a.com/careers"}
_row = {"company": "Acme", "ats": "avature", "board": "a.com/careers", "title": "Data Intern", "url": "u1", "posted": "", "locations": ["McLean, VA, US"], "countries": ["US"]}
_kept = {}
_w.update_roles(_kept, _sd, [_row], {}, "2027-01-01")
_w.update_roles(_kept, _sd, [dict(_row, locations=[], countries=["??"])], {"u1": "2027-01-01"}, "2027-01-02")
check("McLean, VA, US" in _kept["u1"]["locations"], "watch: a known place is not lost", str(_kept))

# Searched sites get a fixed time in each pass; the ones left over come first in the next. A board found without a company gets a name.
check(_w.board_name("cadence.wd1/University_CST") == "Cadence" and _w.board_name("careers.acme.com") == "Acme", "watch: a name for a nameless board")
_d2 = _tempfile.mkdtemp(); _s2 = _os.path.join(_d2, "state"); _os.makedirs(_s2)
_json.dump([_board("icims", f"s{n}.icims.com", f"S{n}") for n in range(3)] + [_board("greenhouse", "acme", "Acme")], open(_os.path.join(_d2, "boards.json"), "w"))
_json.dump([{"ats": "greenhouse", "board": "no-name", "company": None}], open(_os.path.join(_s2, "discovered.json"), "w"))
_json.dump({"boards": {}, "urls": {}, "last_read": {"s0.icims.com": "2026-01-02", "s1.icims.com": "2026-01-01"}}, open(_os.path.join(_s2, "seen.json"), "w"))
_was = (_w.DIR, _w.STATE, _w.FETCH, _w.SEARCH_MINUTES)
_w.DIR, _w.STATE, _state = _d2, _s2, _s2
_order = []
_w.FETCH = {"greenhouse": lambda s: [_job(s, "Data Intern", "London, UK", "https://x.com/" + s["board"])], "icims": lambda s: _order.append(s["board"]) or []}
_w.SEARCH_MINUTES = -1
_run("--skip-workday")
check(not _order and _get("roles.json")["https://x.com/no-name"]["company_name"] == "No Name", "watch: no time left for searches, the other boards still read", str(_order))
_w.SEARCH_MINUTES = 5
_run("--skip-workday")
check(sorted(_order) == ["s0.icims.com", "s1.icims.com", "s2.icims.com"], "watch: the sites left over are read next time", str(_order))
# A site that always answers 429 goes to the back of the line and does not stop the other employers' sites.
def _icims(s):
    if s["board"] == "s1.icims.com":
        raise _w.urllib.error.HTTPError("u", 429, "busy", {}, None)
    return []


_w.FETCH = dict(_w.FETCH, icims=_icims)
_sn = _get("seen.json"); _sn["last_read"].clear(); _json.dump(_sn, open(_os.path.join(_s2, "seen.json"), "w"))
_run("--skip-workday")
_st = _get("status.json")
check(_st["s0.icims.com"] == _st["s2.icims.com"] == "ok 0" and _st["s1.icims.com"].startswith("error busy") and "s1.icims.com" in _get("seen.json")["last_read"],
      "watch: one busy site does not stop the others", str(_st))
_w.DIR, _w.STATE, _w.FETCH, _w.SEARCH_MINUTES = _was

# Workday hosts share the time: the board that has waited longest is read next, whatever the size of its host, and never two of a host at once.
_d3 = _tempfile.mkdtemp(); _s3 = _os.path.join(_d3, "state"); _os.makedirs(_s3)
_big = [f"c{n}.wd1/Ext" for n in range(20)]
_json.dump([_board("workday", b, "Co") for b in _big + ["tiny.wd103/Ext", "late.wd504/Ext"]], open(_os.path.join(_d3, "boards.json"), "w"))
_json.dump({"boards": {}, "urls": {}, "last_try": dict({b: "2026-01-02" for b in _big}, **{"late.wd504/Ext": "2026-01-03"})}, open(_os.path.join(_s3, "seen_workday.json"), "w"))
_was = (_w.DIR, _w.STATE, _w.workday, _w.WD_PAUSE, _w.WD_HOSTS)
_w.DIR, _w.STATE, _w.WD_PAUSE, _w.WD_HOSTS, _state = _d3, _s3, 0, 1, _s3
_order, _on, _clash = [], [], []


def _slow(s, seen_urls=None):
    import time
    host = s["board"].split("/")[0].split(".")[-1]
    _clash.append(host in _on); _on.append(host); _order.append(s["board"]); time.sleep(0.002); _on.remove(host)
    return []


_w.workday = _slow
_run("--only-workday")
check(_order[0] == "tiny.wd103/Ext" and _order[-1] == "late.wd504/Ext" and len(_order) == 22, "watch: a small Workday host is not left behind the big ones", str(_order))
_order.clear(); _w.WD_HOSTS = 3
_run("--only-workday")
check(len(set(_order)) == 22 and not any(_clash), "watch: every board once, one at a time on each host", str(_order))


def _refuse(s, seen_urls=None):
    _order.append(s["board"])
    if ".wd1/" in s["board"]:
        raise _w.urllib.error.HTTPError("u", 429, "busy", {}, None)
    return []


_order.clear(); _w.workday = _refuse
_run("--only-workday")
check(sum(".wd1/" in b for b in _order) == _w.WD_GIVE_UP and len(_order) == _w.WD_GIVE_UP + 2, "watch: a host that refuses is left alone, the others go on", str(_order))
_order.clear()
_run("--only-workday", "--workday-minutes", "-1")
check(not _order, "watch: no Workday board is started after the time is up", str(_order))
_w.DIR, _w.STATE, _w.workday, _w.WD_PAUSE, _w.WD_HOSTS = _was
_shutil.rmtree(_d3)
