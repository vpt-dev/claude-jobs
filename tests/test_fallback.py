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

# Reddit posts (reddit_feed.py): only posts that offer an early-career technical role, one listing per employer link.
import reddit_feed as _rf  # noqa: E402
_rp = json.load(open(os.path.join(ROOT, "tests", "fixtures", "reddit_posts.json")))
_rl = [x for p in _rp for x in _rf.listings_of(p, p.get("region", ""))]
_rt = {(x["company_name"], x["title"]) for x in _rl}
check(("Swish Analytics", "Data Science Intern") in _rt and ("Ramp", "Software Engineer Intern") in _rt and
      ("Wealthsimple", "Data Engineering Intern") in _rt and ("Acme Robotics", "Graduate Software Engineer") in _rt,
      "reddit: company and role from [Hiring] posts and link lists", _rt)
check(not any(x["reddit"]["id"] in ("a4", "a5", "a7", "a8") for x in _rl), "reddit: offers asked about, [For Hire], projects and senior non-tech dropped", _rl)
check(not any("medium.com" in x["url"] for x in _rl), "reddit: non-job links in a list skipped")
check([x["locations"] for x in _rl if x["company_name"] == "Shopify"] == [["Canada"]], "reddit: subreddit region when the post names no place")
check([x["locations"] for x in _rl if x["company_name"] == "Ramp"] == [["New York, NY"]], "reddit: place from the role's own line")
check(_rf.find_places("tell us about it") == [], "reddit: the word 'us' is not the US")
