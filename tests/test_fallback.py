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

# watch.py: boards found in posting links (tools/companies.py -> discovered.json in the state folder) are read too:
# recent companies every pass, the rest like wide boards; Workday ones go through the Workday loop; known boards are not doubled.
_wd2 = _wt.mkdtemp()
with open(_wo.path.join(_wd2, "boards.json"), "w") as _f:
    _wj.dump([{"company": "A", "ats": "greenhouse", "board": "a"}], _f)
with open(_wo.path.join(_wd2, "discovered.json"), "w") as _f:
    _wj.dump([{"company": "A", "ats": "greenhouse", "board": "A", "recent": True},
              {"company": "B", "ats": "lever", "board": "b", "recent": True},
              {"company": "C", "ats": "ashby", "board": "c", "recent": False},
              {"company": "R", "ats": "workday", "board": "rbc.wd3/RBCEARLYTALENT1", "recent": True},
              {"company": "X", "ats": "nosuchsystem", "board": "x", "recent": True}], _f)
_read = []
_orig = (_watch.DIR, _watch.read_board)
_watch.DIR = _wd2
_watch.read_board = lambda s, u: (_read.append(s["board"]) or (s, [], ""))
try:
    with _wc.redirect_stdout(_wio.StringIO()):
        _watch.main(["--state", _wd2])
    check(sorted(_read) == ["a", "b", "c", "rbc.wd3/RBCEARLYTALENT1"], "watch: discovered boards read, duplicates and unknown systems skipped", str(_read))
    _read.clear()
    with _wc.redirect_stdout(_wio.StringIO()):
        _watch.main(["--state", _wd2])
    check("c" not in _read and "b" in _read, "watch: discovered boards of quiet companies wait like wide boards", str(_read))
finally:
    _watch.DIR, _watch.read_board = _orig

# watch.py: a Workday board read before gets the quick newest-first check (no search words), paging only while the
# page ends in postings from today; a board due its daily keyword search gets the full search.
import crawl as _crawl
_calls = []


def _fake_get(url, body=None, tries=3):
    _calls.append(body)
    if body["searchText"]:
        return {"jobPostings": []}
    page = body["offset"] // 20
    when = "Posted Today" if page == 0 else "Posted 30+ Days Ago"
    return {"jobPostings": [{"title": f"Software Intern {page}-{i}", "externalPath": f"/job/x/{page}-{i}", "locationsText": "Toronto", "postedOn": when}
                            for i in range(20)]}


_og = (_crawl.get, _watch.WD_PAUSE)
_crawl.get, _watch.WD_PAUSE = _fake_get, 0
try:
    _seed = {"company": "R", "ats": "workday", "board": "rbc.wd3/RBCEARLYTALENT1"}
    _rows = _watch.workday(_seed, seen_urls={})
    check(len(_calls) == 2 and all(c["searchText"] == "" for c in _calls) and len(_rows) == 40,
          "watch: Workday quick check reads newest-first pages until one ends before today", str(len(_calls)))
    _calls.clear()
    _watch.DEEP_DUE[_seed["board"]] = True
    _watch.workday(_seed, seen_urls={})
    check(_calls and all(c["searchText"] for c in _calls), "watch: Workday keyword search when due", str(_calls[:2]))
finally:
    _crawl.get, _watch.WD_PAUSE = _og
    _watch.DEEP_DUE.clear()

# tools/companies.py: posting links -> the career board watch.py reads.
_sys.path.insert(0, _wo.path.join(ROOT, "tools"))
import companies as _co
for _u, _b in [("https://rbc.wd3.myworkdayjobs.com/en-US/RBCEARLYTALENT1/job/TORONTO/XMLNAME-2027_R1", ("workday", "rbc.wd3/RBCEARLYTALENT1")),
               ("https://cibc.wd3.myworkdayjobs.com/search/job/Chicago-IL/x_261", ("workday", "cibc.wd3/search")),
               ("https://intel.wd1.myworkdayjobs.com/en-US", None),
               ("https://boeing.wd1.myworkdayjobs.com/external_recall/job/x", None),
               ("https://job-boards.greenhouse.io/roblox/jobs/123", ("greenhouse", "roblox")),
               ("https://boards.greenhouse.io/embed/job_app?for=Stripe&token=1", ("greenhouse", "stripe")),
               ("https://jobs.lever.co/tri/abc", ("lever", "tri")),
               ("https://jobs.ashbyhq.com/openai/123", ("ashby", "openai")),
               ("https://techinsights.applytojob.com/apply/bhcd7JN3Lw/x", ("jazzhr", "techinsights")),
               ("https://beli.breezy.hr/p/7faefc00059e-x", ("breezy", "beli")),
               ("https://csjobs.ca/jobs/1/x-at-rbc", None)]:
    check(_co.board_of(_u) == _b, "companies: board of " + _u, str(_co.board_of(_u)))
check(_co.key("Royal Bank of Canada") == _co.key("RBC") and _co.key("Meta Platforms, Inc.") == _co.key("Meta"), "companies: name aliases")
check(_co.careers_site("https://csjobs.ca/jobs/1") == "" and _co.careers_site("https://jobs.apple.com/x") == "https://jobs.apple.com", "companies: careers site")

# crawl.py: big-company readers parse the shapes their search pages return (checked in a browser 18 Dec 2026).
import json as _bj
_ob = (_crawl.get, _crawl._text, _crawl.PAUSE)
_crawl.PAUSE = 0
try:
    _crawl.get = lambda url, body=None, tries=3: {"jobs": [{"id": "1", "title": "Software Dev Engineer Intern", "posted_date": "December 18, 2026",
                                                            "normalized_location": "London, GBR", "job_path": "/en-gb/jobs/1/sde-intern", "country_code": "GBR"}]}
    _a = _crawl.amazon({"company": "Amazon", "ats": "amazon", "board": "amazon"})
    check(len(_a) == 1 and _a[0]["url"] == "https://www.amazon.jobs/en/jobs/1/sde-intern" and _a[0]["posted"] == "2026-12-18", "crawl: amazon reader", str(_a[:1]))
    _g = [["111", "Software Engineering Intern, 2027", "u", None, None, None, None, None, None, [["London, UK", [], "London", "", "", "GB"]]]]
    _crawl._text = lambda url, body=None, headers=None: "x AF_initDataCallback({key: 'ds:1', hash: '2', data:" + _bj.dumps([_g, None, 1, 20]) + ", sideChannel: {}});"
    _r = _crawl.google({"company": "Google", "ats": "google", "board": "google"})
    check(len(_r) == 1 and _r[0]["title"] == "Software Engineering Intern, 2027" and _r[0]["hints"] == ["GB"], "crawl: google reader", str(_r[:1]))
    _ap = {"loaderData": {"search": {"searchResults": [{"positionId": "200", "postingTitle": "SWE Intern", "transformedPostingTitle": "swe-intern",
                                                        "postDateInGMT": "2026-12-16T11:08:42Z", "locations": [{"city": "London", "countryName": "United Kingdom"}]}]}}}
    _crawl._text = lambda url, body=None, headers=None: 'window.__staticRouterHydrationData = JSON.parse(' + _bj.dumps(_bj.dumps(_ap)) + ');'
    _r = _crawl.apple({"company": "Apple", "ats": "apple", "board": "apple"})
    check(len(_r) == 1 and _r[0]["url"].endswith("/details/200/swe-intern") and _r[0]["locations"] == ["London, United Kingdom"], "crawl: apple reader", str(_r[:1]))
    _tk = {"data": {"job_post_list": [{"id": "9", "title": "Software Engineer Intern - 2027 Start", "city_info": {"en_name": "Toronto", "parent": {"en_name": "Canada", "parent": None}}},
                                      {"id": "8", "title": "SWE Intern", "city_info": {"en_name": "Singapore", "parent": None}}]}}
    _crawl._text = lambda url, body=None, headers=None: _bj.dumps(_tk)
    _r = _crawl.tiktok({"company": "TikTok", "ats": "tiktok", "board": "tiktok"})
    check([x["url"] for x in _r] == ["https://lifeattiktok.com/search/9"], "crawl: tiktok reader keeps UK/US/CA", str(_r))
finally:
    _crawl.get, _crawl._text, _crawl.PAUSE = _ob

# tools/cc_boards.py + tools/census.py: boards found on the open web, counted for tech roles in the UK, US and Canada.
import cc_boards as _cc  # noqa: E402
import census as _cen  # noqa: E402
check(_cc.board("https://boards.greenhouse.io/stripe/jobs/1", "greenhouse") == ("greenhouse", "stripe"), "cc_boards: greenhouse link")
check(_cc.board("https://acme.bamboohr.com/careers/12", "bamboohr") == ("bamboohr", "acme")
      and _cc.board("https://www.bamboohr.com/x", "bamboohr") is None, "cc_boards: bamboohr subdomain")
check(_cc.board("https://ats.rippling.com/en-GB/acme/jobs/1", "rippling") == ("rippling", "acme"), "cc_boards: rippling slug")
check(_cc.name("workday", "nvidia.wd5/NVIDIAExternalCareerSite") == "Nvidia", "cc_boards: name from tenant")
_n = _cen.count([{"title": "Software Engineer", "locations": ["London, UK"]}, {"title": "Barista", "locations": ["Toronto, ON"]},
                 {"title": "Data Analyst", "locations": ["Austin, TX"]}, {"title": "ML Engineer", "locations": ["Berlin, Germany"]}])
check(_n[0] == 4 and _n[1] == 3 and _n[2] == {"UK": 1, "US": 1}, "census: counts tech roles by country", str(_n))
# tools/interndb.py: InternDB's employer list -> boards we do not know yet (no network: the job systems are faked).
import interndb as _idb  # noqa: E402
import tempfile as _idt  # noqa: E402
import urllib.error as _ide  # noqa: E402
check(_idb.addresses("Credit Karma") == ["greenhouse:creditkarma", "ashby:creditkarma", "ashby:credit-karma", "lever:creditkarma", "lever:credit-karma"],
      "interndb: addresses for a two-word name", str(_idb.addresses("Credit Karma")))
check(_idb.addresses("Kardium Inc") == ["greenhouse:kardium"] and _idb.addresses("Frontier") == ["greenhouse:frontier"] and _idb.addresses("3M") == [],
      "interndb: short or everyday names only tried where the board names its owner", str(_idb.addresses("Kardium Inc")))
check(_idb.same_name("Coursera, Inc.", "Coursera") and _idb.same_name("Fidelity Investments", "Fidelity") and _idb.same_name("Hub Spot", "HubSpot")
      and not _idb.same_name("Checkr", "Check") and not _idb.same_name("", "Check"), "interndb: a board's name must be the employer's")


def _idb_get(url):
    _idb_get.asked.append(url)
    if url.endswith("/v1/boards/qwertia"):
        return {"name": "Qwertia"}
    if url.endswith("/v1/boards/qwertia/jobs"):
        return {"jobs": [{"title": "Software Engineer Intern"}]}
    if url.endswith("/v1/boards/zzcheck"):
        return {"name": "Zzcheckr"}  # someone else's board
    if url.endswith("/v1/boards/zzemptyco"):
        return {"name": "Zzemptyco"}
    if url.endswith("/v1/boards/zzemptyco/jobs"):
        return {"jobs": []}
    if "api.lever.co/v0/postings/zzquantum-health?" in url:
        return [{"text": "Analyst"}]
    if "/v1/boards/zzbusyco" in url:
        raise _ide.HTTPError(url, 429, "busy", {}, None)
    raise _ide.HTTPError(url, 404, "not found", {}, None)


with _idt.TemporaryDirectory() as _d:
    import datetime as _iddt
    import json as _idj
    import os as _ido
    with open(_ido.path.join(_d, "cc_boards.json"), "w") as _f:
        _idj.dump([{"company": "Zzknownco", "ats": "greenhouse", "board": "zzknownco"}], _f)
    with open(_ido.path.join(_d, "companies.json"), "w") as _f:
        _idj.dump([{"company": "Zzloblaw Companies"}, {"company": "Zzknownco"}], _f)
    _rows = [{"name": n, "reviewCount": r, "countryStats": {"Canada": {"reviewCount": r}, "US": {"reviewCount": 0}}}
             for n, r in (("Zzknownco", 9), ("Qwertia", 2), ("Zzcheck", 0), ("Zzemptyco", 0), ("Zzquantum Health", 0), ("Zzloblaw", 2), ("Zzbell", 1), ("Zzbusyco", 0))]
    _idb_get.asked = []
    _day = _iddt.date(2026, 12, 21)
    _s = _idb.run(_d, _rows, get=_idb_get, today=_day, pause=0)
    _b = _idj.load(open(_ido.path.join(_d, "interndb_boards.json")))
    _st = _idj.load(open(_ido.path.join(_d, "interndb.json")))
    check(sorted((x["ats"], x["board"], x["company"]) for x in _b) == [("greenhouse", "qwertia", "Qwertia"), ("lever", "zzquantum-health", "Zzquantum Health")],
          "interndb: keeps boards that exist, are the employer's and have a posting", str(_b))
    check(not any("/boards/zzknownco" in u for u in _idb_get.asked), "interndb: a board already known is not asked for again")
    check([u["company"] for u in _st["unmatched"]] == ["Zzbell", "Zzbusyco", "Zzcheck", "Zzemptyco"] and _st["unmatched"][0]["reviewed_in"] == "Canada",
          "interndb: lists employers with no board and not in the directory, most reviewed first", str(_st["unmatched"]))
    check("greenhouse:zzbusyco" not in _st["tried"] and _st["tried"].get("greenhouse:zzcheck") == "2026-12-21", "interndb: an unanswered check is asked again next run", str(_st["tried"]))
    check("greenhouse|qwertia" in {x["key"] for x in _cen.universe(_d)}, "census: reads the boards interndb.py found")
    _idb_get.asked = []
    _s2 = _idb.run(_d, _rows, get=_idb_get, today=_day + _iddt.timedelta(days=7), pause=0)
    check(_s2["new_this_run"] == 0 and _s2["boards_found"] == 2 and all("zzbusyco" in u for u in _idb_get.asked),
          "interndb: a week later only the unanswered employer is asked again", str(_idb_get.asked))
    _idb_get.asked = []
    _idb.run(_d, _rows, get=_idb_get, today=_day + _iddt.timedelta(days=40), pause=0)
    check(any("/boards/zzcheck" in u for u in _idb_get.asked) and not any("qwertia" in u for u in _idb_get.asked),
          "interndb: boards not found are retried after a month, found ones are not", str(_idb_get.asked))
# Late runs: every message since the newest saved one is read, not only the latest 100.
_all = [{"id": str(i)} for i in range(1000, 1450)]
def _dfetch(path, token):
    import re as _re
    b = _re.search(r"before=(\d+)", path)
    m = [x for x in _all if not b or int(x["id"]) < int(b.group(1))]
    return sorted(m, key=lambda x: -int(x["id"]))[:100]
_sl = _dc.time.sleep; _dc.time.sleep = lambda s: None
check(len({m["id"] for m in _dc.messages("c", "t", 1200, _dfetch)} & {str(i) for i in range(1201, 1450)}) == 249, "discord: a long gap between runs is read back in full")
check(len(_dc.messages("c", "t", 0, _dfetch)) == 100, "discord: the first read of a channel takes the latest 100")
_dc.time.sleep = _sl
