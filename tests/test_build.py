# Posting dates from pipeline/build.py. A site that gives "December 1" with no year once broke the page
# ("posted NaN months ago") and stopped the Daily refresh from publishing, so every date is made ISO or dropped.
import ast, datetime, os, re

_src = open(os.path.join(ROOT, "pipeline", "build.py")).read()
_fn = next(n for n in ast.parse(_src).body if isinstance(n, ast.FunctionDef) and n.name == "iso_posted")
_ns = {"re": re, "datetime": datetime}
exec(compile(ast.Module(body=[_fn], type_ignores=[]), "build.py", "exec"), _ns)
iso_posted = _ns["iso_posted"]
_today = datetime.date(2026, 12, 18)
for raw, want in [("2026-12-01", "2026-12-01"), ("2026-12-01T09:30:00Z", "2026-12-01"), ("December 1", "2026-12-01"),
                  ("Dec 25", "2025-12-25"), ("December 1, 2026", "2026-12-01"), ("1 Dec 2026", "2026-12-01"),
                  ("", None), (None, None), ("soon", None), ("2026-13-40", None)]:
    got = iso_posted(raw, _today)
    check(got == want, f"posting date {raw!r}", f"-> {got!r}, wanted {want!r}")
