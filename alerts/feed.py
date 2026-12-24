#!/usr/bin/env python3
"""Job-alert email feed: read each alert email once, keep the roles worth applying to, and queue them.

Usage (run from the repository root):
  python3 -m alerts.feed harvest EMAILS.jsonl [--state DIR] [--applied FILE]
  python3 -m alerts.feed resolve [--state DIR] [--site DIR]
  python3 -m alerts.feed lookups [--state DIR]
  python3 -m alerts.feed manual KEY URL [TITLE] [--state DIR]
  python3 -m alerts.feed drop KEY REASON [--state DIR]

EMAILS.jsonl holds one email per line: {"id", "date", "sender", "subject", "body"} (the body as plain text), written by
whoever reads Gmail. The state folder (default /mnt/project-files/auto-apply) holds:
  alerts_seen.tsv   every email id already read; an id there is never read again
  alert_leads.tsv   one row per role found, keyed by company + title, with its status
  alert_queue.tsv   roles ready to apply to, in the apply_queue.tsv column format, group "A"
  log.tsv           the apply log; companies with an "applied" row are skipped (one application per company)

Lead statuses: new, queued, lookup (the employer's own posting still has to be found), dup:<why>, filtered:<why>,
dropped:<why>, and from the list poller wait:<what the company's earlier attempt is waiting on> and
alt:<why another role at the company was queued instead>.
"""
import datetime
import hashlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import identity  # noqa: E402
import season  # noqa: E402
from alerts.parse import parse  # noqa: E402

STATE = "/mnt/project-files/auto-apply"
LEAD_COLS = ["key", "first_seen", "email_id", "source", "company", "title", "location", "board_id", "status", "note", "updated"]

ROLE = re.compile(r"\bintern(ship)?s?\b|placement|co-?op\b|\bsummer\b|undergraduate|student|industrial (year|trainee)|work experience", re.I)
TECH = re.compile(r"software|engineer|developer|programm|data|machine learning|\bml\b|\bai\b|artificial intelligence|analytics|"
                  r"computer|comput|tech|cyber|security|cloud|devops|platform|infrastructure|backend|back-end|full[- ]?stack|"
                  r"web|mobile|ios|android|research|scien|\bit\b|systems|digital|automation|robotics|algorithm", re.I)
BLOCK = [
    ("new grad", re.compile(r"new grad|graduate (scheme|programme|program|role|engineer|developer|analyst)|^graduate\b|"
                            r"\bgrad(uate)? 20\d\d|20\d\d grad|full[- ]time|permanent|entry[- ]level", re.I)),
    ("senior", re.compile(r"\bsenior\b|\bsr\.?\b|\bstaff\b|principal|\blead\b|manager|director|head of", re.I)),
    ("quant", re.compile(r"\bquant|trader\b|trading (intern|analyst)|quantitative", re.I)),
    ("phd", re.compile(r"\bph\.?d\b|doctoral|postdoc", re.I)),
    (season.NOT_NOW, season.OTHER_SEASON),
    ("non-tech", re.compile(r"marketing|sales|\bhr\b|human resources|recruit|finance intern|accounting|legal|"
                            r"mechanical|civil|chemical|electrical engineer|manufacturing|supply chain|procurement|"
                            r"communications|design intern|graphic|\bux\b|ui designer|(business|corporate|sales) develop(ment|er)|\bmba\b|audit(?!.*data)", re.I)),
]
# Recruiters, job boards and training firms that appear as the "company" on alerts. Employers whose names look alike are let
# through: "... Manufacturing" (Turing), "Keyfactor Campus Recruiting", Boston Consulting Group.
AGENCIES = re.compile(r"targetjobs|ededge|jobgether|hays\b|mthree|gradcracker|prospects|bright network|ratemyplacement|"
                      r"higherin|talent ?(hub|pool)|(?<!campus )(?<!university )recruit|staffing|(?<!boston )(?<!ankura )consult(ing|ancy) group|careerpuck|jobright|"
                      r"simplify|dataannotation|outlier|\bturing\b|crossover|actively hiring|confidential|stealth", re.I)


def today():
    return datetime.date.today().isoformat()


def norm(s):
    s = re.sub(r"[^a-z0-9 ]", "", (s or "").lower())
    return re.sub(r"\b(inc|llc|ltd|limited|plc|corp|corporation|co|company|group|groups|technologies|technology|the|canada|uk|"
                  r"europe|usa|us|holdings|motor)\b", "", s).replace(" ", "")


def ntitle(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def title_check(title, company):
    if AGENCIES.search(company or ""):
        return "agency or job board"
    if not ROLE.search(title):
        return "not an internship"
    for why, rx in BLOCK:
        if rx.search(title):
            return why
    if not TECH.search(title):
        return "non-tech"
    return ""


def read_tsv(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [l.rstrip("\n").split("\t") for l in f if l.strip()]


def load_leads(state):
    rows = read_tsv(os.path.join(state, "alert_leads.tsv"))
    if rows and rows[0][0] == "key":
        rows = rows[1:]
    return [dict(zip(LEAD_COLS, r + [""] * (len(LEAD_COLS) - len(r)))) for r in rows]


def save_leads(state, leads):
    path = os.path.join(state, "alert_leads.tsv")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\t".join(LEAD_COLS) + "\n")
        for l in leads:
            f.write("\t".join(str(l.get(c, "")).replace("\t", " ").replace("\n", " ") for c in LEAD_COLS) + "\n")
    os.replace(tmp, path)


def applied_companies(state, extra=None):
    """Companies that have an application, or a queued role the apply run has not got to yet.

    The queue file only grows, so a queued role stops counting once the apply log has a row for it: what happened
    to it then decides (log_blocks). A role queued and then skipped for its dates must not shut the company out."""
    out, logged = set(), set()
    for r in read_tsv(os.path.join(state, "log.tsv")):
        if len(r) > 5 and r[5] == "applied":
            out.add(norm(r[3]))
        if len(r) > 3 and r[0] != "when":
            logged.add(r[2])
            logged.add((norm(r[3]), ntitle(r[4]) if len(r) > 4 else ""))
    for r in read_tsv(os.path.join(state, "alert_queue.tsv")):
        if len(r) > 3 and r[1] not in logged and (norm(r[2]), ntitle(r[3])) not in logged:
            out.add(norm(r[2]))
    if extra and os.path.exists(extra):
        for line in open(extra, encoding="utf-8"):
            if line.strip():
                out.add(norm(line.split("\t")[0]))
    out.discard("")
    return out


def logged_companies(state):
    """Every company with any row in the apply log, whatever its status (applied, skipped, left for Veer)."""
    out = {norm(r[3]) for r in read_tsv(os.path.join(state, "log.tsv")) if len(r) > 3 and r[0] != "when"}
    out.discard("")
    return out


# What an apply-log status says about the company's other roles (one application per company):
#   applied, skipped:duplicate   an application exists: no other role there is wanted
#   skipped:veer                 Veer said to leave the company
#   later:...                    an attempt is waiting on Veer (sign-in, a question, a CAPTCHA): a new role is held behind it
#   skipped:citizenship/sponsorship   the employer wanted US work rights: its other US roles are not queued, UK and Canada ones are
# Every other skip (wrong field, wrong dates, closed, an error) is about that one vacancy and says nothing about the next.
COMPANY_WIDE = {"applied": "dup:already applied", "skipped:duplicate": "dup:already applied", "skipped:veer": "dup:Veer said to skip this company"}
US_RIGHTS = {"skipped:citizenship", "skipped:sponsorship"}


def log_blocks(state):
    """What the apply log rules out: (company -> lead status, companies not to queue US roles for, {(company, title)} looked at)."""
    company, later, us_only, tried = {}, {}, set(), set()
    for r in read_tsv(os.path.join(state, "log.tsv")):
        if len(r) < 6 or r[0] == "when":
            continue
        c, st = norm(r[3]), r[5].strip()
        if not c:
            continue
        tried.add((c, ntitle(r[4])))
        if st in COMPANY_WIDE:
            company.setdefault(c, COMPANY_WIDE[st])
        elif st.startswith("later:"):
            later[c] = "wait:company is waiting on " + st[6:]
        elif st in US_RIGHTS:
            us_only.add(c)
    for c, why in later.items():
        company.setdefault(c, why)
    return company, us_only, tried


def log_status(state):
    """The latest apply-log status per company, so a queued row can say e.g. that a sign-in is pending."""
    out = {}
    for r in read_tsv(os.path.join(state, "log.tsv")):
        if len(r) > 5 and r[0] != "when":
            out[norm(r[3])] = r[5]
    return out


def seen_ids(state):
    return {r[0] for r in read_tsv(os.path.join(state, "alerts_seen.tsv")) if r and r[0] != "email_id"}


def harvest(emails_path, state, extra=None):
    seen = seen_ids(state)
    leads = load_leads(state)
    keys = {l["key"] for l in leads}
    done = applied_companies(state, extra)
    blocked, _, tried = log_blocks(state)
    summary = {"read": [], "skipped_seen": 0, "new": 0, "repeat": 0, "filtered": 0, "dup": 0, "unparsed": []}
    seen_rows = []
    with open(emails_path, encoding="utf-8") as f:
        emails = [json.loads(l) for l in f if l.strip()]
    for e in emails:
        if e["id"] in seen:
            summary["skipped_seen"] += 1
            continue
        src, found = parse(e)
        for x in found:
            key = norm(x["company"]) + "|" + ntitle(x["title"])
            if key in keys:
                summary["repeat"] += 1
                continue
            keys.add(key)
            why = title_check(x["title"], x["company"])
            c = norm(x["company"])
            status = f"filtered:{why}" if why else "dup:already applied" if c in done else blocked.get(c) or (
                "dup:this role was already looked at" if (c, ntitle(x["title"])) in tried else "new")
            summary["new" if status == "new" else "filtered" if why else "dup"] += 1
            leads.append({"key": key, "first_seen": today(), "email_id": e["id"], "source": src, "company": x["company"],
                          "title": x["title"], "location": x["location"], "board_id": x["board_id"], "status": status,
                          "note": "", "updated": today()})
        what = "; ".join(x["company"] for x in found) if found else f"({src}, no jobs)"
        if src == "unparsed":
            summary["unparsed"].append(e["id"])
        seen_rows.append([e["id"], (e.get("date") or "")[:10], e.get("sender", ""), what])
        summary["read"].append(e["id"])
        seen.add(e["id"])
    # Roles are saved before the emails are recorded as read, so a run that stops halfway loses nothing.
    save_leads(state, leads)
    path = os.path.join(state, "alerts_seen.tsv")
    new_file = not os.path.exists(path)
    with open(path, "a", encoding="utf-8") as f:
        if new_file:
            f.write("email_id\tdate\tsender\tcompanies\n")
        for r in seen_rows:
            f.write("\t".join(c.replace("\t", " ") for c in r) + "\n")
    return summary


def load_site(site):
    def js(path, name):
        s = open(path, encoding="utf-8").read()
        i = s.index(f"window.{name}=") + len(f"window.{name}=")
        return json.JSONDecoder().raw_decode(s[i:])[0]
    return js(os.path.join(site, "data.js"), "JOBS"), js(os.path.join(site, "elig.js"), "ELIG")


def pref(title, countries):
    """Higher is better: standard SWE, then data/ML, then anything else; frontend last; UK/Canada before the US."""
    t = title.lower()
    if re.search(r"front[- ]?end|ui engineer|web developer", t):
        score = 1
    elif re.search(r"software (engineer|develop)|\bswe\b|\bsde\b|developer|software", t):
        score = 4
    elif re.search(r"data|machine learning|\bml\b|\bai\b|analytics", t):
        score = 3
    else:
        score = 2
    return score * 10 + (2 if set(countries) & {"UK", "CA"} else 0)


terms_ok = season.terms_ok


def resolve(state, site):
    jobs, elig = load_site(site)
    by_company = {}
    for r in jobs:
        if r[4] == "Internship":
            by_company.setdefault(norm(r[0]), []).append(r)
    leads = load_leads(state)
    done = applied_companies(state)
    blocked, us_only, tried = log_blocks(state)
    prior = log_status(state)
    queued, lookups = [], []
    for company in sorted({norm(l["company"]) for l in leads if l["status"] == "new"}):
        group = [l for l in leads if norm(l["company"]) == company and l["status"] == "new"]
        if company in done or company in blocked:
            for l in group:
                l.update(status="dup:already applied" if company in done else blocked[company], updated=today())
            continue
        rows = by_company.get(company, [])
        good, linkless = [], []
        for r in rows:
            e = elig.get(r[18])
            why = title_check(r[1], r[0])
            if why or not terms_ok(r[17]) or (e and e[0] == "X"):
                continue
            if (company, ntitle(r[1])) in tried or (company in us_only and not set(r[3]) & {"UK", "CA"}):
                continue  # this vacancy was looked at before, or the employer wanted US work rights
            (linkless if identity.is_indirect(r[6]) or identity.no_read(r[6]) else good).append(r)
        if good:
            best = max(good, key=lambda r: (pref(r[1], r[3]), season.LABEL in r[17], {"M": 3, "C": 2, "U": 1}.get((elig.get(r[18]) or ["U"])[0], 1)))
            e = elig.get(best[18])
            note = f"from {group[0]['source']} alert: {group[0]['title']}; site eligibility {e[0] if e else 'not judged'}"
            if company in prior:
                note += f"; apply log already has this company as {prior[company]}"
            row = ["A", best[18], best[0], best[1], "/".join(best[2]), best[6], note]
            append_queue(state, row)
            done.add(company)
            queued.append(row)
            for l in group:
                l.update(status="queued", note=f"{best[1]} {best[6]}", updated=today())
        else:
            for l in group:
                if (company, ntitle(l["title"])) in tried:
                    l.update(status="dup:this role was already looked at", updated=today())
            group = [l for l in group if l["status"] == "new"]
            if not group:
                continue
            hint = f"site has it only via a list link: {linkless[0][1]}" if linkless else "not on the site"
            for l in group:
                l.update(status="lookup", note=hint, updated=today())
            lookups.append(group[0])
    save_leads(state, leads)
    return queued, lookups


def append_queue(state, row):
    with open(os.path.join(state, "alert_queue.tsv"), "a", encoding="utf-8") as f:
        f.write("\t".join(str(c).replace("\t", " ") for c in row) + "\n")


def manual(state, key, url, title=None):
    leads = load_leads(state)
    match = [l for l in leads if l["key"] == key]
    if not match:
        raise SystemExit(f"no lead {key}")
    l = match[0]
    if identity.no_read(url) or identity.is_indirect(url):
        raise SystemExit("that link is a job board, not the employer's own posting")
    c, blocked = norm(l["company"]), log_blocks(state)[0]
    if c in applied_companies(state):
        l.update(status="dup:already applied", updated=today())
    elif c in blocked:
        l.update(status=blocked[c], updated=today())
    else:
        rid = hashlib.sha1(url.encode()).hexdigest()[:12]
        append_queue(state, ["A", rid, l["company"], title or l["title"], l["location"], url, f"from {l['source']} alert, found by hand"])
        for x in leads:
            if norm(x["company"]) == norm(l["company"]) and x["status"] in ("new", "lookup"):
                x.update(status="queued" if x is l else "dup:same company queued", note=url, updated=today())
    save_leads(state, leads)


def drop(state, key, reason):
    leads = load_leads(state)
    for l in leads:
        if l["key"] == key:
            l.update(status="dropped:" + reason, updated=today())
    save_leads(state, leads)


def main(argv):
    args = list(argv)

    def opt(name, default=None):
        if name in args:
            i = args.index(name)
            v = args[i + 1]
            del args[i:i + 2]
            return v
        return default
    state = opt("--state", STATE)
    site = opt("--site", os.path.join(ROOT, "site"))
    extra = opt("--applied")
    cmd = args[0] if args else ""
    if cmd == "harvest":
        print(json.dumps(harvest(args[1], state, extra), indent=1))
    elif cmd == "resolve":
        q, look = resolve(state, site)
        print(f"queued {len(q)}, to look up {len(look)}")
        for r in q:
            print("QUEUED\t" + "\t".join(r[2:6]))
        for l in look:
            print(f"LOOKUP\t{l['key']}\t{l['company']}\t{l['title']}\t{l['location']}\t{l['note']}")
    elif cmd == "lookups":
        for l in load_leads(state):
            if l["status"] == "lookup":
                print(f"{l['key']}\t{l['company']}\t{l['title']}\t{l['location']}\tsince {l['updated']}\t{l['note']}")
    elif cmd == "manual":
        manual(state, args[1], args[2], args[3] if len(args) > 3 else None)
    elif cmd == "drop":
        drop(state, args[1], " ".join(args[2:]))
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
