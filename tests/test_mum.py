"""The Mum tab's rules and list. Run through tests/run.py."""
import os as _os
import sys as _sys

_sys.path[:0] = [_os.path.join(ROOT, "mum")]
import collect as _c  # noqa: E402
import rules as _r  # noqa: E402

for _t, _want in {
    "Accounts Payable Specialist": "Accounts payable", "AP Clerk": "Accounts payable", "Invoice Processor": "Accounts payable", "Payroll and Accounts Payable Clerk": "Accounts payable",
    "Accounts Receivable Specialist II": "Accounts receivable", "AR Analyst": "Accounts receivable", "Customer Accounts Receivable Specialist": "Accounts receivable",
    "AP/AR Clerk": "Payable and receivable", "Accounts Payable & Receivable Clerk": "Payable and receivable",
    "Staff Accountant": "Staff accountant", "Senior Accountant": "Staff accountant", "Property Accountant": "Staff accountant", "Senior AP Specialist": "Accounts payable",
    "Vendor Payments Specialist": "Accounts payable", "Disbursements Clerk": "Accounts payable", "Disbursement Specialist": "Accounts payable", "Travel and Expense Specialist": "Accounts payable", "Freight Audit Clerk": "Accounts payable", "Hospital AP Specialist": "Accounts payable",
    "Cash Application Specialist": "Accounts receivable", "Cash Posting Clerk": "Accounts receivable", "Payment Posting Specialist": "Accounts receivable", "Remittance Processor": "Accounts receivable",
    "Billing Clerk": "Billing and collections", "Billing & Accounting Specialist": "Billing and collections", "Medical Biller": "Billing and collections", "Freight Billing Clerk": "Billing and collections", "Collections Specialist": "Billing and collections", "Credit and Collections Specialist": "Billing and collections", "Patient Accounts Representative": "Billing and collections",
    "Accounting Clerk": "Clerk and bookkeeper", "Accounting Technician": "Clerk and bookkeeper", "Bookkeeper": "Clerk and bookkeeper", "Finance Assistant": "Clerk and bookkeeper", "Finance Clerk": "Clerk and bookkeeper", "Reconciliation Specialist": "Clerk and bookkeeper", "Account Reconciliation Clerk": "Clerk and bookkeeper",
    "Bank Reconciliation Specialist": "Clerk and bookkeeper", "Property Accounting Assistant": "Clerk and bookkeeper", "Dealership Accounting Clerk": "Clerk and bookkeeper", "Administrative Assistant (Accounting)": "Clerk and bookkeeper", "Data Entry Clerk (Accounting)": "Clerk and bookkeeper",
    "Lead AP Specialist": "", "Invoicing Specialist": "", "Full Charge Bookkeeper": "", "Fiscal Assistant": "", "Intercompany Accountant": "", "Church Bookkeeper": "", "Credit Analyst": "", "Specimen Collections Technician": "", "Wastewater Collections Technician I": "", "Billing Software Engineer": "",
    "Accounts Payable Manager": "", "Accounting Manager": "", "Tax Accountant": "", "Payroll Clerk": "", "Accounting Intern": "", "Customer Accounts Specialist": "", "Core Accounts Representative": "",
    "Account Executive": "", "Software Engineer, Accounts Payable": "", "Internal Auditor": "", "AP English Teacher": "", "Nurse": "",
}.items():
    check(_r.kind(_t) == _want, "mum: kind of " + _t, _r.kind(_t))
check(_r.senior("Sr. Accountant") and not _r.senior("Staff Accountant"), "mum: senior roles are marked")

for _p, _t, _rem, _want in [
    (["Ocala, FL"], "Accountant", False, "town"), (["Leesburg, FL"], "Accountant", False, "town"), (["Leesburg, VA"], "Accountant", False, None), (["The Villages, FL 32162"], "Accountant", False, "town"),
    (["Tavares, FL"], "Accountant", False, "near"), (["Miami, FL"], "Accountant", False, None), (["Remote"], "Accountant", False, "remote"), (["Remote - US"], "Accountant", False, "remote"),
    (["Austin, TX"], "Accountant (Remote)", False, "remote"), (["Austin, TX"], "Accountant", False, None), (["Remote, Bangalore, India"], "Accountant", True, None), (["Austin, TX (Hybrid)"], "Accountant", True, None),
    (["Ocala, FL (Hybrid)"], "Accountant", False, "town"),
    (["Orlando, FL"], "Accountant", False, "hour"), (["Winter Park, FL (Hybrid)"], "Accountant", False, "hour"), (["Orange County, CA"], "Accountant", False, None), (["Gainesville, GA"], "Accountant", False, None), (["Lakeland, FL"], "Accountant", False, None), (["Orlando, FL", "Leesburg, FL"], "Accountant", False, "town"),
    (["Orlando, FL"], "Accountant", True, "remote"), (["Kissimmee, Florida"], "Accountant", False, "hour"),
]:
    _g = _r.where(_p, _t, _c.S, _rem)
    check((_g and _g[0]) == _want, f"mum: where {_p} {_t}", _g)
for _t, _p, _want in [("Accountant - Hong Kong Clients - Remote - India", [], False), ("Medical Biller (Contract - Remote, Philippines)", [], False), ("AR Assistant (Remote - Philippines)", ["Hicksville, NY, USA"], False), ("Staff Accountant / LATAM", ["Miami, FL, USA"], False),
                       ("Senior Accountant - US SMB Clients (Remote - LATAM)", [], False), ("Senior Accountant (Remote, US or Canada)", [], True), ("Senior Accountant", ["Remote (US or Canada)"], True), ("Accountant (US Market)", ["Remote"], True)]:
    check(bool(_r.where(_p, _t, _c.S, True)) == _want, "mum: remote abroad: " + _t, _r.where(_p, _t, _c.S, True))
check("Florida" in _r.where(["Austin, TX"], "Accountant", _c.S, True)[2] and not _r.where(["Remote, FL"], "Accountant", _c.S)[2], "mum: a remote role tied to another state says so")

check(_c.money(20, 25.5, "hourly") == "$20 to $25.50 an hour" and _c.money(None, 60000, "yearly") == "$60,000 a year" and _c.money(None, None, "") == "", "mum: pay in words")
_gov = _c.gov_page('<h3><a class="item" href="/careers/cityofocala/jobs/123/accounting-clerk?page=1">Accounting Clerk</a></h3>', ("City of Ocala", "Ocala, FL"))
check(len(_gov) == 1 and _c.judge(_gov[0])["group"] == "town", "mum: a city post is read", _gov)
check(_c.judge(_c.posting("Accountant", "A", ["Ocala, FL"], "javascript:alert(1)")) is None, "mum: only web links are kept")

_a = _c.judge(_c.posting("Accounts Payable Clerk", "Acme Inc.", ["Ocala, FL"], "https://indeed.com/1", "2026-12-01", "$20 an hour", via="Indeed"))
_b = _c.judge(_c.posting("Accounts Payable Clerk", "Acme", ["Ocala, FL"], "https://acme.com/1", via="Employer's own site"))
_old = _c.judge(_c.posting("Accountant", "Old", ["Ocala, FL"], "https://indeed.com/2", "2026-01-01", via="Indeed"))
_m = _c.merge({"boards": {"x": {"jobs": [_b]}}, "sources": {"indeed": {"1": dict(_a, last="2026-12-29"), "2": dict(_old, last="2026-12-29")}}}, "2026-12-29")
check(len(_m) == 1 and _m[0]["url"] == "https://acme.com/1" and _m[0]["pay"] and _m[0]["via"] == ["Employer's own site", "Indeed"], "mum: one line per role, the employer's link first", _m)
check(not any(w in open(_os.path.join(ROOT, "mum", "settings.json")).read().lower() for w in ("@", "phone")), "mum: no contact details in the public settings")

_f = {}
_c.note_boards([dict(url="https://acme.wd5.myworkdayjobs.com/en-US/Ext/job/x", company="Acme"), dict(url="https://jobs.lever.co/known/1", company="K"), dict(url="https://www.indeed.com/viewjob?jk=1", company="I")], _f, {"lever:Known": {}})
check(list(_f) == ["workday:acme.wd5/Ext"], "mum: new employers' boards are picked up from links", _f)

check(_c.board_of("https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html?cid=ab-1&ccId=9_2&jobId=5") == ("adp", "ab-1/9_2"), "mum: an ADP link names its board")
check([_c.board_of(u) for u in ("https://sun.isolvedhire.com/jobs/1-2.html", "https://www.applicantpro.com/openings/mavistire/jobs/43", "https://careers.hireology.com/acme-ocala/29/description", "https://recruiting.paylocity.com/recruiting/jobs/All/270fd127-d1bd-4498-80ec-17aa995003e7/Acme-Co")]
      == [("isolved", "sun.isolvedhire.com"), ("isolved", "mavistire.applicantpro.com"), ("hireology", "acme-ocala"), ("paylocity", "all/270fd127-d1bd-4498-80ec-17aa995003e7")], "mum: isolved, Hireology and Paylocity links name their boards")
_was = _c.OWN["hireology"]
_c.OWN["hireology"] = lambda s: [_c.crawl.job(s, "Accountant (Remote)", [], "https://a.example/1", hints=["Philippines"]), _c.crawl.job(s, "Accountant (Remote)", [], "https://a.example/2", hints=["United States"]), _c.crawl.job(s, "Accountant (Remote)", [], "https://a.example/3")]
_g = _c.read_board({"company": "A", "ats": "hireology", "board": "a"})
_c.OWN["hireology"] = _was
check([j["url"][-1] for j in _g] == ["2", "3"], "mum: the country a board gives is kept to", _g)
_g = [_c.judge(p) for p in _c.rh_page('<a href="https://www.roberthalf.com/us/en/job/woodbridge-nj/ap-clerk/1-usen" slot="headline"> Accounts Payable Clerk </a><ul><li data-subslot="location">Woodbridge, NJ</li><li data-subslot="worksite">remote</li><li data-subslot="salary"><span data-subslot="salary-min">20.5</span> - <span data-subslot="salary-max">23</span> / <span data-subslot="salary-period">Hourly</span></li><li data-subslot="date">2026-12-28T00:00:00Z</li></ul>'
      '<a href="https://www.roberthalf.com/us/en/job/ocala-fl/bookkeeper/2-usen" slot="headline">Bookkeeper</a><li data-subslot="location">Ocala, FL</li><li data-subslot="worksite">onsite</li>')]
check(_g[0]["group"] == "remote" and _g[0]["pay"] == "$20.50 to $23 an hour" and _g[0]["posted"] == "2026-12-28" and _g[1]["town"] == "Ocala", "mum: Robert Half's cards are read", _g)
_g = _c.gov_search('<li class="job-item" data-job-id="5-0" data-job-title="Staff Accountant" data-job-employer="City of Leesburg" data-job-location="Leesburg, FL" data-job-type="Full Time" data-salary-min="51341" data-salary-max="84713" role="x"><a class="job-details-link" href="/jobs/5-0/staff-accountant">x</a>')
check(_c.judge(_g[0])["town"] == "Leesburg" and _g[0]["pay"] == "$51,341 to $84,713 a year", "mum: the government search is read", _g)
_g = _c.rss_jobs('<rss><channel><item><title>Acme College: Accountant</title><description>Acme College: Ledger work Ocala, Florida </description><link>https://careers.insidehighered.com/job/1/accountant/?x=1</link><pubDate>Wed, 16 Dec 2026 05:00:00 -0500</pubDate></item></channel></rss>', "Inside Higher Ed")
check(_c.judge(_g[0])["town"] == "Ocala" and _g[0]["company"] == "Acme College" and _g[0]["posted"] == "2026-12-16", "mum: a university feed is read", _g)
_c._ROBOTS["https://no.example"] = _c.robots_rules("User-agent: *\nDisallow: /private")
check(not _c.allowed("https://no.example/private/x") and _c.allowed("https://no.example/jobs"), "mum: robots.txt is kept to")
_get, _html = _c.crawl.get, _c.crawl.get_html
_pages = [{"jobRequisitions": [{"requisitionTitle": "Accounting Clerk", "postDate": "2026-12-01T00:34:00", "requisitionLocations": [{"nameCode": {"shortName": " Ocala, FL, US"}}], "customFieldGroup": {"stringFields": [{"nameCode": {"codeValue": "ExternalJobID"}, "stringValue": "77"}]}}]}, {}]
_c.crawl.get = lambda u, *a, **k: _pages.pop(0)
_g = _c.read_board({"company": "Acme", "ats": "adp", "board": "ab-1/9_2"})
check(len(_g) == 1 and _g[0]["town"] == "Ocala" and "jobId=77" in _g[0]["url"], "mum: an ADP board is read", _g)
_c.crawl.get_html = lambda u, *a, **k: '<a href="/recruiting/jobs/All/270fd127-d1bd-4498-80ec-17aa995003e7/X">all</a>' if "Details" in u else '<script>window.pageData = {"Jobs":[{"JobId":5,"JobTitle":"Billing Clerk","LocationName":"Main","JobLocation":{"City":"Leesburg","State":"FL"},"IsInternal":false}]};</script>'
_s = {"company": "Acme", "ats": "paylocity", "board": "job/1"}
_g = _c.read_board(_s)
check(len(_g) == 1 and _g[0]["town"] == "Leesburg" and _g[0]["url"].endswith("/Details/5") and _s["guid"].startswith("270f"), "mum: a Paylocity board is read from one of its postings", _g)
_c.crawl.get, _c.crawl.get_html = _get, _html

for _p, _note in [(["Eagan, Minnesota; or Remote within the U.S."], False), (["Berkeley Office", "Remote (US)"], False), (["Austin, TX or Remote"], True), (["Remote, New York, United States"], True)]:
    check(bool(_r.where(_p, "Accountant", _c.S, True)[2]) == _note, f"mum: state warning for {_p}", _r.where(_p, "Accountant", _c.S, True))

# Feeds and pages added from the outside review of the sources (31 Dec 2026)
_x = list(_c.jeh_rows("<jobs><job><title><![CDATA[Billing Specialist]]></title><date><![CDATA[2026-12-31T03:03:09Z]]></date><url><![CDATA[https://jobseveryhour.com/job/a/]]></url><company><![CDATA[Bird &amp; Co]]></company><city><![CDATA[Ocala]]></city>"
                      "<state><![CDATA[FL]]></state><country><![CDATA[US]]></country><salary><![CDATA[$50K - $62K]]></salary></job><job><title>AP Clerk</title><country>GB</country><url>https://x/b</url></job>"
                      "<job><title>AP Clerk</title><country>US</country><remotetype>Remote</remotetype><url>https://x/c</url><company>C</company></job></jobs>"))
check([(j["company"], (_c.judge(j) or {}).get("town")) for j in _x] == [("Bird & Co", "Ocala"), ("C", "Remote, US")], "mum: Jobs Every Hour's file is read, US only", _x)
_x = _c.listing('<a class="c" href="/jobs/1-a"><h3>Staff Accountant</h3></a><p>$32.00 per hour</p><p>Hampton Inn, Main Street</p><p>Ocala, FL 34471</p><p>Posted December 16, 2026</p><a href="/jobs/2-b">AP Clerk</a><i>Acme</i><p>Dallas, TX</p><b>Remote</b>'
                '<a href="/jobs/3-c">AR Clerk</a><i>Beta</i><p>Dallas, TX</p><b>Remote</b><p>On a hybrid basis</p><a href="/about">Us</a>', "https://h.org/x", r"^/jobs/\d")
check([(j["title"], j["company"], j["places"][0], j["pay"], j["posted"], (_c.judge(j) or {}).get("town")) for j in _x] == [("Staff Accountant", "Hampton Inn, Main Street", "Ocala, FL", "$32.00 per hour", "2026-12-16", "Ocala"),
      ("AP Clerk", "Acme", "Dallas, TX", "", "", "Remote, US"), ("AR Clerk", "Beta", "Dallas, TX (Hybrid)", "", "", None)], "mum: a plain list of openings is read", _x)
_x = _c.listing('<a href="/careers/Billing-Clerk--Leesburg-7">Billing Clerk - Leesburg</a><a href="/careers/Billing-Rep-8">Billing Representative - Winter Garden/Remote After 90 Days</a>', "https://e.org/", r"-\d+$", "CHC", "{title}, FL")
check([(_c.judge(j) or {}).get("town") for j in _x] == ["Leesburg", "Winter Garden"], "mum: the place can come from the title, and remote after 90 days is not remote", _x)
_x = _c.table("<tr><td>Accounting Clerk</td><td>12/23/2026</td></tr>", "https://f.org/jobs", r"<td>([^<]+)</td><td>\d+/", "City of Fruitland Park", "Fruitland Park, FL")
check(_c.judge(_x[0])["town"] == "Fruitland Park" and _x[0]["url"] == "https://f.org/jobs#accounting-clerk", "mum: a table of openings is read", _x)
for _k, _v in _c.S["pages"].items():
    check(all(p["url"].startswith("https://") and (p.get("link") or p.get("row")) and (p.get("company") or p.get("via")) and ("next" in p) == ("last" in p) and _c.re.compile(p.get("link") or p["row"]) for p in _v), "mum: the pages in settings.json are complete: " + _k)
_x = _c.robots_rules("User-agent: Bad\nDisallow: /\n\nUser-agent: *\nUser-agent: Other\nDisallow: /api/*  # no\nDisallow: /*.pdf$\nAllow: /api/open")
check([_c.may_read(_x, "https://a.org" + u) for u in ("/api/jobs", "/api/open/1", "/x.pdf", "/x.pdf?a=1", "/", "/jobs?q=1")] == [False, True, False, True, True, True], "mum: robots.txt with wildcards is followed", _x)
