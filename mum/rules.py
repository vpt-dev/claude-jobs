"""Which postings the Mum tab lists: accounts payable, accounts receivable and staff accountant work, in the towns in
settings.json or remote in the US. Pay, hours and contract type never leave a role out.

  kind(title)               "Accounts payable", "Accounts receivable", "Staff accountant" or ""
  where(places, title, s)   (group, label, note): group is "town", "near" or "remote", or None when it is somewhere else
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import places as P  # noqa: E402

AP = re.compile(r"\baccounts?[\s/-]*payables?\b|\bpayables?\b|\bpurchase ledger\b|\ba/p\b|\bap[/ &]+(ar\b|(\w+ )?(specialist|clerk|analyst|associate|coordinator|processor|accountant|administrator|assistant|representative|lead|supervisor))|^ap\b(?=.*\b(invoice|account))|\binvoice (processor|processing|specialist|clerk|coordinator)|\binvoicing (specialist|clerk)", re.I)
AR = re.compile(r"\baccounts?[\s/-]*(payable (and|&|/) )?receivables?\b|\breceivables?\b|\ba/r\b|\bar[/ &]+(ap\b|(\w+ )?(specialist|clerk|analyst|associate|coordinator|accountant|administrator|assistant|representative|lead|supervisor|collector|collections?))|\bcredit (and|&) collections?\b|\bcash application", re.I)
ACC = re.compile(r"\baccountants?\b|\b(accounting|accounts|bookkeeping (and|&) accounting) (and \w+ |& \w+ |/ ?\w+ )?(clerk|assistant|specialist|associate|technician|coordinator|administrator|representative|support|analyst|staff)\b|\bstaff accounting\b|\bfiscal (assistant|clerk|specialist)\b", re.I)
# Management posts, and work that only shares a word. "Senior" posts are kept and marked.
BOSS = re.compile(r"\b(manager|mgr|director|head|vp|vice president|controller|comptroller|chief|cfo|partner|principal|supervisor|president)\b", re.I)
SENIOR = re.compile(r"\b(senior|sr\.?|lead|IV|V|expert)\b", re.I)
NOT = re.compile(r"\bintern(ship)?s?\b|\bco-?op\b|software|\bdeveloper\b|\bengineer(ing)?\b|architect|\bsap\b|\boracle\b|\bimplementation\b|\bprofessor\b|instructor|\btutor|\bteacher|\bfaculty\b|\bsales (rep|exec|dev)\w*|account (executive|manager)|recruit(er|ing|ment)|"
                 r"\btax\b|\bpayroll\b|\baudit(or)?\b|forensic|\bai\b|\btrainer\b|\bproduct (manager|owner)|consultant|talent (pool|community|network)|"
                 r"\b(customer|client|core|key|patient|national|strategic|major|named|house) accounts?\b(?! (payable|receivable|and|&))", re.I)


def kind(title):
    ap, ar = AP.search(title), AR.search(title)
    if re.sub(r"\bpayroll\b", "", title, flags=re.I) != title and (ap or ar):
        title = re.sub(r"\bpayroll\b", "", title, flags=re.I)  # "Payroll and Accounts Payable Clerk" is still payables work
    if NOT.search(title) or BOSS.search(title):
        return ""
    if ap and ar:
        return "Payable and receivable"
    if ap or ar:
        return "Accounts payable" if ap else "Accounts receivable"
    return "Staff accountant" if ACC.search(title) else ""


def senior(title):
    return bool(SENIOR.search(title))


_REMOTE = re.compile(r"\bremote\b|\bwork[- ]from[- ]home\b|\bwfh\b|\bhome[- ]?(office|based)\b|\bvirtual\b|\btelecommut|\banywhere\b", re.I)
_HYBRID = re.compile(r"\bhybrid\b|\bnot remote\b|\bon-?site\b", re.I)
_FL = re.compile(r"\bFL\b|\bFlorida\b", re.I)
_OWN_NAME = {"Lady Lake", "The Villages", "Ocala"}  # towns whose name alone is enough; "Leesburg" is also in Virginia and Georgia
_US = re.compile(r"[\s,;()/|_\-–—.:\d+]|\b(united states( of america)?|u\.?s\.?a?|remote|work from home|home ?office|home[- ]based|virtual|anywhere|nationwide|national|fully|100%|in|the|office|location|locations|multiple|more|full time|eligible|based|position)\b", re.I)


def where(places, title, s, remote=False):
    places = [re.sub(r"_", " ", p) for p in places if p]
    for group in ("towns", "nearby"):
        for p in places:
            for t in s[group]:
                if re.search(rf"\b{re.escape(t)}\b", p, re.I) and (_FL.search(p) or t in _OWN_NAME and not _other_state(p)):
                    return ("town" if group == "towns" else "near"), t, ""
    said = remote or any(_REMOTE.search(p) for p in places) or _REMOTE.search(title)
    if not said or any(_HYBRID.search(p) for p in places) or _HYBRID.search(title):
        return None
    named = [p for p in places if _US.sub("", p)]
    if named:
        c = P.countries(named)
        if "US" not in c:
            return None
    tied = [re.sub(r"\s+", " ", re.sub(r"\(remote\)|\bremote\b( in| -|,|:)?|, (USA|United States)$", "", p, flags=re.I)).strip(" -,;:()") for p in named]
    tied = [p for p in tied if p and not _FL.search(p)]
    return "remote", "Remote, US", ("Employer lists " + "; ".join(tied[:2]) + ". Check it takes people in Florida.") if tied and len(tied) == len(named) else ""


def _other_state(p):
    m = re.search(r",\s*([A-Z]{2})\b", p)
    return bool(m and m.group(1) in P.US_STATES and m.group(1) != "FL")
