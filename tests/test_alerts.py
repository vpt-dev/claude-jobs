import datetime as _datetime
# Job-alert email feed. Run through tests/run.py, which supplies check() and ROOT.
import json as _json
import os as _os
import shutil as _shutil
import sys as _sys
import tempfile as _tempfile

_sys.path.insert(0, ROOT)
from alerts import feed as _feed  # noqa: E402
import identity as _identity  # noqa: E402
from alerts.parse import parse as _parse  # noqa: E402

_body = open(_os.path.join(ROOT, "tests", "fixtures", "linkedin_alert.txt"), encoding="utf-8").read()
_src, _leads = _parse({"sender": "jobalerts-noreply@linkedin.com", "subject": "Veer: your job alert for X has been created", "body": _body})
check(_src == "linkedin", "alerts: LinkedIn sender", _src)
check([l["company"] for l in _leads] == ["Ededge Groups", "UK National Audit Office", "Honda Motor Europe Ltd", "Example Corp"],
      "alerts: LinkedIn digest companies", str(_leads))
check(_leads[1] == {"title": "Data Science Internship", "company": "UK National Audit Office", "location": "London Area, United Kingdom",
                    "board_id": "linkedin:4496719921"}, "alerts: LinkedIn block fields", str(_leads[1]))

_s, _one = _parse({"sender": "jobalerts-noreply@linkedin.com", "subject": "Software Engineer Intern - Summer 2027 at Monzo", "body": ""})
check(_one and _one[0]["company"] == "Monzo" and _one[0]["title"] == "Software Engineer Intern - Summer 2027", "alerts: single-job subject", str(_one))
_s, _none = _parse({"sender": "donotreply@jobalert.indeed.com", "subject": "Your job alert for x jobs in United Kingdom is now active", "body": "hi"})
check(_s == "confirmation" and not _none, "alerts: confirmation email has no jobs", _s)
_s, _none = _parse({"sender": "someone@example.com", "subject": "Hello", "body": "nothing here"})
check(_s == "unparsed" and not _none, "alerts: unknown format is not guessed", _s)

_tc = _feed.title_check
check(_tc("Data Analyst Intern", "Ededge Groups") == "agency or job board", "alerts: agency dropped")
check(_tc("Software Engineer, New Grad", "X") != "", "alerts: new grad dropped")
check(_tc("Quantitative Research Intern", "X") == "quant", "alerts: quant dropped", _tc("Quantitative Research Intern", "X"))
check(_tc("Software Engineering Co-op (Winter 2027)", "X") == "not summer 2027", "alerts: winter co-op dropped")
check(_tc("Marketing Intern", "X") == "non-tech", "alerts: marketing dropped")
check(_tc("Software Engineer Intern", "Monzo") == "", "alerts: SWE intern kept")
check(_tc("Undergraduate - Data Analytics & AI", "Honda") == "", "alerts: undergraduate data role kept")

# Harvest reads each email once; repeats across alerts are stored once; applied companies are skipped.
_tmp = _tempfile.mkdtemp()
try:
    with open(_os.path.join(_tmp, "log.tsv"), "w") as _f:
        _f.write("when\tgroup\tid\tcompany\ttitle\tstatus\tnote\turl\n2026-12-01T00:00:00Z\tU\tx\tHonda Motor Europe\tY\tapplied\t\tu\n")
    _em = _os.path.join(_tmp, "e.jsonl")
    with open(_em, "w") as _f:
        for _i in ("m1", "m2"):
            _f.write(_json.dumps({"id": _i, "date": "2026-12-02", "sender": "jobalerts-noreply@linkedin.com", "subject": "alert", "body": _body}) + "\n")
    _r = _feed.harvest(_em, _tmp)
    check(_r["read"] == ["m1", "m2"] and _r["repeat"] == 4, "alerts: same role in two emails stored once", str(_r))
    _st = {l["company"]: l["status"] for l in _feed.load_leads(_tmp)}
    check(_st["UK National Audit Office"] == "new" and _st["Honda Motor Europe Ltd"] == "dup:already applied"
          and _st["Ededge Groups"].startswith("filtered"), "alerts: lead statuses", str(_st))
    _r2 = _feed.harvest(_em, _tmp)
    check(_r2["read"] == [] and _r2["skipped_seen"] == 2, "alerts: an email is never read twice", str(_r2))
finally:
    _shutil.rmtree(_tmp)

# Fast list poller (alerts/lists.py): what it keeps, and that a listing is only ever looked at once.
from alerts import lists as _lists  # noqa: E402


def _li(title, locs, company="Acme", sponsor="", terms=("Summer 2027",), url="https://job-boards.greenhouse.io/acme/jobs/1"):
    return dict(key=company + title, src="simplify", company=company, title=title, locs=list(locs), url=url, posted="",
                terms=list(terms), sponsor=sponsor)


_j = lambda x, swe=frozenset(): _lists.judge(x, set(swe))[0]  # noqa: E731
check(_j(_li("Software Engineer Intern", ["London, UK"])) == "", "lists: UK SWE kept")
check(_j(_li("Data Science Intern", ["Toronto, ON, Canada"])) == "", "lists: Canada data role kept")
check(_j(_li("Data Science Intern", ["Toronto, ON, Canada"]), {"acme"}) != "", "lists: data role dropped when the company has a SWE intern")
check(_j(_li("Data Science Intern", ["New York, NY"])) != "", "lists: US data role dropped")
check(_j(_li("Software Engineer Intern", ["Austin, TX"], sponsor="U.S. Citizenship is Required")) != "", "lists: US citizens-only dropped")
check(_j(_li("Software Engineer Intern", ["Austin, TX"])) == "", "lists: US SWE kept")
check(_j(_li("Software Engineer Intern", ["Bangalore, India"])) != "", "lists: other countries dropped")
# YC startup pages (startups.py): their location and visa wording, and stale postings.
check(_j(_li("Software Engineer Intern", ["San Francisco, CA, US"])) == "", "lists: YC US location read")
check(_j(_li("Software Engineer Intern", ["Remote (US)"])) == "", "lists: YC remote US read")
check(_j(_li("Software Engineer Intern", ["London, England, GB"])) == "", "lists: YC London read")
check(_j(_li("Software Engineer Intern", ["Toronto, ON, CA"])) == "", "lists: YC Toronto read")
check(_j(_li("Software Engineer Intern", ["New York, NY, US"], sponsor="US citizen/visa only")) != "", "lists: YC citizen/visa only dropped")
check(_j(_li("Software Engineer Intern", ["London, England, GB"], sponsor="US citizen/visa only")) == "", "lists: YC visa note ignored outside the US")
check(_j(_li("Software Engineer Intern", ["London, UK"], url="https://apply.workable.com/acme/j/E8A0DF125D/apply")) != "",
      "lists: Workable posting dropped")
_old = dict(_li("Software Engineer Intern", ["Toronto, ON, CA"]), src="yc", posted="2025-01-01")
check(_j(_old) != "", "lists: YC posting over six months old dropped")
check(_j(_li("Software Engineer Intern", ["London, UK"], terms=("Fall 2026",))) != "", "lists: other terms dropped")
check(_lists.clean_url("https://x.com/j/1?gh_jid=1&utm_source=Simplify&ref=Simplify") == "https://x.com/j/1?gh_jid=1", "lists: tracking tags removed")

_tmp = _tempfile.mkdtemp()
try:
    _raw = _os.path.join(_tmp, "raw")
    _os.mkdir(_raw)
    _today = __import__("time").time()
    _rows = [{"id": "a", "company_name": "Monzo", "title": "Software Engineer Intern", "locations": ["London, UK"], "active": True,
              "url": "https://job-boards.greenhouse.io/monzo/jobs/9?utm_source=Simplify", "date_posted": int(_today), "terms": ["Summer 2027"]},
             {"id": "b", "company_name": "Monzo", "title": "Data Intern", "locations": ["London, UK"], "active": True,
              "url": "https://job-boards.greenhouse.io/monzo/jobs/8", "date_posted": int(_today), "terms": ["Summer 2027"]},
             {"id": "c", "company_name": "Old Co", "title": "Software Engineer Intern", "locations": ["London, UK"], "active": True,
              "url": "https://jobs.lever.co/old/1", "date_posted": int(_today) - 30 * 86400, "terms": ["Summer 2027"]}]
    for _src, _path in _lists.JSON_LISTS:
        with open(_os.path.join(_raw, _path.replace("/", "_")), "w") as _f:
            _json.dump(_rows if _src == "simplify" else [], _f)
    for _src, _path in _lists.MD_LISTS + _lists.TABLE_LISTS + _lists.RSS_LISTS + [_lists.ENGINE] + [w[:2] for w in _lists.WIDE_TABLES]:
        open(_os.path.join(_raw, _path.replace("/", "_")), "w").close()
    _s1 = _lists.poll(_tmp, raw_dir=_raw, site=_tmp)
    check(_s1["first_run"] and len(_s1["queued"]) == 1 and _s1["queued"][0].startswith("Monzo\tSoftware Engineer Intern"),
          "lists: first run queues one recent role per company, SWE first", str(_s1))
    _rows.append({"id": "d", "company_name": "Wise", "title": "Software Engineer Intern", "locations": ["London, UK"], "active": True,
                  "url": "https://jobs.lever.co/wise/2", "date_posted": int(_today) - 30 * 86400, "terms": []})
    with open(_os.path.join(_raw, _lists.JSON_LISTS[0][1].replace("/", "_")), "w") as _f:
        _json.dump(_rows, _f)
    _s2 = _lists.poll(_tmp, raw_dir=_raw, site=_tmp)
    check(_s2["new"] == 1 and [q.split("\t")[0] for q in _s2["queued"]] == ["Wise"], "lists: later runs queue only unseen listings", str(_s2))
    # A list read for the first time adds only its last week; header-matched tables and the Internship Engine JSON.
    _d = _datetime.date.today()
    _md = ("## Summer 2027 Internships\n| Company | Role | Location | Education | Application/Link | Date Added |\n|---|---|---|---|---|---|\n"
           "| Shopify | Software Engineering Intern | Toronto, ON | Undergrad | <a href=\"https://jobs.lever.co/shopify/1?utm_source=x\">Apply</a> | "
           + _d.strftime("%b %d") + " |\n| Old Co 2 | Software Engineer Intern | Toronto, ON | Undergrad | <a href=\"https://jobs.lever.co/old2/1\">Apply</a> | 3mo |\n"
           "## New Grad 2027\n| Company | Role | Location | Grad Date | Education | Application/Link | Date Added |\n|---|---|---|---|---|---|---|\n"
           "| Stripe | Software Engineer, New Grad | Toronto, ON | 2027 | BS | <a href=\"https://stripe.com/jobs/1\">Apply</a> | 1d |\n")
    with open(_os.path.join(_raw, _lists.TABLE_LISTS[1][1].replace("/", "_")), "w") as _f:
        _f.write(_md)
    with open(_os.path.join(_raw, _lists.ENGINE[1].replace("/", "_")), "w") as _f:
        _json.dump({"jobs": [{"id": "gh:1", "company": "Cohere", "title": "Software Engineer Intern", "season": "Summer 2027",
                              "location": "Toronto, ON, Canada", "url": "https://jobs.ashbyhq.com/cohere/1", "posted_at": _d.isoformat(),
                              "program": "Internship"},
                             {"id": "gh:2", "company": "Fallco", "title": "Software Engineer Intern", "season": "Fall 2026",
                              "location": "Toronto, ON, Canada", "url": "https://jobs.ashbyhq.com/fallco/1", "posted_at": _d.isoformat(),
                              "program": "Internship"}]}, _f)
    _s3 = _lists.poll(_tmp, raw_dir=_raw, site=_tmp)
    check(sorted(q.split("\t")[0] for q in _s3["queued"]) == ["Cohere", "Shopify"],
          "lists: new sources add recent internships only (no backlog, new grad or other terms)", str(_s3))
    _rss = ('<rss><channel><item><title>Software Engineering Intern at Acme</title><author>Acme</author>'
            '<link>https://www.realworkfromanywhere.com/jobs/1</link><pubDate>Fri, 18 Dec 2026 10:00:00 GMT</pubDate></item>'
            '<item><title>Senior Engineer at Acme</title><author>Acme</author><link>https://www.realworkfromanywhere.com/jobs/2</link>'
            '</item></channel></rss>')
    _r = _lists.rss_rows("rwfa", _rss)
    check(len(_r) == 1 and _r[0]["company"] == "Acme" and _r[0]["title"] == "Software Engineering Intern" and _r[0]["posted"] == "2026-12-18",
          "lists: RSS feed keeps intern titles, splits Role at Company", str(_r))
    check(_lists.md_date("12h") == _d.isoformat() and _lists.md_date("2026-01-02") == "2026-01-02" and _lists.md_date("n/a") == "",
          "lists: markdown dates")
finally:
    _shutil.rmtree(_tmp)

# Table lists: Markdown and HTML tables, header-mapped columns, the employer's link before the list's own page.
_md = ("| Company | Role | Location | Posted | Visa | **Apply** |\n|---|---|---|---|---|---|\n"
       "| **Monzo** | Software Engineer Intern 🆕 | London | 0d |  | [<img src=\"images/apply.png\">](https://job-boards.greenhouse.io/monzo/jobs/1?utm_source=zapply) |\n"
       "| ↳ | Data Intern | Greenwich | 3d |  | [Apply](https://jobs.lever.co/monzo/2) |\n"
       "| **Agg** | [Backend Intern](https://swejoblists.com/jobs/x-1) | NYC, NY | Dec 1 |\n")
_t = _lists.table_listings("t", _md, "United Kingdom")
check([(_x["company"], _x["title"]) for _x in _t] == [("Monzo", "Software Engineer Intern"), ("Monzo", "Data Intern"), ("Agg", "Backend Intern")],
      "lists: table rows read, ↳ keeps the company", str(_t))
check(_t[0]["url"] == "https://job-boards.greenhouse.io/monzo/jobs/1" and _t[0]["locs"] == ["London, United Kingdom"],
      "lists: table link cleaned, bare town gets the list's country", str(_t[0]))
check(_t[1]["posted"] == (__import__("datetime").date.today() - __import__("datetime").timedelta(days=3)).isoformat(), "lists: '3d' age read")
check(_identity.is_indirect(_t[2]["url"]), "lists: aggregator page marked indirect")
_ht = ('<table><thead><tr><th>Company</th><th>Role</th><th>Location</th><th>Application</th><th>Age</th></tr></thead><tbody>\n'
       '<tr><td><strong>Wise</strong></td><td>Software Engineer Intern</td><td>Toronto, ON</td>'
       '<td><a href="https://jobs.ashbyhq.com/wise/1"><img src="a.svg"></a> <a href="https://trueinterview.io/x">Prep</a></td><td>1d</td></tr></tbody></table>')
_h = _lists.table_listings("h", _ht)
check(len(_h) == 1 and _h[0]["url"] == "https://jobs.ashbyhq.com/wise/1" and _h[0]["locs"] == ["Toronto, ON"], "lists: HTML table read", str(_h))

# The poller treats any company in the apply log as done, not only applied ones.
_d = _tempfile.mkdtemp()
with open(_os.path.join(_d, "log.tsv"), "w", encoding="utf-8") as _f:
    _f.write("when\tgroup\tid\tcompany\ttitle\tstatus\tnote\turl\n"
             "2026-11-29T23:12:23Z\tU\tx\tJavelin Global Commodities\tSoftware Engineering Intern\tlater:question\t\t\n")
check("javelinglobalcommodities" in _feed.logged_companies(_d), "feed: skipped/later companies count as logged")
check("javelinglobalcommodities" not in _feed.applied_companies(_d), "feed: applied_companies still means applied")
_shutil.rmtree(_d)

# InternDock: sitemap ids, slug titles and the JobPosting on a page.
import interndock as _idk  # noqa: E402
_u = "https://www.interndock.com/internships/amgen/software-engineer-intern-summer-2027-00027295-28d1-455c-a3d9-46ffbcac1237"
check(_idk.page_id(_u) == "00027295-28d1-455c-a3d9-46ffbcac1237" and _idk.slug_title(_u) == ("amgen", "software engineer intern summer 2027"),
      "interndock: id and slug title", str(_idk.slug_title(_u)))
_page = ('<script type="application/ld+json">{"@type":"Organization","name":"Intern Dock"}</script>'
         '<script type="application/ld+json">{"@type":"JobPosting","title":"Software Engineer Intern (Summer 2027)",'
         '"datePosted":"2026-12-17T00:00:00+00:00","hiringOrganization":{"name":"Amgen"},"employmentType":"INTERN",'
         '"jobLocation":{"@type":"Place","address":{"addressCountry":"US","addressLocality":"Thousand Oaks","addressRegion":"California"}}}</script>')
_l = _idk.listing(_u, _idk.job_posting(_page))
check(_l["company_name"] == "Amgen" and _l["locations"] == ["Thousand Oaks, California, US"] and _l["date_posted"] > 0
      and _l["id"].startswith("interndock:"), "interndock: JobPosting becomes a listing", str(_l))

# Apply Guy: the employer's link (second in the Actions cell) wins; "Summer" with no year is no term; "Today" is a date.
_ag = ("## Software Engineering Internships\n| Company | Role | Location | Season | Posted | Actions |\n|---|---|---|---|---|---|\n"
       "| Acme | Software Engineering Intern | Toronto, ON | Summer | Today | [![Apply](a.svg)](https://applyguy.ai/jobs?company=Acme&job=1) "
       "[![View](v.svg)](https://jobs.lever.co/acme/1?utm_source=applyguy) |\n")
_r = _lists.table_rows("applyguy", _ag)
check(len(_r) == 1 and _r[0]["url"] == "https://jobs.lever.co/acme/1" and _r[0]["terms"] == [] and _r[0]["posted"] == _datetime.date.today().isoformat(),
      "lists: Apply Guy table row", str(_r))
