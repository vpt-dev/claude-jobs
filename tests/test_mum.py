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
    "Lead AP Specialist": "", "Invoicing Specialist": "", "Full Charge Bookkeeper": "", "Fiscal Assistant": "", "Intercompany Accountant": "", "Church Bookkeeper": "", "Credit Analyst": "", "Specimen Collections Technician": "", "Billing Software Engineer": "",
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
]:
    _g = _r.where(_p, _t, _c.S, _rem)
    check((_g and _g[0]) == _want, f"mum: where {_p} {_t}", _g)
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
check(_c.board_of("https://recruiting2.ultipro.com/SPI1/JobBoard/79b2/OpportunityDetail?opportunityId=1") == ("ukg", "recruiting2.ultipro.com/SPI1/79b2"), "mum: so does a UKG one")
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

import tempfile as _tf  # noqa: E402
import workday as _w  # noqa: E402
_d = _tf.mkdtemp()
_asked, _wd, _get = [], _c.watch.workday, _c.crawl.get
def _fake(seed, seen=None):
    _asked.append(seed["board"])
    if len(_asked) == 3:
        raise _c.watch.Busy()
    return [_c.crawl.job(seed, "Billing Specialist", ["Ocala, FL"], "https://x.wd1.myworkdayjobs.com/a/job/1")]
_c.watch.workday, _c.crawl.get = _fake, lambda *a, **k: []
_w.run(_d)
_c.watch.workday, _c.crawl.get = _wd, _get
import json as _json  # noqa: E402
_sv = _json.load(open(_os.path.join(_d, "mum_workday.json")))
_loc = {s["board"] for s in _json.load(open(_os.path.join(ROOT, "mum", "local_boards.json"))) + _c.S["extra_boards"]}
check(len(_sv) == 2 and len(_asked) == 3 and set(_asked) <= _loc and all(b["jobs"][0]["town"] == "Ocala" for b in _sv.values()), "mum: the Mac reads local Workday sites first and stops when told to wait", _asked)
