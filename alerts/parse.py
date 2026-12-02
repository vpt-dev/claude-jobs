"""Turn the text of a job-alert email into role leads.

Only the email's own text is used. Links to LinkedIn, Indeed, Glassdoor and csjobs.ca are never opened: their job ids
are kept only so that the same role arriving in several alerts is stored once.

parse(email) -> (source, [lead, ...]); a lead is {"title", "company", "location", "board_id"}.
An email whose format is not recognised returns source "unparsed" and no leads, and is left for a person to look at.
"""
import re

DASHES = re.compile(r"^\s*-{8,}\s*$", re.M)
URL = re.compile(r"https?://\S+")
BOARD_ID = [
    ("linkedin", re.compile(r"linkedin\.com/(?:comm/)?jobs/view/(\d+)")),
    ("indeed", re.compile(r"indeed\.[a-z.]+/\S*?[?&](?:jk|vjk)=([0-9a-f]{8,})", re.I)),
    ("glassdoor", re.compile(r"glassdoor\.[a-z.]+/\S*?(?:jobListingId|jl)=(\d+)", re.I)),
    ("csjobs", re.compile(r"csjobs\.ca/jobs/(\d+)")),
]
# Lines inside a job block that are LinkedIn/Indeed decoration, not the title, company or place.
NOISE = re.compile(r"^(apply with resume|easy apply|this company is actively hiring|actively recruiting|promoted|"
                   r"\d+ (school )?alumni|\d+ connections?|be an early applicant|new\b|just posted|urgently hiring|"
                   r"responsive employer|view job|see all jobs|£|\$|c\$|salary|estimated|\d+\s+(day|hour)s? ago|"
                   r"your job alert|you.ll receive|manage your|unsubscribe|this email was|learn why)", re.I)
CONFIRM = re.compile(r"(job alert .*(has been created|is now active)|welcome to|you.re in!|confirm your)", re.I)


def source_of(sender):
    s = (sender or "").lower()
    for name, key in (("linkedin", "linkedin.com"), ("indeed", "indeed.com"), ("glassdoor", "glassdoor"),
                      ("csjobs", "csjobs.ca"), ("ratemyplacement", "ratemyplacement"), ("ratemyplacement", "higherin"),
                      ("brightnetwork", "brightnetwork")):
        if key in s:
            return name
    return "company"


def board_id(text):
    for name, rx in BOARD_ID:
        m = rx.search(text or "")
        if m:
            return f"{name}:{m.group(1)}"
    return ""


def _clean(line):
    return re.sub(r"\s+", " ", line).strip(" \t·•|")


def _block_lead(block):
    """Title, company, location from one job block: the first three lines that are not links or decoration."""
    lines = [_clean(l) for l in block.splitlines()]
    words = [l for l in lines if l and not URL.search(l) and not NOISE.search(l) and not l.startswith("View job")]
    if len(words) < 2:
        return None
    url = " ".join(URL.findall(block))
    return {"title": words[0], "company": words[1], "location": words[2] if len(words) > 2 else "", "board_id": board_id(url)}


def _blocks_by_link(body):
    """Split a digest whose jobs are not separated by dash lines: each job ends at its link."""
    out, cur = [], []
    for line in body.splitlines():
        cur.append(line)
        if URL.search(line) and any(rx.search(line) for _, rx in BOARD_ID):
            out.append("\n".join(cur[-8:]))
            cur = []
    return out


SUBJECT_AT = re.compile(r"^(?:.*?:\s*)?(.+?)\s+at\s+(.+?)\s*$")


def parse(email):
    src = source_of(email.get("sender"))
    body = email.get("body") or ""
    subject = email.get("subject") or ""
    blocks = [b for b in DASHES.split(body) if b.strip()]
    if len(blocks) < 2:
        blocks = _blocks_by_link(body)
    leads = []
    for b in blocks:
        if not any(rx.search(b) for _, rx in BOARD_ID) and "View job" not in b:
            continue
        lead = _block_lead(b)
        if lead:
            leads.append(lead)
    # A single-job LinkedIn alert names the role in its subject: "<title> at <company>".
    if not leads and src == "linkedin":
        m = SUBJECT_AT.match(subject)
        if m and not CONFIRM.search(subject):
            leads.append({"title": m.group(1).strip(), "company": m.group(2).strip(), "location": "", "board_id": board_id(body)})
    if not leads:
        return ("confirmation" if CONFIRM.search(subject) else "unparsed"), []
    seen, out = set(), []
    for l in leads:
        k = (l["title"].lower(), l["company"].lower())
        if k not in seen:
            seen.add(k)
            out.append(l)
    return src, out
