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
