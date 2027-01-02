"""Review cards: one per application jobd has prepared. Nothing is submitted until Veer approves the card.

A card holds every field the form asks for, the answer jobd will give, and where that answer came from
(profile, policy, saved, near, new, skip). The filler fills the live form from the card, adds screenshots,
and the card waits in state "review". Veer edits any answer, then approves; only then may the filler submit.

States: planned (answers worked out, form not yet opened) -> review (form filled, waiting for Veer)
        -> approved -> submitted;  or skipped / expired / blocked at any point.
"""
import json

from . import answers as A
from . import db as D
from . import rules as R

SCHEMA = """
CREATE TABLE IF NOT EXISTS cards (
  id INTEGER PRIMARY KEY,
  role_key TEXT,
  company TEXT NOT NULL,
  title TEXT NOT NULL,
  url TEXT,
  ats TEXT,
  country TEXT,
  state TEXT NOT NULL DEFAULT 'planned',
  created TEXT NOT NULL,
  updated TEXT NOT NULL,
  fields TEXT NOT NULL,            -- JSON list of {id, label, type, required, options, value, source, note}
  screenshots TEXT DEFAULT '[]',
  note TEXT
);
"""


def ensure(con):
    con.executescript(SCHEMA)


def already_applied(con, company):
    """One application per company, counting the current system's records too."""
    row = con.execute("SELECT origin, status, at FROM applications WHERE lower(company)=lower(?) AND status IN ('applied','submitted') LIMIT 1",
                      (company,)).fetchone()
    if row:
        return dict(row)
    row = con.execute("SELECT id, state FROM cards WHERE lower(company)=lower(?) AND state NOT IN ('skipped','expired','blocked') LIMIT 1",
                      (company,)).fetchone()
    return {"origin": "jobd-card", "status": row["state"], "card": row["id"]} if row else None


def build_fields(questions, facts, con, company, country):
    out = []
    for q in questions:
        a = R.answer_for(q["label"], q["type"], q.get("options"), q.get("required", False), facts, con, company, country)
        out.append({**q, **a})
    return out


def create(con, company, title, url, ats, country, questions, facts, role_key=None, actor="jobd"):
    ensure(con)
    dup = already_applied(con, company)
    if dup:
        D.log(con, actor, "decision", role_key or company, {"skip": "already applied or carded at this company", "found": dup})
        con.commit()
        return None, dup
    fields = build_fields(questions, facts, con, company, country)
    t = D.now()
    cur = con.execute("INSERT INTO cards(role_key, company, title, url, ats, country, state, created, updated, fields) VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (role_key, company, title, url, ats, country, "planned", t, t, json.dumps(fields)))
    D.log(con, actor, "decision", role_key or company, {"card": cur.lastrowid, "new_questions": sum(f["source"] == "new" for f in fields)})
    con.commit()
    return cur.lastrowid, None


def get(con, card_id):
    ensure(con)
    r = con.execute("SELECT * FROM cards WHERE id=?", (card_id,)).fetchone()
    if not r:
        raise KeyError(f"card {card_id}")
    c = dict(r)
    c["fields"] = json.loads(c["fields"])
    c["screenshots"] = json.loads(c["screenshots"] or "[]")
    c["waiting_on_veer"] = [f["label"] for f in c["fields"] if f["source"] == "new"]
    return c


def listing(con, state=None):
    ensure(con)
    sql, args = "SELECT id, company, title, state, updated, fields FROM cards", []
    if state:
        sql += " WHERE state=?"
        args.append(state)
    rows = []
    for r in con.execute(sql + " ORDER BY id DESC", args):
        f = json.loads(r["fields"])
        rows.append({"id": r["id"], "company": r["company"], "title": r["title"], "state": r["state"], "updated": r["updated"],
                     "new": sum(x["source"] == "new" for x in f), "near": sum(x["source"] == "near" for x in f)})
    return rows


def set_answer(con, card_id, field, value, actor="veer", save=True):
    """Veer (or Claude on his word) answers or edits one field. The answer is saved to the bank for next time."""
    c = get(con, card_id)
    hit = [f for f in c["fields"] if f.get("id") == field or f["label"].lower() == field.lower()]
    if not hit:
        raise KeyError(f"no field {field!r} on card {card_id}")
    f = hit[0]
    if f.get("options") and value not in f["options"]:
        raise ValueError(f"{value!r} is not one of the options: {f['options']}")
    old = f.get("value")
    f.update(value=value, source="veer" if actor == "veer" else actor, note=f"set by {actor}")
    con.execute("UPDATE cards SET fields=?, updated=? WHERE id=?", (json.dumps(c["fields"]), D.now(), card_id))
    if save and f["type"] != "input_file":
        A.add(con, f["label"], value, company=c["company"] if A.COMPANY_ONLY.search(f["label"]) else None, origin=actor)
    D.log(con, actor, "change", f"card:{card_id}", {"field": f["label"], "from": old, "to": value})
    con.commit()
    return f


def set_state(con, card_id, state, actor, note=""):
    c = get(con, card_id)
    if state == "approved":
        if actor != "veer":
            raise ValueError("only Veer can approve a card")
        if c["state"] != "review":
            raise ValueError(f"card {card_id} is {c['state']}; only a filled card in review can be approved")
        missing = [f["label"] for f in c["fields"] if f["source"] == "new" and f.get("required")]
        if missing:
            raise ValueError("answer these first: " + "; ".join(missing))
    con.execute("UPDATE cards SET state=?, updated=?, note=? WHERE id=?", (state, D.now(), note or c.get("note"), card_id))
    D.log(con, actor, "change", f"card:{card_id}", {"state": state, "from": c["state"], "note": note})
    con.commit()
