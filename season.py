"""The season being hunted for, from "target" in profile.json: the one place to change for the next cycle.

Everything that names a season or a year (which terms count, what the searches ask for) reads it from here.
"""
import json
import os
import re

try:
    _target = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "profile.json"), encoding="utf-8"))["target"]
    SEASON, YEAR = _target["season"].strip().title(), int(_target["year"])
except (OSError, ValueError, KeyError) as e:
    raise SystemExit(f'profile.json needs "target": {{"season": "summer", "year": 2027}} ({type(e).__name__}: {e})')
LABEL = f"{SEASON} {YEAR}"  # "Summer 2027"
TERMS_OK = (LABEL, f"{YEAR} start")
NOT_NOW = f"not {LABEL.lower()}"  # the reason a role for another season is left out
_ok = re.compile("|".join(map(re.escape, TERMS_OK)), re.I)
_others = "|".join(s for s in ("winter", "fall", "autumn", "spring", "summer") if s != SEASON.lower())
# A title for another season, or for the year before with no mention of this one.
OTHER_SEASON = re.compile(rf"({_others}) 20\d\d|{SEASON} {YEAR - 1}|\b{YEAR - 1}\b(?!.*{YEAR})", re.I)


def terms_ok(terms):
    """Whether a role's stated terms include this season. A role that states none may."""
    return not terms or any(_ok.search(t) for t in terms)


def fill(words):
    """Rules and searches written with {label} or {year}, for the season being hunted for."""
    return [w.replace("{label}", LABEL).replace("{year}", str(YEAR)) for w in words]
