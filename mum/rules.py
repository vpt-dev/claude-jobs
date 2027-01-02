"""Which postings the Mum tab lists: accounts payable, accounts receivable, billing, bookkeeping, clerk and staff accountant work, in the towns in
settings.json or remote in the US. Pay, hours and contract type never leave a role out.

  kind(title)               one of the kinds below, or "" for other work
  where(places, title, s)   (group, label, note): group is "town", "near", "hour" (up to about an hour's drive) or "remote", or None when it is somewhere else
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import places as P  # noqa: E402

W = r"(clerk|specialist|coordinator|associate|analyst|processor|administrator|assistant|representative|rep|technician|support|staff|accountant|agent)"
AP = re.compile(rf"\baccounts?[\s/-]*payables?\b|\bpayables?\b|\bpurchase ledger\b|\ba/p\b|\bap[/ &]+(ar\b|(\w+ )?{W})|^ap\b(?=.*\b(invoice|account))|\binvoice (processor|processing|specialist|clerk|coordinator)"
                rf"|\b(vendor|supplier) payments? {W}|\bdisbursements? {W}|\btravel (and|&) expenses? {W}|\bT&E {W}|\bfreight audit(or)?\b|\bfreight (bill )?audit", re.I)
AR = re.compile(rf"\baccounts?[\s/-]*(payable (and|&|/) )?receivables?\b|\breceivables?\b|\ba/r\b|\bar[/ &]+(ap\b|(\w+ )?({W[1:-1]}|collector|collections?))|\bcash (application|posting|poster)|\bpayment (posting|poster)|\bremittance (processor|processing|{W[1:-1]})", re.I)
BILL = re.compile(rf"\bbilling\b(.*\b{W})|\b{W}\b.*\bbilling\b|\bbillers?\b|\bcollections?\b (and \w+ |& \w+ )?{W}|\bcollections?\b\s*$|\bcredit (and|&) collections?\b|\bpatient (accounts?|account services) {W}", re.I)
OFFICE = re.compile(rf"\b(accounting|accounts|bookkeeping (and|&) accounting) (and \w+ |& \w+ |/ ?\w+ )?{W}\b|\b{W}\b.{{0,12}}\b(accounting|bookkeeping)\b|\bbookkeepers?\b|\bfinance (assistant|clerk)\b|\b(account|bank)? ?reconciliations? {W}|\baccounting data entry\b", re.I)
ACC = re.compile(r"\baccountants?\b|\bstaff accounting\b", re.I)
# Management posts, and work that only shares a word. "Senior" posts are kept and marked. Titles left blank on the form are
# out for now: leads, invoicing, full charge, fiscal, intercompany, and bookkeepers for associations, schools and churches.
BOSS = re.compile(r"\b(manager|mgr|director|head|vp|vice president|controller|comptroller|chief|cfo|partner|principal|supervisor|president|lead)\b", re.I)
BLANK = re.compile(r"\bfull[- ]charge\b|\bfiscal\b|\bintercompany\b|\binvoicing\b|\b(hoa|community association|school|church|non-?profit)\b.*\bbookkeep|\bbookkeep.*\b(hoa|community association|school|church|non-?profit)\b", re.I)
SENIOR = re.compile(r"\b(senior|sr\.?|IV|V|expert)\b", re.I)
NOT = re.compile(r"\bintern(ship)?s?\b|\bco-?op\b|software|\bdeveloper\b|\bengineer(ing)?\b|architect|\bsap\b|\boracle\b|\bimplementation\b|\bprofessor\b|instructor|\btutor|\bteacher|\bfaculty\b|\bsales (rep|exec|dev)\w*|account (executive|manager)|recruit(er|ing|ment)|"
                 r"\btax\b|\bpayroll\b|\baudit(or)?\b|forensic|\bai\b|\btrainer\b|\bproduct (manager|owner)|consultant|\b(customer|tech(nical)?) support\b|\b(customer|tech(nical)?) support\b|talent (pool|community|network)|"
                 r"\b(specimen|blood|plasma|sample|museum|library|archives?|waste|trash|data|toll|waste ?water|sewer|storm ?water|solid waste|stool|dna|urine) collections?\b|"
                 r"\b(customer|client|core|key|national|strategic|major|named|house) accounts?\b(?! (payable|receivable|and|&))", re.I)


def kind(title):
    """What sort of work a title is, or "" to leave it out. The titles wanted are the ones ticked on the form of 29 Dec 2026."""
    title = re.sub(r"\bT & E\b", "T&E", title, flags=re.I)
    ap, ar = AP.search(title), AR.search(title)
    t = title
    if ap or ar:
        t = re.sub(r"\bpayroll\b", "", t, flags=re.I)  # "Payroll and Accounts Payable Clerk" is still payables work
    if re.search(r"\bfreight\b", t, re.I):
        t = re.sub(r"\baudit(or)?\b", "", t, flags=re.I)
    if NOT.search(t) or BOSS.search(t) or BLANK.search(t):
        return ""
    if ap and ar:
        return "Payable and receivable"
    if ap or ar:
        return "Accounts payable" if ap else "Accounts receivable"
    return "Billing and collections" if BILL.search(t) else "Staff accountant" if ACC.search(t) else "Clerk and bookkeeper" if OFFICE.search(t) else ""


def senior(title):
    return bool(SENIOR.search(title))


_REMOTE = re.compile(r"\bremote\b|\bwork[- ]from[- ]home\b|\bwfh\b|\bhome[- ]?(office|based)\b|\bvirtual\b|\btelecommut|\banywhere\b", re.I)
_HYBRID = re.compile(r"\bhybrid\b|\bremote after\b|\bnot remote\b|\bon-?site\b", re.I)
_FL = re.compile(r"\bFL\b|\bFlorida\b", re.I)
_ANYWHERE = re.compile(r"\bremote\W{0,3}((with)?in |across |anywhere in |throughout )?(the )?(u\.?s\.?a?|united states)\b|\b(anywhere|nationwide)\b|\b(u\.?s\.?a?|united states)\W{0,3}remote\b", re.I)
_OWN_NAME = {"Lady Lake", "The Villages", "Ocala"}  # towns whose name alone is enough; "Leesburg" is also in Virginia and Georgia
_US = re.compile(r"[\s,;()/|_\-–—.:\d+]|\b(united states( of america)?|u\.?s\.?a?|remote|work from home|home ?office|home[- ]based|virtual|anywhere|nationwide|national|fully|100%|in|the|office|location|locations|multiple|more|only|full time|eligible|based|position)\b", re.I)


# A remote post that says in its title it is for people somewhere else, or for another country's books.
_ABROAD = re.compile(r"\b(philippines|india|china|malaysia|singapore|hong kong|indonesia|vietnam|pakistan|sri lanka|bangladesh|uk|united kingdom|ireland|nz|new zealand|australian?|canada|canadian|"
                     r"mexico|colombia|brazil|argentina|peru|chile|latam|latin america|south africa|kenya|nigeria|ghana|egypt|dubai|uae|europe|emea|apac|spain|portugal|poland|germany|france|romania|serbia|turkey)\b", re.I)
_US_TOO = re.compile(r"\b(remote|hiring|based|only)?\W*\b(in )?(the )?(united states|usa?|u\.s\.a?\.?) (or|and|&|/) |\b(or|and|&|/) ?(the )?(united states|usa?|u\.s\.)(?!\w)", re.I)


def where(places, title, s, remote=False):
    places = [re.sub(r"_", " ", p) for p in places if p]
    said = remote or any(_REMOTE.search(p) for p in places) or _REMOTE.search(title)
    flat = any(_HYBRID.search(p) for p in places) or _HYBRID.search(title)
    for group in ("towns", "nearby", "hour"):
        if group == "hour" and said and not flat:
            break  # a remote role based in Orlando is a remote role
        for p in places:
            for t in s[group]:
                if re.search(rf"\b{re.escape(t)}\b", p, re.I) and (_FL.search(p) or t in _OWN_NAME and not _other_state(p)):
                    return {"towns": "town", "nearby": "near"}.get(group, group), t, ""
    if not said or flat:
        return None
    if _ABROAD.search(title) and not _US_TOO.search(title + " " + " ".join(places if places != ["Remote"] else [])):
        return None
    named = [p for p in places if _US.sub("", p)]
    if named:
        c = P.countries(named)
        if "US" not in c:
            return None
    if any(_ANYWHERE.search(p) for p in places):
        return "remote", "Remote, US", ""
    tied = [re.sub(r"\s+", " ", re.sub(r"\(remote\)|\bremote\b( in| -|,|:)?|, (USA|United States)$", "", p, flags=re.I)).strip(" -,;:()") for p in named]
    tied = [p for p in tied if p and not _FL.search(p)]
    return "remote", "Remote, US", ("Employer lists " + "; ".join(tied[:2]) + ". Check it takes people in Florida.") if tied and len(tied) == len(named) else ""


def _other_state(p):
    m = re.search(r",\s*([A-Z]{2})\b", p)
    return bool(m and m.group(1) in P.US_STATES and m.group(1) != "FL")
