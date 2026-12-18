#!/usr/bin/env python3
"""Judge every UK, Canada, unknown-location and US software internship against the candidate profile.

Usage: python3 pipeline/elig_build.py jobs.json work_dir data_dir site/elig.js [profile.json]

For each role the newest evidence is used: the requirement sentences stored by the crawler
(work_dir/elig_crawl.json) or by the posting checker (data_dir/evidence.json). The result is one of
four states, kept apart from how well the posting was read:

  window.ELIG[id] = [state, quality, reason, sentence, checked, kind, deadline, rolling, failed, closed, ats, login]

  state    M published match | C conditional | U unknown | X explicit mismatch
  quality  full | partial | none          (none = the posting has not been read)
  failed   the day the posting could last not be opened, if it could not
  closed   the day the employer's system said the posting no longer exists, if it did
  ats      the application system behind the link (pipeline/apply.py), login: none | google | account | unknown

It also picks one role per company (pipeline/apply.py) into window.PICKS, and writes the apply feed next to
elig.js: apply_feed.json, one record per role in scope with its application system and whether it needs a login.
A role whose link is listed under another employer, or ends on an error page, is held: never picked, and marked
"hold" in the feed.

A role is never ruled out without a sentence from its posting or title, and a posting that was not
read is "unknown", never a match and never a mismatch.
"""
import collections
import datetime
import html
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import eligibility as E  # noqa: E402
from targets import better, in_scope, load  # noqa: E402
import apply as AP  # noqa: E402

MONTHS = "January February March April May June July August September October November December".split()


def month(ym):
    y, m = ym.split("-")[:2]
    return f"{MONTHS[int(m) - 1]} {y}"


def describe(prof):
    """The facts the judgement rests on, in plain words, shown on the page so they can be checked."""
    d, m, a = prof["degree"], prof["masters"], prof["available"]
    lines = [f"Final-year {d['level']}'s student in {d['field']}: teaching ends {month(d['study_ends'])}, degree awarded {month(d['award'])}."]
    where = " or ".join({"US": "the US", "CA": "Canada", "UK": "the UK"}.get(c, c) for c in m.get("countries", []))
    status = {"applied": "applied for, not yet confirmed", "offer": "offer held, not yet accepted", "confirmed": "place confirmed", "none": "not planned"}
    if m.get("status") and m["status"] != "none":
        lines.append(f"Master's in {where}: {status.get(m['status'], m['status'])}; it would start {month(m['starts'])}.")
    else:
        lines.append("No master's planned.")
    lines.append("Right to work: " + " and ".join({"UK": "the UK", "CA": "Canada", "US": "the US"}.get(c, c) for c in prof["work_rights"]) + ".")
    lines.append(f"Free to work from {month(a['from'])} to {month(a['to'])}. " + ("On a co-op programme." if prof.get("coop_registered") else "Not on a co-op programme."))
    return lines


def sentences(ev):
    """Requirement sentences from an evidence record. Older records hold short fragments rather than whole sentences."""
    if not ev:
        return []
    if "req" in ev:
        return ev["req"] or []
    out = []
    for x in (ev.get("legacy") or {}).values():
        x = re.sub(r"\s+", " ", html.unescape(html.unescape(x or "")).replace("\xa0", " ")).strip()
        if x and x not in out:
            out.append(x)
    return out


def shown(text, ev):
    """The sentence as displayed. Fragments kept by the older reader are cut mid-sentence, so they are marked as cut."""
    text = (text or "").strip()
    if text and ev and "req" not in ev:
        text = ("" if text[:1].isupper() else "… ") + text + ("" if text[-1:] in ".!?" else " …")
    return text[:340]


def write_feed(path, rows, elig, pick, today, held=None):
    """apply_feed.json: what the auto-apply runs read instead of the page. One record per role in scope, open ones only.

    Queue = state in M/C/U, pick true, login none or google, sorted by closing date (then first listed).
    hold = why a role's link must not be applied through (pipeline/apply.py holds); a held role is never a pick."""
    held = held or {}
    roles = []
    for r in rows:
        e = elig[r[18]]
        due = e[6] or r[20] or ""
        if e[0] == "X" or e[9] or (due and due < today):
            continue  # ruled out or closed
        ats = AP.ats_of(r[6])
        roles.append({"id": r[18], "company": r[0], "title": r[1], "url": r[6], "other_urls": r[22], "places": r[2], "countries": r[3],
                      "field": r[5], "state": e[0], "reason": e[2], "read": e[1], "checked": e[4], "could_not_open": e[8],
                      "closing": due, "rolling": bool(e[7]), "posted": r[7], "first_listed": r[19],
                      "ats": ats, "login": AP.login_of(r[6], ats), "pick": r[18] in pick, "hold": held.get(r[18], "")})
    roles.sort(key=lambda x: (not x["pick"], x["closing"] or "9999", "".join(chr(0x10FFFF - ord(c)) for c in x["first_listed"] or "")))
    feed = {"built": today, "about": "Internships in For you scope (UK, Canada, country not stated, US software only), closed and ruled-out roles left out. "
            "state M/C/U = match, conditional, unknown. login: none, google, account or unknown. pick: this company's one "
            "role to apply to (Software Engineer first, no quant). hold: why this link must not be applied through (listed under "
            "another employer, or it ends on an error page); such a role is never a pick. See pipeline/elig_build.py.", "roles": roles}
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(feed, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def main():
    jobs, work, data, out_path = sys.argv[1:5]
    prof = E.load_profile(sys.argv[5] if len(sys.argv) > 5 else None)
    rows = json.load(open(jobs))
    crawl = load(os.path.join(work, "elig_crawl.json"), {"read": {}})["read"]
    store = load(os.path.join(data, "evidence.json"), {"read": {}, "tried": {}})
    out, states, quals = {}, collections.Counter(), collections.Counter()
    for r in rows:
        if not in_scope(r):
            continue
        jid = r[18]
        ev = better(crawl.get(jid), store["read"].get(jid))
        quality = (ev or {}).get("quality", "none")
        res = E.evaluate(r[1], r[17], sentences(ev), prof, quality=quality, lang=(ev or {}).get("lang", ""), countries=r[3])
        if res["state"] == "X" and res["from"] == "posting" and ev and "req" not in ev:
            # The older reader kept short excerpts, which can cut a sentence in half. A role is not ruled out on
            # half a sentence: it is held as conditional until the posting has been read again in full.
            res["state"] = "C"
            res["reason"] += " This rests on an excerpt, not the whole sentence; the posting is due to be read again."
        failed = store["tried"].get(jid, "")
        if ev and failed and failed <= ev.get("checked", ""):
            failed = ""
        closed = store.get("closed", {}).get(jid, "")
        if closed and ev and closed <= ev.get("checked", ""):
            closed = ""  # read again since, so it is back
        out[jid] = [res["state"], quality, res["reason"], shown(res["evidence"], ev), (ev or {}).get("checked", ""), res["kind"],
                    r[20] or (ev or {}).get("deadline", ""), 1 if (ev or {}).get("rolling") else 0, failed, closed]
        ats = AP.ats_of(r[6])
        out[jid] += [ats, AP.login_of(r[6], ats)]
        states[res["state"]] += 1
        quals[quality] += 1
    today = datetime.date.today().isoformat()
    scoped = [r for r in rows if r[18] in out]
    held = AP.holds(rows)  # every row counts: the other employer on a shared link may be out of scope
    pick = AP.picks(scoped, out, today, held)
    info = {"date": today, "reader": E.EXTRACT_VERSION, "profile": describe(prof),
            "states": dict(states), "quality": dict(quals), "held": sum(1 for j in out if j in held)}
    tmp = out_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("window.ELIG=" + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";\n")
        f.write("window.ELIG_INFO=" + json.dumps(info, ensure_ascii=False) + ";\n")
        f.write("window.PICKS=" + json.dumps(sorted(pick), separators=(",", ":")) + ";\n")
    os.replace(tmp, out_path)
    write_feed(os.path.join(os.path.dirname(out_path) or ".", "apply_feed.json"), scoped, out, pick, today, held)
    names = {"M": "published match", "C": "conditional", "U": "unknown", "X": "explicit mismatch"}
    print("internships judged:", len(out), "|", ", ".join(f"{names[k]} {states.get(k, 0)}" for k in "MCUX"),
          "| read in full", quals.get("full", 0), "partly", quals.get("partial", 0), "not read", quals.get("none", 0),
          "| closed", sum(1 for v in out.values() if v[9]), "| company picks", len(pick), "| links held", info["held"])


if __name__ == "__main__":
    main()
