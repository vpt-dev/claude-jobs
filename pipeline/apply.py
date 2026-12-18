"""What applying to a role takes, and which role to apply to at each company.

  ats_of(url)        the application system behind a posting link (greenhouse, workday, ...), or "list" / "other"
  login_of(url)      "none" (a guest form), "google" (Google sign-in offered), "account" (an account with a password)
                     or "unknown"; per-site exceptions live in data/login.json
  picks(rows, elig)  the one role per company to apply to (Veer's rule: one application per company, the Software
                     Engineer role or the closest to it, internships only, no quant roles)
  holds(rows)        roles whose link is listed under another employer or ends on an error page: never picked

Used by pipeline/elig_build.py, which writes window.PICKS into site/elig.js and the apply feed site/apply_feed.json.
"""
import json
import os
import re
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))

# (pattern on the link's host and path, system). First match wins.
ATS = [
    (r"myworkdayjobs\.com|myworkdaysite\.com|\.myworkday\.com", "workday"),
    (r"greenhouse\.io", "greenhouse"),
    (r"ashbyhq\.com", "ashby"),
    (r"lever\.co/", "lever"),
    (r"smartrecruiters\.com", "smartrecruiters"),
    (r"workable\.com", "workable"),
    (r"bamboohr\.com", "bamboohr"),
    (r"oraclecloud\.com", "oracle"),
    (r"icims\.com", "icims"),
    (r"eightfold\.ai|careers\.microsoft\.com|apply\.careers\.microsoft\.com", "eightfold"),
    (r"ultipro\.(com|ca)", "ultipro"),
    (r"taleo\.net", "taleo"),
    (r"avature\.net", "avature"),
    (r"successfactors\.|jobs\.sap\.com", "successfactors"),
    (r"applytojob\.com", "jazzhr"),
    (r"rippling\.com", "rippling"),
    (r"recruitee\.com", "recruitee"),
    (r"dayforcehcm\.com", "dayforce"),
    (r"paylocity\.com", "paylocity"),
    (r"jobvite\.com", "jobvite"),
    (r"breezy\.hr", "breezy"),
    (r"pinpointhq\.com", "pinpoint"),
    (r"teamtailor\.com", "teamtailor"),
    (r"personio\.(de|com)", "personio"),
    (r"csod\.com", "cornerstone"),
    (r"jibeapply\.com", "jibe"),
    (r"tal\.net", "oleeo"),
    (r"dover\.io|dover\.com/apply", "dover"),
    (r"careerpuck\.com", "careerpuck"),
    (r"(^|\.)(go\.vansh\.nyc|grind\.fyi|csjobs\.ca|firstjobby\.com|dreamworkhq\.com|simplify\.jobs|linkedin\.com|indeed\.com|glassdoor\.)", "list"),
]
ATS = [(re.compile(p, re.I), n) for p, n in ATS]

# What each system usually asks for before the form. Seen while applying (auto-apply/ATS_NOTES.md in the project files).
LOGIN = {
    "greenhouse": "none", "ashby": "none", "lever": "none", "smartrecruiters": "none", "workable": "none", "bamboohr": "none",
    "jazzhr": "none", "rippling": "none", "recruitee": "none", "dayforce": "none", "paylocity": "none", "jobvite": "none",
    "breezy": "none", "pinpoint": "none", "teamtailor": "none", "personio": "none", "cornerstone": "none", "dover": "none",
    "eightfold": "google",
    "workday": "account", "oracle": "account", "icims": "account", "ultipro": "account", "taleo": "account", "avature": "account",
    "successfactors": "account", "oleeo": "account",
}


def _overrides():
    try:
        return json.load(open(os.path.join(HERE, "..", "data", "login.json"), encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


OVERRIDES = _overrides()


def ats_of(url):
    u = urllib.parse.urlparse(url or "")
    where = (u.netloc + u.path).lower()
    for pat, name in ATS:
        if pat.search(where):
            return name
    return "other"


def workday_site(url):
    """'kla.wd1' for https://kla.wd1.myworkdayjobs.com/..., the key data/login.json uses for Workday sites."""
    h = urllib.parse.urlparse(url or "").netloc.lower()
    m = re.match(r"([\w-]+\.wd\d+)\.myworkday(jobs|site)\.com$", h)
    return m.group(1) if m else h


def login_of(url, ats=None):
    ats = ats or ats_of(url)
    if ats == "workday":
        got = (OVERRIDES.get("workday") or {}).get(workday_site(url))
        if got:
            return got
    host = urllib.parse.urlparse(url or "").netloc.lower()
    for h, v in (OVERRIDES.get("hosts") or {}).items():
        if host == h or host.endswith("." + h):
            return v
    return LOGIN.get(ats, "unknown")


# ---------------------------------------------------------------- one pick per company

def company_key(name):
    s = re.sub(r"[^a-z0-9 ]", "", (name or "").lower())
    return re.sub(r"\b(inc|llc|ltd|limited|plc|corp|corporation|co|company|group|technologies|technology|the|holdings)\b", "", s).replace(" ", "")


# ---------------------------------------------------------------- links that must not be applied through

# Where a posting that has gone sends its visitors: "?not_found=true", "?error=true", ".../careers/Error", ".../500", ".../oops".
DEAD_END = re.compile(r"[?&](not_found|error)=true\b|/(error|oops)/?(\?|$)|^/(404|500)/?(\?|$)", re.I)


def holds(rows):
    """{job id: reason} for roles whose link cannot be trusted to lead to that employer's own form.

    A link listed under two different employers leads to one of them at most (a traced short link once sent four
    companies' roles to a single form), and a link that ends on an error page leads nowhere. Held roles are never
    picked and the apply feed marks them, so no application is started through them. Names that are one company
    ("Huawei", "Huawei Canada") are not a clash, and the employer the link itself names keeps its role."""
    by_url, out = {}, {}
    for r in rows:
        if (r[6] or "").startswith("http"):
            by_url.setdefault(r[6], []).append(r)
    for url, rs in by_url.items():
        u = urllib.parse.urlparse(url)
        if DEAD_END.search(u.path + ("?" + u.query if u.query else "")):
            for r in rs:
                out[r[18]] = "the link ends on an error page"
            continue
        keys = {company_key(r[0]) for r in rs} - {""}
        if len(keys) < 2:
            continue
        short = min(keys, key=len)
        if all(k.startswith(short) for k in keys):
            continue  # one company under longer and shorter names
        where = re.sub(r"[^a-z0-9]", "", (u.netloc + u.path).lower())
        for r in rs:
            k = company_key(r[0])
            if not (len(k) >= 4 and k in where):
                out[r[18]] = "the same link is listed under another employer"
    return out


SWE = re.compile(r"\b(software|swe|sde|developer|full.?stack|back.?end|backend|platform engineer|infrastructure engineer|"
                 r"site reliability|devops|cloud engineer|systems engineer|engineering intern)\b", re.I)
EXACT = re.compile(r"\b(software (engineer(ing)?|developer|development)( engineer)?|swe|sde)\b", re.I)
FRONT = re.compile(r"front.?end|\bui\b|\bux\b|web design", re.I)
NOT_SWE = re.compile(r"\b(test|qa|quality assurance|sales|support|it support|help ?desk|technician|hardware|firmware|embedded|"
                     r"verification|asic|fpga|analyst)\b", re.I)
FIELD = {"Software": 1, "Data, AI & Stats": 3, "Hardware": 5, "Product": 6, "Other": 6}
LOGIN_RANK = {"none": 0, "google": 1, "unknown": 2, "account": 3}
STATE_RANK = {"M": 0, "C": 1, "U": 2}


def field_rank(title, cat):
    """0 = a Software Engineer intern title, then other software roles, front end, data and ML, then the rest."""
    if cat == "Quant":
        return None  # no quant roles
    if EXACT.search(title) and not FRONT.search(title) and not NOT_SWE.search(title):
        return 0
    if cat == "Software" and not FRONT.search(title):
        return 1 if SWE.search(title) and not NOT_SWE.search(title) else 2
    if cat == "Software":
        return 3  # front end last among software roles
    return 1 + FIELD.get(cat, 6)


def place_rank(countries):
    c = set(countries)
    return 0 if c & {"UK", "CA"} else 1 if "??" in c else 2


def picks(rows, elig, today, held=()):
    """The job ids of each company's pick among the roles that are still open, not ruled out and not held.

    rows are the dataset's rows (pipeline/build.py), elig maps job id -> the window.ELIG record, held is holds()."""
    best = {}
    for r in rows:
        e = elig.get(r[18])
        if not e or e[0] not in STATE_RANK or (len(e) > 9 and e[9]) or r[18] in held:
            continue  # ruled out, closed, not judged, or its link cannot be trusted
        due = e[6] or r[20] or ""
        if due and due < today:
            continue
        fr = field_rank(r[1], r[5])
        if fr is None or (fr > 1 and not set(r[3]) & {"UK", "CA", "??"}):
            continue  # no quant roles anywhere; in the US, software engineering roles only
        login = login_of(r[6])
        # Lower is better; among equals the soonest closing date, then the role first listed most recently.
        newest = tuple(-ord(ch) for ch in (r[19] or ""))
        # A role that asks for US work rights the profile lacks comes after the company's other roles, even unread ones.
        state = 3 if len(e) > 5 and e[5] == "rights" else STATE_RANK[e[0]]
        key = (fr, place_rank(r[3]), state, LOGIN_RANK[login], due or "9999", newest, r[18])
        ck = company_key(r[0])
        if ck and (ck not in best or key < best[ck][0]):
            best[ck] = (key, r[18])
    return {jid for _, jid in best.values()}
