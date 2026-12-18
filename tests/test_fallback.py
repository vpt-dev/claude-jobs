# No-Claude job feed (fallback/feed.py). Run through tests/run.py, which supplies check() and ROOT.
import sys as _sys

_sys.path.insert(0, ROOT)
from fallback import feed as _fb  # noqa: E402

_rules = {"types": ["Internship"], "countries": ["UK", "CA", "US"], "us_software_only": True, "us_citizens_only_ok": False,
          "categories": ["Software", "Data & AI"], "terms_ok": ["Summer 2027", "2027 start"], "undated_ok": True,
          "drop_ruled_out": True, "keep_days": 120}


def _row(company, title, countries, url, fit="U", terms=(), sponsor="", posted="2026-12-01"):
    return dict(company=company, title=title, locs=["x"], countries=list(countries), type="", cat="", url=url, posted=posted,
                pay="", tier="", sponsor=sponsor, srcs=["t"], terms=list(terms), id="", seen="", deadline="", fit=fit, fit_note="")


_j = _fb.judge
check(_j(_row("A", "Software Engineer Intern", ["UK"], "u"), _rules) == "", "fallback: UK SWE intern kept")
check(_j(_row("A", "Data Science Intern", ["US"], "u"), _rules) == "US non-software", "fallback: US data role dropped")
check(_j(_row("A", "Data Science Intern", ["CA"], "u"), _rules) == "", "fallback: Canada data role kept")
check(_j(_row("A", "Quant Research Intern", ["UK"], "u"), _rules) == "category", "fallback: quant dropped")
check(_j(_row("A", "Software Engineer, New Grad", ["UK"], "u"), _rules) == "type", "fallback: new grad dropped by default")
check(_j(_row("A", "Software Engineer Intern", ["DE"], "u"), _rules) == "country", "fallback: other countries dropped")
check(_j(_row("A", "Software Engineer Intern", ["UK"], "u", terms=["Fall 2026"]), _rules) == "term", "fallback: wrong term dropped")
check(_j(_row("A", "iOS Engineer, Internship (Summer 2026)", ["US"], "u"), _rules) == "term", "fallback: other term in title dropped")
check(_j(_row("A", "Software Engineer Intern - 2027 Summer", ["US"], "u"), _rules) == "", "fallback: '2027 Summer' kept")
check(_j(_row("A", "Software Engineer Intern", ["US"], "u", sponsor="Citizens only"), _rules) == "US citizens only", "fallback: US citizens only")
check(_j(_row("A", "Software Engineer Intern", ["UK"], "u", fit="X"), _rules) == "ruled out", "fallback: ruled out dropped")
check(_j(_row("A", "Senior Software Engineer Intern", ["UK"], "u"), _rules) != "", "fallback: senior dropped")
check(_fb.ats_of("https://boards.greenhouse.io/x/jobs/1") == ("Greenhouse", "no"), "fallback: Greenhouse needs no login")
check(_fb.ats_of("https://x.wd5.myworkdayjobs.com/en-US/y/job/1") == ("Workday", "yes"), "fallback: Workday needs login")

# One pick per company: software beats data; UK/Canada beats the US.
_fb.from_site = lambda site: [_row("Acme", "Data Science Intern", ["UK"], "https://a/1"),
                              _row("Acme", "Software Engineer Intern", ["UK"], "https://a/2"),
                              _row("Beta", "Software Engineer Intern", ["US"], "https://b/1"),
                              _row("Beta", "Software Engineer Intern", ["CA"], "https://b/2"),
                              _row("Beta", "Software Engineer Intern", ["CA"], "https://b/2")]
_out = _fb.build("unused", _rules, {}, live=False)
_picks = {r["company"]: r["link"] for r in _out if r["pick"]}
check(len(_out) == 4, "fallback: duplicate link counted once", len(_out))
check(_picks == {"Acme": "https://a/2", "Beta": "https://b/2"}, "fallback: one pick per company", _picks)

# YC (startups.py yc.json) and career-site (watch.py new.json) files.
import json as _json
import os as _os
import tempfile as _tempfile
_d = _tempfile.mkdtemp()
_p = _os.path.join(_d, "yc.json")
_json.dump({"listings": [{"company_name": "Bree", "title": "Software Engineer (Co-op)", "locations": ["Toronto, ON"],
                          "url": "https://www.ycombinator.com/companies/bree/jobs/1", "sponsorship": "US citizen/visa only",
                          "active": True, "terms": []},
                         {"company_name": "Old", "title": "SWE Intern", "locations": ["NYC"], "url": "https://x/2", "active": False}]},
           open(_p, "w"))
_yc = _fb.from_watch(_p, "YC")
check(len(_yc) == 1 and _yc[0]["srcs"] == ["YC"] and _yc[0]["sponsor"] == "Citizens only", "fallback: YC file read, inactive skipped", _yc)
check(_fb.category("Quantum Software Intern") == "Software", "fallback: quantum is not quant")

# "show": every technical role is listed, but only apply-rule roles get the pick.
_show = dict(_rules, show={"types": ["Internship", "New Grad"], "countries": ["UK", "CA", "US"],
                           "categories": ["Software", "Data & AI", "Quant", "Hardware", "Product", "Analyst"]})
_fb.from_site = lambda site: [_row("Qco", "Quant Research Intern", ["UK"], "https://q/1"),
                              _row("Gco", "Software Engineer, New Grad", ["US"], "https://g/1"),
                              _row("Mco", "Marketing Intern", ["UK"], "https://m/1"),
                              _row("Sco", "Software Engineer Intern", ["UK"], "https://s/1")]
_out = _fb.build("unused", _show, {}, live=False)
check({r["company"] for r in _out} == {"Qco", "Gco", "Sco"}, "fallback show: technical roles listed, non-tech not", [r["company"] for r in _out])
check({r["company"] for r in _out if r["pick"]} == {"Sco"}, "fallback show: only apply-rule roles picked", [(r["company"], r["pick"]) for r in _out])
check(all(r["fit_note"].startswith("Not an apply pick") for r in _out if r["company"] != "Sco"), "fallback show: note says why no pick")

# Discord posts read by Veer's bot (discord_feed.py) -> listings the feed and the list poller read.
import discord_feed as _dc  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402

_dm = json.load(open(os.path.join(ROOT, "tests", "fixtures", "discord_messages.json")))
_dl = _dc.parse(_dm, "discord")
check([(x["company_name"], x["title"]) for x in _dl] == [("CGI", "AI Software Developer"), ("Global Partners", "Data Engineer Intern"),
      ("Casca", "Engineering Intern")], "discord: company and role from bot cards and a person's post", _dl)
check(_dl[0]["locations"] == ["Edmonton, AB"] and _dl[0]["terms"] == ["Summer 2027"], "discord: location and term from card fields")
check(_dl[1]["locations"] == ["Newton, MA"], "discord: location from card description")
check(all("happenstance" not in x["url"] and "discord.com" not in x["url"] for x in _dl), "discord: no ad or Discord links")
_dw = _fb.from_watch(os.path.join(ROOT, "tests", "fixtures", "discord_messages.json"))
check(_dw == [], "discord: raw API messages are not mistaken for listings")

# Frogg (Canadian internships JSON) and Hacker News "Who is hiring" intern posts (alerts/lists.py).
from alerts import lists as _L  # noqa: E402

_fr = _L.frogg_rows([{"company": "A Co", "role": "Software Developer Intern", "location": "Toronto, ON, Canada", "term": "Summer 2027",
                      "link": "https://x.com/j/1?utm_source=frogg", "date_posted": "2026-12-17", "status": "open"},
                     {"company": "B Co", "role": "Data Intern", "location": "Ottawa", "term": "-", "link": "https://y.com/2",
                      "date_posted": "2026-12-01", "status": "closed"}])
check(len(_fr) == 1 and _fr[0]["title"] == "Software Developer Intern" and _fr[0]["terms"] == ["Summer 2027"], "frogg: open rows only", _fr)
check(_L.hn_post('Acme | Software Engineering Intern | Toronto, ON | ONSITE<p>Apply <a href="https://acme.com/jobs/1">here</a>')
      == ("Acme", "Software Engineering Intern", "Toronto, ON", "https://acme.com/jobs/1"), "hn: intern post parsed")
check(_L.hn_post("Big Co | Senior Engineer | Remote") is None, "hn: non-intern post skipped")

# watch.py: wide boards (tools/wide_boards.py) are read WIDE_PER_PASS at a time, then not again for WIDE_EVERY minutes.
import tempfile as _wt, json as _wj, os as _wo, io as _wio, contextlib as _wc
import watch as _watch
_wd = _wt.mkdtemp()
with open(_wo.path.join(_wd, "boards.json"), "w") as _f:
    _wj.dump([{"company": "A", "ats": "greenhouse", "board": "a"}], _f)
with open(_wo.path.join(_wd, "wide_boards.json"), "w") as _f:
    _wj.dump([{"company": f"W{i}", "ats": "lever", "board": f"w{i}"} for i in range(5)] + [{"company": "A", "ats": "greenhouse", "board": "A"}], _f)
_read = []
_orig = (_watch.DIR, _watch.read_board, _watch.WIDE_PER_PASS)
_watch.DIR, _watch.WIDE_PER_PASS = _wd, 3
_watch.read_board = lambda s, u: (_read.append(s["board"]) or (s, [], ""))
try:
    with _wc.redirect_stdout(_wio.StringIO()):
        _watch.main(["--state", _wd])
    check(sorted(_read) == ["a", "w0", "w1", "w2"], "watch: wide boards read 3 a pass, duplicates of boards.json skipped", str(_read))
    _read.clear()
    with _wc.redirect_stdout(_wio.StringIO()):
        _watch.main(["--state", _wd])
    check(sorted(_read) == ["a", "w3", "w4"], "watch: wide boards read recently wait their turn", str(_read))
finally:
    _watch.DIR, _watch.read_board, _watch.WIDE_PER_PASS = _orig
