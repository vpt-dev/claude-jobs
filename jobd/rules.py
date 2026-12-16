"""Turn a form question into an answer: Veer's facts and standing rules first, then the answer bank.

answer_for(question) returns {"value", "source", "note"}; source is one of
  profile  a fact from facts.json (name, email, school...)
  policy   one of Veer's standing rules (decline EEO, no GitHub unless required, tick required consent)
  saved / near   from the answer bank (near = similar question; amber on the review card)
  new      nothing known: Veer answers on the review card (red)
  skip     optional field left empty on purpose (cover letter, optional GitHub)
Choice questions return the option label that matches; if no option matches, the answer becomes "new".
"""
import re

from . import answers as A

EEO = re.compile(r"\b(gender|sex\b|race|ethnic|hispanic|latino|veteran|disab|sexual orientation|pronoun|transgender|religio|age range|date of birth)", re.I)
DECLINE = re.compile(r"prefer not|not to (say|disclose|answer|self)|don.?t wish|decline|rather not|choose not", re.I)
YES = re.compile(r"^\s*yes\b", re.I)
NO = re.compile(r"^\s*no\b", re.I)

COUNTRY_WORDS = {"UK": r"united kingdom|\buk\b|britain|england", "CA": r"canada", "US": r"united states|\bu\.?s\.?a?\b|america"}


def _pick(options, value):
    """Best option label for a value (exact, then starts-with, then contains)."""
    if not options:
        return value
    v = (value or "").strip().lower()
    for test in (lambda o: o.lower() == v, lambda o: o.lower().startswith(v), lambda o: v and v in o.lower()):
        for o in options:
            if test(o):
                return o
    return None


def _yesno(options, yes):
    for o in options or ["Yes", "No"]:
        if (YES if yes else NO).search(o):
            return o
    return None


def _countries(text):
    return [c for c, rx in COUNTRY_WORDS.items() if re.search(rx, text, re.I)]


def answer_for(label, ftype, options, required, facts, con=None, company=None, role_country=None):
    q = (label or "").strip()
    ql = q.lower()
    out = lambda v, s, note="": {"value": v, "source": s, "note": note}  # noqa: E731

    # Files
    if ftype == "input_file":
        if re.search(r"resume|\bcv\b", ql):
            return out(facts.get("cv_path", ""), "profile")
        if re.search(r"cover letter", ql):
            return out("", "skip", "no cover letters") if not required else out("", "new", "required cover letter: Veer's rule is to skip the role")
        return out("", "new", "file requested") if required else out("", "skip")

    # Standing rules
    if EEO.search(ql) and options:
        o = next((x for x in options if DECLINE.search(x)), None)
        if o:
            return out(o, "policy", "decline EEO questions")
    if re.search(r"github", ql):
        return out(facts.get("github", ""), "policy", "GitHub only where required") if required else out("", "skip", "GitHub left blank")
    if re.search(r"privacy|consent|acknowledge|i (have read|agree|certify|confirm)|terms", ql) and "arbitration" not in ql and options:
        o = _yesno(options, True) or next((x for x in options if re.search(r"agree|acknowledge|confirm|accept", x, re.I)), None)
        if o and required:
            return out(o, "policy", "required consent ticked")
    if "arbitration" in ql:
        return out("", "new", "arbitration agreements stay with Veer")

    # Profile facts (order matters: specific before general)
    table = [
        (r"^first name|given name|legal first", "first_name"), (r"^last name|surname|family name|legal last", "last_name"),
        (r"preferred (first )?name", "first_name"), (r"e-?mail", "email"), (r"phone|mobile", "phone"),
        (r"linkedin", "linkedin"), (r"website|portfolio|personal (site|url)", "website"),
        (r"^school|university|institution|college", "school"), (r"^degree|degree type|level of study", "degree"),
        (r"discipline|major|field of study", "discipline"), (r"\bgpa\b|grade point", "gpa_numeric"),
        (r"earliest.*full.?time|full.?time start", "earliest_full_time"), (r"graduat", "graduation_final"),
        (r"salary|compensation expectation", "salary"), (r"availab|start date|when can you start", "availability"),
        (r"how did you hear|where did you (hear|find)|source", "how_heard"),
        (r"^location|city|where are you (based|located)|current location", "location"), (r"^country", "country"),
    ]
    for rx, key in table:
        if re.search(rx, ql) and facts.get(key):
            v = facts[key]
            if key == "gpa_numeric" and options:
                v = _pick(options, facts.get("gpa_text", "")) or v
            if key == "school" and options:
                v = _pick(options, v) or _pick(options, facts.get("school_fallback", "Other")) or v
            if key == "how_heard" and options:
                v = _pick(options, v) or _pick(options, "careers") or _pick(options, "website") or _pick(options, "other")
            if key == "graduation_final" and re.search(r"bachelor|undergrad", ql):
                v = facts.get("bachelor_end") or v
            if options and key not in ("gpa_numeric",):
                p = _pick(options, v)
                if p is None:
                    break
                v = p
            return out(v, "profile")

    # Work rights: yes/no by country, only for countries in facts["work_rights"]; anything else is Veer's call.
    if re.search(r"authori[sz]ed to work|right to work|legally (able|eligible|permitted) to work|work permit", ql):
        cs = _countries(q) or ([role_country] if role_country and re.search(r"(this|the) country|where (this|the) (job|role)", ql) else [])
        if cs and all(c in facts.get("work_rights", []) for c in cs):
            return out(_yesno(options, True) or "Yes", "profile", "authorised in " + "/".join(cs))
        return out("", "new", "work authorisation outside UK/Canada is Veer's call")
    if re.search(r"sponsor", ql):
        cs = _countries(q) or ([role_country] if role_country else [])
        if cs and all(c in facts.get("work_rights", []) for c in cs):
            return out(_yesno(options, False) or "No", "profile", "no sponsorship needed in " + "/".join(cs))
        return out("", "new", "sponsorship answer is Veer's call")
    if re.search(r"previously (worked|employed)|former employee|worked (for|at) .* before|relatives?|family member", ql) and options:
        return out(_yesno(options, False), "policy", "not a former employee; no relatives")

    # Answer bank
    if con is not None:
        m = A.match(con, q, company)
        if m["kind"] in ("saved", "near"):
            v = _pick(options, m["answer"]) if options else m["answer"]
            if v is not None:
                return out(v, m["kind"], f"from: {m['from_question']}" + (f" ({m['from_company']})" if m.get("from_company") else ""))

    if not required:
        return out("", "skip", "optional, nothing known")
    return out("", "new", "")
