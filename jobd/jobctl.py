"""jobctl: the one command line for jobd. Veer, Claude (through Remote Control) and the local model all use it.

Run from the repository root:  python3 -m jobd.jobctl <command> [args]
Every command is documented in jobd/ENGINE.md (a test fails if one is missing there).
"""
import argparse
import glob
import json
import os
import sys
import urllib.request

from . import answers as A
from . import cards as C
from . import greenhouse as GH
from . import db as D
from . import filler as F
from . import importer as I

ACTORS = ("veer", "claude", "local-model", "jobd", "schedule")


def _print(obj):
    print(json.dumps(obj, indent=2, default=str))


# ---- read-only views -------------------------------------------------------------------------

def status(con):
    apps = con.execute("SELECT status, COUNT(*) n FROM applications GROUP BY status ORDER BY n DESC").fetchall()
    roles = con.execute("SELECT state, COUNT(*) n FROM roles GROUP BY state").fetchall()
    last_runs = con.execute("SELECT subject, MAX(at) at FROM events WHERE kind='run' GROUP BY subject").fetchall()
    errors = con.execute("SELECT at, subject, detail FROM events WHERE kind='error' ORDER BY id DESC LIMIT 5").fetchall()
    handoffs = con.execute("SELECT COUNT(*) FROM handoffs WHERE status='open'").fetchone()[0]
    C.ensure(con)
    cards = con.execute("SELECT state, COUNT(*) n FROM cards GROUP BY state").fetchall()
    return {
        "at": D.now(),
        "paused": D.get_setting(con, "paused"),
        "submit_mode": D.get_setting(con, "submit_mode"),
        "parallel_with_legacy": D.get_setting(con, "parallel_with_legacy"),
        "roles": {r["state"]: r["n"] for r in roles},
        "applications_by_status": {r["status"]: r["n"] for r in apps},
        "review_cards": {r["state"]: r["n"] for r in cards},
        "answer_bank": con.execute("SELECT COUNT(*) FROM answers WHERE approved=1").fetchone()[0],
        "open_handoffs": handoffs,
        "last_runs": {r["subject"]: r["at"] for r in last_runs},
        "recent_errors": [dict(e) for e in errors],
    }


def queue(con, limit=20):
    rows = con.execute("SELECT key, company, title, state, score, url FROM roles WHERE state IN ('queued','filled','review') "
                       "ORDER BY state='review' DESC, score DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def explain(con, term):
    """Everything known about a company or role key: roles, applications, decisions."""
    like = f"%{term.lower()}%"
    roles = [dict(r) for r in con.execute("SELECT * FROM roles WHERE key=? OR lower(company) LIKE ?", (term, like))]
    apps = [dict(r) for r in con.execute("SELECT origin, title, status, at, note, url FROM applications WHERE lower(company) LIKE ? ORDER BY at", (like,))]
    keys = [r["key"] for r in roles] + [term]
    q = "SELECT at, actor, kind, subject, detail FROM events WHERE subject IN (%s) OR lower(detail) LIKE ? ORDER BY id" % ",".join("?" * len(keys))
    events = [dict(r) for r in con.execute(q, (*keys, like))]
    return {"roles": roles, "applications": apps, "events": events[-50:]}


def history(con, actor=None, limit=30):
    sql, args = "SELECT at, actor, kind, subject, detail FROM events WHERE kind IN ('change','note')", []
    if actor:
        sql += " AND actor=?"
        args.append(actor)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    return [dict(r) for r in con.execute(sql, args)]


# ---- snapshot for Claude and the phone -------------------------------------------------------

def snapshot(con):
    h = D.home()
    st = status(con)
    st["queue"] = queue(con, 10)
    st["handoffs"] = [dict(r) for r in con.execute("SELECT id, at, from_actor, to_actor, text FROM handoffs WHERE status='open' ORDER BY id")]
    st["conversation_tail"] = [dict(r) for r in con.execute("SELECT at, actor, text FROM conversation ORDER BY id DESC LIMIT 10")]
    with open(os.path.join(h, "state", "status.json"), "w") as f:
        json.dump(st, f, indent=2, default=str)
    lines = [f"# jobd today ({st['at']})", "",
             f"- Paused: {'yes' if st['paused'] else 'no'} · submit mode: {st['submit_mode']} (never submits without Veer)",
             f"- Roles by state: {st['roles'] or 'none yet'}",
             f"- Applications on record: {sum(st['applications_by_status'].values())}",
             f"- Review cards: {st['review_cards'] or 'none yet'}",
             f"- Answer bank: {st['answer_bank']} saved answers",
             f"- Open handoffs: {st['open_handoffs']}", ""]
    if st["recent_errors"]:
        lines += ["## Recent errors", ""] + [f"- {e['at']} {e['subject']}: {e['detail']}" for e in st["recent_errors"]] + [""]
    if st["handoffs"]:
        lines += ["## Open handoffs", ""] + [f"- #{x['id']} {x['from_actor']} -> {x['to_actor']}: {x['text']}" for x in st["handoffs"]]
    with open(os.path.join(h, "state", "today.md"), "w") as f:
        f.write("\n".join(lines) + "\n")
    return os.path.join(h, "state")


# ---- command inbox: files dropped by Claude through folder access ----------------------------

def run_inbox(con):
    """Each inbox/*.json is {"actor": "...", "argv": ["pause"]}; result is written next to it in inbox/done/."""
    h = D.home()
    done = []
    for path in sorted(glob.glob(os.path.join(h, "inbox", "*.json"))):
        name = os.path.basename(path)
        try:
            with open(path) as f:
                cmd = json.load(f)
            actor = cmd.get("actor", "claude")
            if actor not in ACTORS:
                raise ValueError(f"unknown actor {actor}")
            argv = [str(a) for a in cmd["argv"]]
            if argv and argv[0] in ("tick", "inbox"):
                raise ValueError("tick/inbox cannot be queued")
            result = dispatch(con, ["--as", actor] + argv)
            out = {"ok": True, "result": result}
        except Exception as e:  # noqa: BLE001 - report every failure back to the sender
            out = {"ok": False, "error": str(e)}
            D.log(con, "jobd", "error", "inbox", {"file": name, "error": str(e)})
        with open(os.path.join(h, "inbox", "done", name), "w") as f:
            json.dump({"command": name, "at": D.now(), **out}, f, indent=2, default=str)
        os.remove(path)
        done.append(name)
    con.commit()
    return done


# ---- local model -----------------------------------------------------------------------------

def ask_local(con, prompt, actor, model=None):
    """Send a prompt to the local model (Ollama on this Mac) and log both sides in the conversation log."""
    model = model or os.environ.get("JOBD_LOCAL_MODEL", "qwen3:8b")
    url = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434") + "/api/generate"
    body = json.dumps({"model": model, "prompt": prompt, "stream": False}).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as f:
        reply = json.load(f).get("response", "")
    con.execute("INSERT INTO conversation(at, actor, text) VALUES (?,?,?)", (D.now(), f"{actor}->local-model", prompt))
    con.execute("INSERT INTO conversation(at, actor, text) VALUES (?,?,?)", (D.now(), "local-model", reply))
    con.commit()
    return reply


# ---- planning a review card -----------------------------------------------------------------

def load_facts():
    path = os.path.join(D.home(), "facts.json")
    if not os.path.exists(path):
        raise ValueError(f"no facts file at {path}: copy jobd/facts.example.json there and fill it in")
    with open(path) as f:
        facts = json.load(f)
    if facts.get("cv_path"):
        facts["cv_path"] = os.path.expanduser(facts["cv_path"])
    return facts


def plan(con, url, company=None, title=None, saved_json=None, actor="jobd"):
    """Build a review card for a Greenhouse job from its public API (no browser, nothing sent)."""
    if D.get_setting(con, "paused"):
        return {"paused": True}
    p = GH.parse_url(url)
    if not p:
        raise ValueError("not a Greenhouse job link (other systems come later)")
    board, job, eu = p
    if saved_json:
        with open(saved_json) as f:
            data = json.load(f)
    else:
        data = GH.fetch(board, job, eu)
    company = company or (data.get("company_name") or board)
    title = title or data.get("title") or ""
    card, dup = C.create(con, company, title, GH.EMBED.format(eu=eu, board=board, job=job), "greenhouse",
                         GH.country_of(data), GH.questions(data), load_facts(), role_key=f"gh:{board}:{job}", actor=actor)
    if dup:
        return {"skipped": "one application per company", "found": dup}
    c = C.get(con, card)
    return {"card": card, "company": company, "title": title, "fields": len(c["fields"]), "waiting_on_veer": c["waiting_on_veer"]}


# ---- dispatch --------------------------------------------------------------------------------

def build_parser():
    p = argparse.ArgumentParser(prog="jobctl", description="Control jobd. See jobd/ENGINE.md.")
    p.add_argument("--as", dest="actor", default="veer", choices=ACTORS, help="who is acting (logged)")
    s = p.add_subparsers(dest="cmd", required=True)
    s.add_parser("status")
    q = s.add_parser("queue"); q.add_argument("--limit", type=int, default=20)
    e = s.add_parser("explain"); e.add_argument("term")
    s.add_parser("pause"); s.add_parser("resume")
    g = s.add_parser("get"); g.add_argument("key")
    st = s.add_parser("set"); st.add_argument("key"); st.add_argument("value", help="JSON value, e.g. true, 48, \"text\"")
    im = s.add_parser("import"); im.add_argument("--log"); im.add_argument("--answers"); im.add_argument("--feed")
    am = s.add_parser("answer"); am.add_argument("question"); am.add_argument("--company")
    aa = s.add_parser("answer-add"); aa.add_argument("question"); aa.add_argument("answer"); aa.add_argument("--company")
    ho = s.add_parser("handoff"); ho.add_argument("action", choices=["add", "list", "done"]); ho.add_argument("text", nargs="?")
    ho.add_argument("--to", default="claude"); ho.add_argument("--result", default="")
    sy = s.add_parser("say"); sy.add_argument("text")
    hi = s.add_parser("history"); hi.add_argument("--actor"); hi.add_argument("--limit", type=int, default=30)
    s.add_parser("snapshot"); s.add_parser("inbox"); s.add_parser("tick")
    pg = s.add_parser("plan"); pg.add_argument("url"); pg.add_argument("--company"); pg.add_argument("--title")
    pg.add_argument("--json", help="saved API answer instead of fetching")
    cl = s.add_parser("cards"); cl.add_argument("--state")
    cs = s.add_parser("card"); cs.add_argument("id", type=int)
    ca = s.add_parser("card-answer"); ca.add_argument("id", type=int); ca.add_argument("field"); ca.add_argument("value")
    ap = s.add_parser("approve"); ap.add_argument("id", type=int)
    fl = s.add_parser("fill"); fl.add_argument("id", type=int); fl.add_argument("--show", action="store_true", help="visible browser")
    sb = s.add_parser("submit"); sb.add_argument("id", type=int); sb.add_argument("--show", action="store_true")
    sk = s.add_parser("skip"); sk.add_argument("id", type=int); sk.add_argument("--reason", default="")
    al = s.add_parser("ask-local"); al.add_argument("prompt"); al.add_argument("--model")
    return p


def dispatch(con, argv):
    a = build_parser().parse_args(argv)
    who = a.actor
    if a.cmd == "status":
        return status(con)
    if a.cmd == "queue":
        return queue(con, a.limit)
    if a.cmd == "explain":
        return explain(con, a.term)
    if a.cmd in ("pause", "resume"):
        D.set_setting(con, "paused", a.cmd == "pause", who)
        return {"paused": a.cmd == "pause"}
    if a.cmd == "get":
        top = a.key.split(".")[0]
        v = D.get_setting(con, top)
        return v.get(a.key.split(".", 1)[1]) if "." in a.key and isinstance(v, dict) else v
    if a.cmd == "set":
        try:
            val = json.loads(a.value)
        except json.JSONDecodeError:
            val = a.value
        old = D.set_setting(con, a.key, val, who)
        return {"key": a.key, "from": old, "to": val}
    if a.cmd == "import":
        out = {}
        if a.log:
            out["log"] = I.import_log(con, a.log)
        if a.answers:
            out["answers"] = I.import_answers(con, a.answers)
        if a.feed:
            out["feed"] = I.import_feed(con, a.feed)
        return out
    if a.cmd == "answer":
        return A.match(con, a.question, a.company)
    if a.cmd == "answer-add":
        ok = A.add(con, a.question, a.answer, a.company, origin=who)
        D.log(con, who, "change", "answer-bank", {"question": a.question, "answer": a.answer, "company": a.company})
        con.commit()
        return {"added": ok}
    if a.cmd == "handoff":
        if a.action == "add":
            if not a.text:
                raise SystemExit("handoff add needs text")
            cur = con.execute("INSERT INTO handoffs(at, from_actor, to_actor, text) VALUES (?,?,?,?)", (D.now(), who, a.to, a.text))
            D.log(con, who, "note", "handoff", {"id": cur.lastrowid, "to": a.to, "text": a.text})
            con.commit()
            return {"id": cur.lastrowid}
        if a.action == "done":
            con.execute("UPDATE handoffs SET status='done', done_at=?, result=? WHERE id=?", (D.now(), a.result, int(a.text)))
            D.log(con, who, "note", "handoff", {"id": int(a.text), "done": a.result})
            con.commit()
            return {"done": int(a.text)}
        return [dict(r) for r in con.execute("SELECT * FROM handoffs WHERE status='open' ORDER BY id")]
    if a.cmd == "say":
        con.execute("INSERT INTO conversation(at, actor, text) VALUES (?,?,?)", (D.now(), who, a.text))
        con.commit()
        return {"logged": True}
    if a.cmd == "history":
        return history(con, a.actor, a.limit)
    if a.cmd == "snapshot":
        return snapshot(con)
    if a.cmd == "inbox":
        return run_inbox(con)
    if a.cmd == "tick":
        for key, fn in (("legacy_log", I.import_log), ("legacy_answers", I.import_answers)):
            path = D.get_setting(con, key)
            if path and os.path.exists(os.path.expanduser(path)):
                fn(con, os.path.expanduser(path))
        done = run_inbox(con)
        D.log(con, "schedule", "run", "tick", {"inbox": done})
        con.commit()
        return {"inbox": done, "snapshot": snapshot(con)}
    if a.cmd == "plan":
        return plan(con, a.url, a.company, a.title, a.json, who)
    if a.cmd == "cards":
        return C.listing(con, a.state)
    if a.cmd == "card":
        return C.get(con, a.id)
    if a.cmd == "card-answer":
        return C.set_answer(con, a.id, a.field, a.value, who)
    if a.cmd == "approve":
        C.set_state(con, a.id, "approved", who)
        return {"approved": a.id}
    if a.cmd == "fill":
        return F.fill(con, a.id, headless=not a.show, actor=who)
    if a.cmd == "submit":
        return F.submit(con, a.id, headless=not a.show, actor=who)
    if a.cmd == "skip":
        C.set_state(con, a.id, "skipped", who, a.reason)
        return {"skipped": a.id}
    if a.cmd == "ask-local":
        return ask_local(con, a.prompt, who, a.model)
    raise SystemExit(f"unknown command {a.cmd}")


def main(argv=None):
    con = D.connect()
    try:
        out = dispatch(con, sys.argv[1:] if argv is None else argv)
    except (KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    _print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
