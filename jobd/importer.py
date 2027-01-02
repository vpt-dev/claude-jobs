"""Read-only copy of the current system's records into jobd's database.

Nothing here writes to the source files. Re-running is safe: rows already copied are skipped.
Sources:
  log.tsv      the apply thread's log  (when, group, id, company, title, status, note, url)
  answers.tsv  every answer typed into a form (when, company, role, question, answer)
  apply_feed.json  the site's feed of open roles (optional; file path or URL)
"""
import json
import urllib.request

from . import answers as A
from .db import log

# Answers that are facts about one application rather than reusable answers.
_SKIP_Q = ("cover letter", "resume", "cv", "attach")


def _rows(path):
    """Plain tab-separated lines (no quoting); stray carriage returns inside notes are ignored."""
    with open(path, encoding="utf-8", newline="\n") as f:
        lines = [ln.rstrip("\n").replace("\r", " ") for ln in f]
    header = lines[0].split("\t") if lines else []
    for ln in lines[1:]:
        row = ln.split("\t")
        if header and len(row) >= len(header):
            yield dict(zip(header, row))


def import_log(con, path):
    added = 0
    for r in _rows(path):
        status = r.get("status", "")
        cur = con.execute("INSERT OR IGNORE INTO applications(origin, company, title, url, status, at, note, role_key) VALUES (?,?,?,?,?,?,?,?)",
                          ("legacy-log", r.get("company", ""), r.get("title", ""), r.get("url", ""), status, r.get("when", ""), r.get("note", ""), r.get("id") or None))
        added += cur.rowcount
    log(con, "jobd", "run", "import-log", {"path": path, "added": added})
    con.commit()
    return added


def import_answers(con, path):
    added = 0
    for r in _rows(path):
        q, a = r.get("question", ""), r.get("answer", "")
        if not q or not a or any(s in q.lower() for s in _SKIP_Q) and len(a) > 200:
            continue
        if A.add(con, q, a, company=r.get("company") or None, origin="legacy-answers", at=r.get("when")):
            added += 1
    log(con, "jobd", "run", "import-answers", {"path": path, "added": added})
    con.commit()
    return added


def import_feed(con, src):
    if src.startswith("http"):
        with urllib.request.urlopen(src, timeout=60) as f:
            data = json.load(f)
    else:
        with open(src, encoding="utf-8") as f:
            data = json.load(f)
    items = data.get("roles", data) if isinstance(data, dict) else data
    added = 0
    for it in items:
        key = it.get("id") or it.get("key")
        if not key:
            continue
        cur = con.execute("INSERT OR IGNORE INTO roles(key, company, title, url, ats, login, country, source, first_seen, state, reason) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                          (key, it.get("company", ""), it.get("title", ""), it.get("url", ""), it.get("ats"), it.get("login"),
                           it.get("country"), "apply_feed", it.get("first_seen") or it.get("seen"), "new", None))
        added += cur.rowcount
    log(con, "jobd", "run", "import-feed", {"src": src, "added": added})
    con.commit()
    return added
