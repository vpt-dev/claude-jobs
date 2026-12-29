"""Public application forms read without a browser: Greenhouse, Lever, Ashby, Workable and Paylocity. Reading only; nothing is submitted.

Each reader returns dict(status, questions, location, form_pay, desc). A question is dict(label, required, type, options, help, max, section).
"""
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

EEO = "Equal opportunity (voluntary)"


def get(url, data=None, headers=None, timeout=30):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "Mozilla/5.0 (form-question-reader)", **(headers or {})})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503) and attempt < 2:
                time.sleep(3 * (attempt + 1))
                continue
            return e.code, ""
        except Exception as e:
            if attempt < 2:
                time.sleep(2)
                continue
            return 0, str(e)


def clean(t):
    t = re.sub(r"<(script|style)\b.*?</\1>", " ", t or "", flags=re.S | re.I)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(t))).replace("\u200b", "")).strip()


def q(label, required=False, kind="text", options=(), note="", limit=None, section=""):
    return dict(label=label, required=bool(required), type=kind or "", options=[o for o in options if o], help=note or "", max=limit, section=section)


def failed(st):
    return {"status": "closed" if st in (404, 410) else f"error {st}"}


def greenhouse(board, jid):
    st, b = get(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{jid}?questions=true&pay_transparency=true")
    if st != 200:
        return failed(st)
    d, out = json.loads(b), []

    def add(qs, section=""):
        for x in qs or []:
            fields = x.get("fields") or [x]
            kinds = [f.get("type") for f in fields]
            if all(k == "input_hidden" for k in kinds):
                continue
            opts = [clean(str(v.get("label", ""))) for f in fields for v in (f.get("values") or f.get("answer_options") or [])]
            out.append(q(clean(x.get("label")), x.get("required"), "/".join(k for k in kinds if k), opts, clean(x.get("description")), None, section))
    add(d.get("location_questions"))
    add(d.get("questions"))
    for c in d.get("compliance") or []:
        add(c.get("questions"), EEO)
    add((d.get("demographic_questions") or {}).get("questions"), EEO)
    pay = "; ".join(f"${p['min_cents'] / 100:,.0f} to ${p['max_cents'] / 100:,.0f}" for p in d.get("pay_input_ranges") or [] if p.get("min_cents") and p.get("max_cents"))
    return dict(status="ok", title=d.get("title"), location=(d.get("location") or {}).get("name"), form_pay=pay, desc=clean(d.get("content")), questions=out, form_url=d.get("absolute_url"))


ASHBY = ("query ApiJobPosting($organizationHostedJobsPageName: String!, $jobPostingId: String!) { jobPosting(organizationHostedJobsPageName: $organizationHostedJobsPageName, "
         "jobPostingId: $jobPostingId) { id title locationName compensationTierSummary descriptionHtml applicationForm { sections { title fieldEntries { ... on FormFieldEntry { id field isRequired "
         "descriptionHtml } } } } surveyForms { sections { title fieldEntries { ... on FormFieldEntry { id field isRequired descriptionHtml } } } } } }")


def ashby(org, jid):
    body = json.dumps({"operationName": "ApiJobPosting", "variables": {"organizationHostedJobsPageName": org, "jobPostingId": jid}, "query": ASHBY}).encode()
    st, t = get("https://jobs.ashbyhq.com/api/non-user-graphql?op=ApiJobPosting", data=body, headers={"content-type": "application/json"})
    if st != 200:
        return failed(st)
    p = (json.loads(t).get("data") or {}).get("jobPosting")
    if not p:
        return {"status": "closed"}
    out = []

    def add(form, section):
        for s in (form or {}).get("sections") or []:
            for e in s.get("fieldEntries") or []:
                f = e.get("field") or {}
                if f.get("title"):
                    opts = [clean(v.get("label", "")) for v in f.get("selectableValues") or []] or (["Yes", "No"] if f.get("type") == "Boolean" else [])
                    out.append(q(clean(f["title"]), e.get("isRequired"), f.get("type"), opts, clean(e.get("descriptionHtml")), f.get("maxLength"), section))
    add(p.get("applicationForm"), "")
    for s in p.get("surveyForms") or []:
        add(s, EEO)
    return dict(status="ok", title=p.get("title"), location=p.get("locationName"), form_pay=p.get("compensationTierSummary") or "", desc=clean(p.get("descriptionHtml")), questions=out)


def lever(company, jid, eu=""):
    base = f"https://jobs.{eu}lever.co/{company}/{jid}"
    st, t = get(base + "/apply", timeout=60)
    if st != 200:
        return failed(st)
    out = []
    for m in re.finditer(r'<li class="application-question[^"]*"[^>]*>(.*?)(?=<li class="application-question|<div class="section |</form>)', t, re.S):
        b = m.group(1)
        lm = re.search(r'<div class="application-label[^"]*"[^>]*>(.*?)</div>\s*(?:</div>|<div class="application-field)', b, re.S) or re.search(r'<div class="application-label[^"]*"[^>]*>(.*?)</div>', b, re.S)
        label = clean(lm.group(1).replace("✱", "")) if lm else ""
        if not label:
            continue
        opts = [clean(o) for o in re.findall(r'<span class="application-answer-alternative">(.*?)</span>', b, re.S)] or [clean(o) for o in re.findall(r'<option[^>]*value="[^"]+"[^>]*>(.*?)</option>', b, re.S)]
        kind = "textarea" if "<textarea" in b else "file" if 'type="file"' in b else "checkbox" if 'type="checkbox"' in b else "radio" if 'type="radio"' in b else "select" if "<select" in b else "text"
        lim = re.search(r'maxlength="(\d+)"', b)
        out.append(q(label, 'class="required"' in lm.group(1) or "required-field" in b, kind, opts, "", int(lim[1]) if lim else None))
    if not out:
        return {"status": "closed"}
    for n, label in (("gender", "Gender"), ("race", "Race"), ("veteran", "Veteran status"), ("disability", "Disability status")):
        m = re.search(rf'<select[^>]*name="eeo\[{n}\]"[^>]*>(.*?)</select>', t, re.S)
        if m:
            out.append(q(label, False, "select", [clean(o) for o in re.findall(r"<option[^>]*>(.*?)</option>", m[1], re.S)], "", None, EEO))
    if 'name="comments"' in t:
        out.append(q("Additional information", False, "textarea", (), "The box invites a cover letter or anything else to share."))
    pg = get(base)[1]
    m = re.search(r'class="[^"]*\blocation\b[^"]*"[^>]*>(.*?)<', pg, re.S)
    return dict(status="ok", location=clean(m[1]).rstrip(" /") if m else "", form_pay="", desc=clean(pg), questions=out)


def workable(code):
    st, b = get(f"https://apply.workable.com/api/v1/jobs/{code}/form")
    if st != 200:
        return failed(st)
    out = []

    def walk(fields, section, before=""):
        for f in fields or []:
            opts = [clean(str(v.get("body") or v.get("value") or v.get("label") or v.get("name") or "")) if isinstance(v, dict) else str(v) for v in f.get("options") or []]
            if f.get("type") == "group":
                walk(f.get("fields"), section, clean(f.get("label")) + ": ")
                continue
            if f.get("type") == "boolean" and not opts:
                opts = ["Yes", "No"]
            out.append(q(before + clean(f.get("label")), f.get("required"), f.get("type"), opts, clean(f.get("helper")), f.get("maxLength"), section))
    for s in json.loads(b):
        walk(s.get("fields"), EEO if re.search(r"equal|eeo|divers", s.get("name") or "", re.I) else "")
    r = dict(status="ok", location="", form_pay="", desc="", questions=out)
    try:
        with urllib.request.urlopen(urllib.request.Request(f"https://apply.workable.com/j/{code}", headers={"User-Agent": "Mozilla/5.0 (form-question-reader)"}), timeout=30) as page:
            account = urllib.parse.urlsplit(page.geturl()).path.split("/")[1]
        st, b = get(f"https://apply.workable.com/api/v2/accounts/{account}/jobs/{code}")
    except Exception:
        st = 0
    if st == 200:
        d = json.loads(b)
        at = d.get("location") or {}
        r.update(location=", ".join(x for x in (at.get("city"), at.get("region"), at.get("country")) if x), desc=clean(" ".join(d.get(k) or "" for k in ("description", "requirements", "benefits"))))
    return r


def paylocity(jid):
    st, h = get(f"https://recruiting.paylocity.com/Recruiting/Jobs/Apply/{jid}")
    if st != 200:
        return failed(st)
    m = re.search(r"window\.pageData\s*=\s*", h)
    if not m:
        return {"status": "closed"}
    d = json.JSONDecoder().raw_decode(h[m.end():].lstrip())[0]
    options = dict(degreeObtained="degreeOptions", schoolType="schoolTypeOptions", gender="genderOptions", ethnicity="raceOptions", race="raceOptions", disability="disabilityOptions", militaryService="militaryServiceOptions")
    out = [q("Resume", d.get("requireResume"), "file")]
    for s in (d.get("customJobApplication") or {}).get("sections") or []:
        if not s.get("isIncluded"):
            continue
        eeo = s["name"] in ("acknowledgements", "expandedIdentityQuestions")
        for f in s.get("fields") or []:
            if f.get("isIncluded") and f["name"] != "eVerify":
                opts = [v.get("value") for v in f.get("values") or []] or [o.get("text") for o in d.get(options.get(f["name"], ""), None) or []]
                out.append(q(f["displayName"], f.get("isRequired"), "select" if opts else "file" if "upload" in f["name"].lower() else "text", opts, "", None, EEO if eeo else "" if s["name"] == "info" else s["headingText"]))
    job = (d.get("application") or {}).get("job") or {}
    for x in (d.get("screener") or job.get("screener") or {}).get("questions") or []:
        data = x.get("data") or ""
        opts = [clean(o) for o in re.findall(r"<answers>\s*<title>(.*?)</title>", data, re.S)]
        kind = "choose any" if opts and x.get("allowsMultipleResponses") else "choose one" if opts else "textarea" if "<isParagraph>true" in data else "text"
        out.append(q(clean(x.get("title")), x.get("isRequired"), kind, opts))
    st, pg = get(f"https://recruiting.paylocity.com/Recruiting/Jobs/Details/{jid}")
    return dict(status="ok", title=job.get("title"), location=d.get("locationName") or "", form_pay="", desc=clean(pg) if st == 200 else "", questions=out)


def workday(url):
    """Workday asks for an account before the form, so only the advert (place and pay) is read."""
    m = re.match(r"https://([^/]+?)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([^/]+)/job/(.+?)(?:\?.*)?$", url) or None
    n = re.match(r"https://(wd\d+)\.myworkdaysite\.com/(?:[a-z]{2}-[A-Z]{2}/)?recruiting/([^/]+)/([^/]+)/job/(.+?)(?:\?.*)?$", url)
    if m:
        api = f"https://{m[1]}.{m[2]}.myworkdayjobs.com/wday/cxs/{m[1]}/{m[3]}/job/{m[4]}"
    elif n:
        api = f"https://{n[1]}.myworkdaysite.com/wday/cxs/{n[2]}/{n[3]}/job/{n[4]}"
    else:
        return None
    st, b = get(api, headers={"Accept": "application/json"})
    r = dict(status="sign-in", system="Workday", questions=[])
    if st in (404, 410):
        return {"status": "closed", "system": "Workday"}
    if st == 200:
        d = json.loads(b).get("jobPostingInfo") or {}
        r.update(location="; ".join([d.get("location") or ""] + (d.get("additionalLocations") or []))[:300], desc=clean(d.get("jobDescription")), title=d.get("title"))
    return r


def from_url(u):
    """The right reader for an address, or None when the form needs a browser."""
    m = re.search(r"greenhouse\.io/embed/job_app\?(?:.*&)?for=([^&#]+).*?token=(\d+)", u) or re.search(r"greenhouse\.io/(?!embed)([\w-]+)/jobs/(\d+)", u)
    if m:
        return greenhouse(m[1], m[2])
    m = re.search(r"jobs\.ashbyhq\.com/([^/?#]+)/([0-9a-f-]{36})", u, re.I)
    if m:
        return ashby(urllib.parse.unquote(m[1]), m[2])
    m = re.search(r"jobs\.(eu\.)?lever\.co/([^/?#]+)/([0-9a-f-]{36})", u, re.I)
    if m:
        return lever(m[2], m[3], m[1] or "")
    m = re.search(r"apply\.workable\.com/(?:[^/]+/)?j/([A-Z0-9]+)", u)
    if m:
        return workable(m[1])
    m = re.search(r"recruiting\.paylocity\.com/recruiting/jobs/(?:details|apply)/(\d+)", u, re.I)
    if m:
        return paylocity(m[1])
    if "myworkday" in u:
        return workday(u)
    return None
