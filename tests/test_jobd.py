# jobd core: database, answer bank, read-only import, locked review mode, inbox, documented commands.
import json as _json
import os as _os
import re as _re
import tempfile as _tempfile

_tmp = _tempfile.mkdtemp()
_os.environ["JOBD_HOME"] = _tmp
from jobd import db as JD  # noqa: E402
from jobd import answers as JA  # noqa: E402
from jobd import jobctl as JC  # noqa: E402

_con = JD.connect()
check(JD.get_setting(_con, "submit_mode") == "review", "jobd: review mode by default")
try:
    JD.set_setting(_con, "submit_mode", "auto", "claude")
    check(False, "jobd: submit_mode is locked")
except ValueError:
    pass
JC.dispatch(_con, ["--as", "claude", "set", "rules.no_quant", "false"])
check(JD.get_setting(_con, "rules")["no_quant"] is False, "jobd: nested rule set")
check(any(h["actor"] == "claude" for h in JC.history(_con)), "jobd: changes logged with actor")

# Answer bank: exact, company-specific, near, new.
JA.add(_con, "How did you hear about GSA?", "Company website", company="GSA")
JA.add(_con, "Are you legally authorized to work in the United Kingdom?", "Yes")
check(JA.match(_con, "How did you hear about Acme?", "Acme")["kind"] == "saved", "jobd: company name normalised away")
check(JA.match(_con, "Are you legally authorised to work in the United Kingdom? *")["kind"] in ("saved", "near"), "jobd: near match")
check(JA.match(_con, "Describe a time you failed")["kind"] == "new", "jobd: new question")

# Read-only import from TSVs, safe to re-run.
_log = _os.path.join(_tmp, "log.tsv")
with open(_log, "w") as _f:
    _f.write("when\tgroup\tid\tcompany\ttitle\tstatus\tnote\turl\n2026-11-29T22:02:28Z\tU\tab12\tGSA Capital\tSWE Intern\tapplied\tok\thttps://x/1\n")
_before = open(_log).read()
_r1 = JC.dispatch(_con, ["import", "--log", _log])
_r2 = JC.dispatch(_con, ["import", "--log", _log])
check(_r1["log"] == 1 and _r2["log"] == 0, "jobd: import is idempotent", str((_r1, _r2)))
check(open(_log).read() == _before, "jobd: import leaves the source untouched")
check(JC.explain(_con, "gsa")["applications"], "jobd: explain finds a company")

# Inbox: a command file runs on tick and leaves a result.
with open(_os.path.join(_tmp, "inbox", "001-pause.json"), "w") as _f:
    _json.dump({"actor": "claude", "argv": ["pause"]}, _f)
_t = JC.dispatch(_con, ["--as", "schedule", "tick"])
check(_t["inbox"] == ["001-pause.json"] and JD.get_setting(_con, "paused") is True, "jobd: inbox command ran")
check(_os.path.exists(_os.path.join(_tmp, "state", "today.md")), "jobd: snapshot written")
_h = JC.dispatch(_con, ["--as", "local-model", "handoff", "add", "Essay question at Acme needs Claude"])
check(JC.dispatch(_con, ["handoff", "list"])[0]["id"] == _h["id"], "jobd: handoff listed")

# Every jobctl command is documented in ENGINE.md.
_doc = open(_os.path.join(ROOT, "jobd", "ENGINE.md")).read()
_cmds = JC.build_parser()._subparsers._group_actions[0].choices.keys()
for _c in _cmds:
    check(_re.search(r"`" + _re.escape(_c) + r"[ `]", _doc) is not None, f"jobd: command {_c} documented in ENGINE.md")

# Review cards from a Greenhouse API answer (no browser, nothing sent).
from jobd import greenhouse as JG  # noqa: E402
check(JG.parse_url("https://job-boards.greenhouse.io/embed/job_app?for=janestreet&token=8589868002") == ("janestreet", "8589868002", ""), "jobd: gh embed url")
check(JG.parse_url("https://job-boards.eu.greenhouse.io/cambridgeconsultants/jobs/4512") == ("cambridgeconsultants", "4512", ".eu"), "jobd: gh eu url")
_facts = _json.load(open(_os.path.join(ROOT, "jobd", "facts.example.json")))
_facts.update(first_name="Test", last_name="Person", email="t@example.com", linkedin="https://linkedin.com/in/x", github="https://github.com/x",
              work_rights=["UK", "CA"], cv_path="/tmp/cv.pdf")
with open(_os.path.join(_tmp, "facts.json"), "w") as _f:
    _json.dump(_facts, _f)
JD.set_setting(_con, "paused", False, "veer")
_p = JC.dispatch(_con, ["plan", "https://job-boards.greenhouse.io/acme/jobs/123", "--json", _os.path.join(ROOT, "tests", "fixtures", "greenhouse_job.json")])
_card = JC.dispatch(_con, ["card", str(_p["card"])])
_by = {f["label"]: f for f in _card["fields"]}
check(_by["First Name"]["value"] == "Test" and _by["First Name"]["source"] == "profile", "jobd: card fills name from facts")
check(_by["Resume/CV"]["value"] == "/tmp/cv.pdf", "jobd: card attaches CV")
check(_by["Cover Letter"]["source"] == "skip" and _by["GitHub Profile"]["source"] == "skip", "jobd: no cover letter, optional GitHub blank")
check(_by["Are you legally authorized to work in the United Kingdom?"]["value"] == "Yes", "jobd: UK work rights yes")
check(_by["Will you now or in the future require sponsorship to work in the United States?"]["source"] == "new", "jobd: US sponsorship left to Veer")
check(_by["How did you hear about Acme?"]["value"] == "Company Website", "jobd: how heard picks the option")
check(_by["Gender"]["value"] == "Decline To Self Identify", "jobd: EEO declined")
check(_by["Why do you want to work at Acme?"]["source"] == "new", "jobd: essay waits for Veer")
check(JC.dispatch(_con, ["plan", "https://job-boards.greenhouse.io/acme/jobs/999", "--json", _os.path.join(ROOT, "tests", "fixtures", "greenhouse_job.json")]).get("skipped"), "jobd: one card per company")
try:
    JC.dispatch(_con, ["approve", str(_p["card"])])
    check(False, "jobd: planned card cannot be approved before filling")
except ValueError:
    pass
_con.execute("UPDATE cards SET state='review' WHERE id=?", (_p["card"],))
try:
    JC.dispatch(_con, ["approve", str(_p["card"])])
    check(False, "jobd: approve blocked while questions are open")
except ValueError:
    pass
try:
    JC.dispatch(_con, ["--as", "claude", "card-answer", str(_p["card"]), "question_4", "Maybe"])
    check(False, "jobd: answer must be one of the options")
except ValueError:
    pass
JC.dispatch(_con, ["card-answer", str(_p["card"]), "question_4", "Yes"])
JC.dispatch(_con, ["card-answer", str(_p["card"]), "question_6", "I like what Acme builds."])
try:
    JC.dispatch(_con, ["--as", "claude", "approve", str(_p["card"])])
    check(False, "jobd: only Veer approves")
except ValueError:
    pass
JC.dispatch(_con, ["approve", str(_p["card"])])
check(JC.dispatch(_con, ["card", str(_p["card"])])["state"] == "approved", "jobd: Veer approves a complete card")
JA.add(_con, "Why do you want to work at Notion?", "I use Notion daily.", company="Notion")
check(JA.match(_con, "Why do you want to work at Beta?", "Beta")["kind"] == "new", "jobd: company-specific answers never cross companies")
check(JA.match(_con, "Why do you want to work at Notion?", "Notion")["kind"] == "saved", "jobd: company-specific answer reused for the same company")
