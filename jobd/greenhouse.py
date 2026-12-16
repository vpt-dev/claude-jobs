"""Greenhouse: read a job's whole application form from the public boards API, without opening a browser.

https://boards-api.greenhouse.io/v1/boards/<board>/jobs/<id>?questions=true lists every question, its field
names, whether it is required and every dropdown option. That is enough to build the review card before
the form is ever opened, so Veer sees exactly what will be sent.
"""
import json
import re
import urllib.parse
import urllib.request

EMBED = "https://job-boards{eu}.greenhouse.io/embed/job_app?for={board}&token={job}"


def parse_url(url):
    """(board, job_id, eu) from any Greenhouse job link, or None."""
    u = urllib.parse.urlparse(url)
    qs = urllib.parse.parse_qs(u.query)
    eu = ".eu" if ".eu.greenhouse.io" in u.netloc else ""
    if "greenhouse.io" in u.netloc:
        if qs.get("for") and qs.get("token"):
            return qs["for"][0], qs["token"][0], eu
        m = re.match(r"/([^/]+)/jobs/(\d+)", u.path)
        if m:
            return m.group(1), m.group(2), eu
    return None


def api_url(board, job, eu=""):
    return f"https://boards-api{eu}.greenhouse.io/v1/boards/{board}/jobs/{job}?questions=true"


def fetch(board, job, eu=""):
    with urllib.request.urlopen(api_url(board, job, eu), timeout=30) as f:
        return json.load(f)


def _opts(values):
    return [v.get("label") for v in values or [] if v.get("label")] or None


def questions(data):
    """Flatten the API's question groups into [{id, label, type, required, options}]."""
    out = []

    def add(q, group):
        for fld in q.get("fields") or [{}]:
            if fld.get("type") == "input_hidden":
                continue
            out.append({"id": fld.get("name") or q.get("label"), "label": (q.get("label") or "").strip(),
                        "type": fld.get("type") or q.get("type") or "input_text", "required": bool(q.get("required")),
                        "options": _opts(fld.get("values") or q.get("answer_options")), "group": group})
            if fld.get("type") == "input_file":
                break  # resume/cover letter: one entry is enough, the text alternative is not needed

    for q in data.get("questions", []):
        add(q, "questions")
    for q in data.get("location_questions", []):
        add(q, "location")
    for block in data.get("compliance", []) or []:
        for q in block.get("questions", []):
            add(q, "compliance")
    demo = data.get("demographic_questions") or {}
    for q in demo.get("questions", []) if isinstance(demo, dict) else []:
        q = {**q, "fields": [{"name": f"demographic_{q.get('id')}", "type": "multi_value_single_select", "values": q.get("answer_options")}]}
        add(q, "demographic")
    return out


def country_of(data):
    loc = ((data.get("location") or {}).get("name") or "").lower()
    if re.search(r"united kingdom|london|\buk\b|england|scotland|manchester|cambridge|edinburgh", loc):
        return "UK"
    if re.search(r"canada|toronto|vancouver|montreal|waterloo|ottawa|calgary", loc):
        return "CA"
    if re.search(r"united states|\busa?\b|new york|california|texas|seattle|boston|chicago|, [a-z]{2}$", loc):
        return "US"
    return None
