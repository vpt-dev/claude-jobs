"""Fold another copy of first_seen.json into this one, keeping the earliest date and time for every role.

Usage: seen_merge.py data/first_seen.json other_first_seen.json

The 30-minute refresh keeps its copy on the site-data branch and the daily refresh keeps one on main. Each folds the
other's in before it builds, so a role keeps the moment it was first seen whichever run saw it first. A missing,
empty or unreadable file is ignored.
"""
import json
import os
import sys


def load(path):
    try:
        d = json.load(open(path, encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def merge(mine, other):
    out = {"ids": dict(mine.get("ids") or {}), "roles": dict(mine.get("roles") or {}), "at": dict(mine.get("at") or {})}
    for part in ("ids", "roles", "at"):
        for k, v in (other.get(part) or {}).items():
            if isinstance(v, str) and v and (k not in out[part] or v < out[part][k]):
                out[part][k] = v
    # A time is kept only where it agrees with the day: a role one copy dated earlier was not first seen at the later time.
    out["at"] = {k: v for k, v in out["at"].items() if out["ids"].get(k, v[:10]) >= v[:10]}
    return out


if __name__ == "__main__":
    here, there = sys.argv[1], sys.argv[2]
    mine, other = load(here), load(there)
    if not mine and not other:
        sys.exit(0)
    if not mine and not os.path.exists(here):
        # No store here yet: build.py must still see this as its first run, so nothing is written.
        sys.exit(0)
    out = merge(mine, other)
    json.dump(out, open(here, "w", encoding="utf-8"), separators=(",", ":"), sort_keys=True)
    print("first seen: %d roles, %d with a time" % (len(out["ids"]), len(out["at"])))
