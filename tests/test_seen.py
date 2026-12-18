# pipeline/seen_merge.py: the 30-minute refresh and the daily refresh each keep a copy of when roles were first seen.
# Folding one into the other must keep the earliest day and time, whichever run saw the role first.
import importlib.util, os

_spec = importlib.util.spec_from_file_location("seen_merge", os.path.join(ROOT, "pipeline", "seen_merge.py"))
_m = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(_m)
_mine = {"ids": {"a": "2026-12-19", "b": "2026-12-10", "c": "2026-12-17"}, "roles": {"r1": "2026-12-19"},
         "at": {"a": "2026-12-19T05:17Z", "c": "2026-12-18T05:17Z"}}
_other = {"ids": {"a": "2026-12-18", "d": "2026-12-18", "c": "2026-12-18"}, "roles": {"r1": "2026-12-18", "r2": "2026-12-18"},
          "at": {"a": "2026-12-18T14:24Z", "d": "2026-12-18T14:54Z", "bad": 5}}
_got = _m.merge(_mine, _other)
check(_got["ids"] == {"a": "2026-12-18", "b": "2026-12-10", "c": "2026-12-17", "d": "2026-12-18"}, "first seen: the earliest day wins", str(_got["ids"]))
check(_got["roles"] == {"r1": "2026-12-18", "r2": "2026-12-18"}, "first seen: roles merge the same way", str(_got["roles"]))
check(_got["at"] == {"a": "2026-12-18T14:24Z", "d": "2026-12-18T14:54Z"}, "first seen: the earliest time wins, and a time later than the role's day is dropped", str(_got["at"]))
check(_m.merge(_mine, {}) == {"ids": _mine["ids"], "roles": _mine["roles"], "at": {"a": "2026-12-19T05:17Z"}}, "first seen: an empty copy changes nothing")
check(_m.merge({"ids": {"x": "2026-12-01"}, "roles": {}}, {"ids": {}, "roles": {}})["at"] == {}, "first seen: a store from before times were kept still merges")
check(_m.load(os.path.join(ROOT, "no-such-file.json")) == {}, "first seen: a missing file is ignored")
