"""The answer bank: reuse answers Veer has already given, flag near matches, and send new questions to him.

match(con, question, company=None) returns one of
  {"kind": "saved", ...}  the same question (after normalising) was answered before
  {"kind": "near",  ...}  a similar question was answered before (shown amber on the review card)
  {"kind": "new"}         nothing close: Veer answers it, then it is saved
Company-specific answers ("How did you hear about GSA?") win over general ones for that company.
"""
import difflib
import re

NEAR = 0.86

_STOP = {"the", "a", "an", "your", "you", "please", "of", "to", "do", "are", "is", "in", "for", "and", "or", "at", "this", "our"}


def norm(q, company=None):
    s = (q or "").lower()
    if company:
        s = s.replace(company.lower(), " company ")
    s = re.sub(r"\*|\(required\)|\(optional\)", " ", s)
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    words = [w for w in s.split() if w not in _STOP]
    return " ".join(words)


def add(con, question, answer, company=None, origin="veer", approved=True, at=None):
    from .db import now
    n = norm(question, company)
    if not n or not (answer or "").strip():
        return False
    cur = con.execute("INSERT OR IGNORE INTO answers(question, norm, answer, company, origin, approved, at) VALUES (?,?,?,?,?,?,?)",
                      (question.strip(), n, answer.strip(), company, origin, 1 if approved else 0, at or now()))
    return cur.rowcount > 0


def _best(rows, company):
    """Most recent answer, preferring this company's own."""
    rows = sorted(rows, key=lambda r: ((r["company"] or "").lower() == (company or "").lower(), r["at"] or ""), reverse=True)
    return rows[0]


# Questions about one company ("Why do you want to work at X?") are only reused for that same company.
COMPANY_ONLY = re.compile(r"\bwhy\b|interest(ed)? in|motivat|excit|what draws|passionate about", re.I)


def match(con, question, company=None):
    n = norm(question, company)
    if not n:
        return {"kind": "new"}
    if COMPANY_ONLY.search(question or ""):
        rows = con.execute("SELECT * FROM answers WHERE norm=? AND approved=1 AND lower(company)=lower(?)", (n, company or "")).fetchall()
        if rows:
            r = _best(rows, company)
            return {"kind": "saved", "answer": r["answer"], "from_question": r["question"], "from_company": r["company"], "score": 1.0}
        return {"kind": "new", "note": "company-specific question: never reused from another company"}
    rows = con.execute("SELECT * FROM answers WHERE norm=? AND approved=1", (n,)).fetchall()
    if rows:
        r = _best(rows, company)
        return {"kind": "saved", "answer": r["answer"], "from_question": r["question"], "from_company": r["company"], "score": 1.0}
    best, best_score = None, 0.0
    sm = difflib.SequenceMatcher(None, "", n)
    for r in con.execute("SELECT * FROM answers WHERE approved=1"):
        sm.set_seq1(r["norm"])
        if sm.real_quick_ratio() < NEAR or sm.quick_ratio() < NEAR:
            continue
        s = sm.ratio()
        if s > best_score or (s == best_score and best is not None and (r["at"] or "") > (best["at"] or "")):
            best, best_score = r, s
    if best is not None and best_score >= NEAR:
        return {"kind": "near", "answer": best["answer"], "from_question": best["question"], "from_company": best["company"], "score": round(best_score, 3)}
    return {"kind": "new"}
