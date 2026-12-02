# Job-alert email feed. Run through tests/run.py, which supplies check() and ROOT.
import json as _json
import os as _os
import shutil as _shutil
import sys as _sys
import tempfile as _tempfile

_sys.path.insert(0, ROOT)
from alerts import feed as _feed  # noqa: E402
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
