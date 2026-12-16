"""Browser filler: fills a review card's form in a real Chrome and stops before the final Submit.

fill(card_id)    opens the form, fills every answered field, attaches the CV, saves a screenshot of the whole
                 page, and moves the card to "review". Nothing is sent.
submit(card_id)  only for a card Veer approved: fills the form again from the card, checks every value is in
                 place, presses the form's own Submit button and waits for the confirmation page.

Uses Playwright with a dedicated Chrome profile in JOBD_HOME/chrome-profile, so sign-ins made there once are
kept. Never types passwords, never touches CAPTCHAs: a CAPTCHA, security-code box or anything unexpected
marks the card "blocked" and leaves a handoff for Veer. Install once on the Mac:
    python3 -m pip install --user playwright
"""
import json
import os
import re

from . import cards as C
from . import db as D

CONFIRM = re.compile(r"thank you for applying|application (was )?(successfully )?submitted|we.ve received your application|application received", re.I)
BLOCKERS = re.compile(r"captcha|verify you are human|security code|enter the code", re.I)


def _browser(p, headless):
    prof = os.path.join(D.home(), "chrome-profile")
    kw = {"headless": headless, "viewport": {"width": 1280, "height": 900}}
    exe = os.environ.get("JOBD_CHROME")
    if exe:
        kw["executable_path"] = exe
    else:
        kw["channel"] = "chrome"
    return p.chromium.launch_persistent_context(prof, **kw)


def _loc(page, field):
    fid = field.get("id") or ""
    for sel in (f"[id='{fid}']", f"[name='{fid}']", f"[name='job_application[{fid}]']"):
        loc = page.locator(sel)
        if loc.count():
            return loc.first
    lab = page.get_by_label(field["label"], exact=False)
    return lab.first if lab.count() else None


def _fill_one(page, field):
    """Fill one field; returns None on success or a short reason."""
    v = field.get("value")
    if field["source"] in ("skip", "new") or v in (None, ""):
        return None if field["source"] == "skip" or not field.get("required") else "no answer yet"
    el = _loc(page, field)
    if el is None:
        return "field not found on page"
    t = field["type"]
    tag = el.evaluate("e => e.tagName.toLowerCase()")
    if t == "input_file":
        if not os.path.exists(v):
            return f"file missing: {v}"
        el.set_input_files(v)
        return None
    if tag == "select":
        el.select_option(label=v)
        return None
    if t.startswith("multi_value") or el.get_attribute("role") == "combobox":
        el.click()
        el.fill(v)
        opt = page.get_by_role("option", name=v, exact=True)
        if not opt.count():
            opt = page.get_by_role("option").filter(has_text=v)
        if not opt.count():
            return f"option {v!r} not offered"
        opt.first.click()
        return None
    el.fill(v)
    return None


def _check_one(page, field):
    """True if the page shows the card's value for this field (text, select or combobox)."""
    v = field.get("value")
    if field["source"] in ("skip", "new") or not v or field["type"] == "input_file":
        return True
    el = _loc(page, field)
    if el is None:
        return False
    shown = el.evaluate("""e => {
        if (e.tagName === 'SELECT') return e.options[e.selectedIndex] ? e.options[e.selectedIndex].text : '';
        const box = e.closest('[class*=select], .field, div');
        return (e.value || '') + ' ' + (box ? box.innerText : '');
    }""")
    return v.strip().lower() in (shown or "").lower()


def _shot(page, card_id, tag):
    d = os.path.join(D.home(), "screenshots")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, f"card{card_id}-{tag}.png")
    page.screenshot(path=path, full_page=True)
    return path


def _block(con, card_id, why, actor="jobd"):
    C.set_state(con, card_id, "blocked", actor, why)
    con.execute("INSERT INTO handoffs(at, from_actor, to_actor, text) VALUES (?,?,?,?)",
                (D.now(), "jobd", "veer", f"Card {card_id} blocked: {why}"))
    con.commit()
    return {"card": card_id, "state": "blocked", "why": why}


def _open_and_fill(page, card):
    page.goto(card["url"], wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(1500)
    body = page.inner_text("body")[:5000]
    if re.search(r"no longer (accepting|available)|job (is )?closed|page not found", body, re.I) or "error=true" in page.url:
        return "posting closed", {}
    problems = {}
    for f in card["fields"]:
        why = _fill_one(page, f)
        if why:
            problems[f["label"]] = why
    return None, problems


def fill(con, card_id, headless=True, actor="jobd"):
    from playwright.sync_api import sync_playwright
    card = C.get(con, card_id)
    if card["state"] not in ("planned", "review"):
        raise ValueError(f"card {card_id} is {card['state']}")
    with sync_playwright() as p:
        ctx = _browser(p, headless)
        page = ctx.new_page()
        try:
            closed, problems = _open_and_fill(page, card)
            if closed:
                C.set_state(con, card_id, "expired", actor, closed)
                return {"card": card_id, "state": "expired", "why": closed}
            shot = _shot(page, card_id, "filled")
        finally:
            ctx.close()
    con.execute("UPDATE cards SET screenshots=?, updated=? WHERE id=?", (json.dumps([shot]), D.now(), card_id))
    for f in card["fields"]:
        if f["label"] in problems and f["source"] != "new":
            f["note"] = (f.get("note") or "") + f" [filler: {problems[f['label']]}]"
    con.execute("UPDATE cards SET fields=? WHERE id=?", (json.dumps(card["fields"]), card_id))
    C.set_state(con, card_id, "review", actor, "; ".join(f"{k}: {v}" for k, v in problems.items()))
    return {"card": card_id, "state": "review", "screenshot": shot, "problems": problems}


def submit(con, card_id, headless=True, actor="jobd"):
    from playwright.sync_api import sync_playwright
    card = C.get(con, card_id)
    if card["state"] != "approved":
        raise ValueError(f"card {card_id} is {card['state']}: only a card Veer approved can be submitted")
    if D.get_setting(con, "paused"):
        return {"paused": True}
    dup = con.execute("SELECT origin, status, at FROM applications WHERE lower(company)=lower(?) AND status IN ('applied','submitted')",
                      (card["company"],)).fetchone()
    if dup:
        C.set_state(con, card_id, "skipped", actor, f"already applied ({dup['origin']} {dup['at']})")
        return {"card": card_id, "state": "skipped", "why": "already applied at this company", "found": dict(dup)}
    with sync_playwright() as p:
        ctx = _browser(p, headless)
        page = ctx.new_page()
        try:
            closed, problems = _open_and_fill(page, card)
            if closed:
                C.set_state(con, card_id, "expired", actor, closed)
                return {"card": card_id, "state": "expired", "why": closed}
            wrong = [f["label"] for f in card["fields"] if not _check_one(page, f)]
            if problems or wrong:
                return _block(con, card_id, "form did not match the approved card: " + "; ".join(list(problems) + wrong))
            if BLOCKERS.search(page.inner_text("body")[:20000]):
                return _block(con, card_id, "CAPTCHA or security check on the form (left for Veer)")
            btn = page.get_by_role("button", name=re.compile(r"submit( application)?|apply", re.I))
            if not btn.count():
                return _block(con, card_id, "no Submit button found")
            btn.last.click()
            page.wait_for_timeout(6000)
            text = page.inner_text("body")[:20000]
            final_url = page.url
            shot = _shot(page, card_id, "submitted")
        finally:
            ctx.close()
    if CONFIRM.search(text) or "/confirmation" in final_url:
        C.set_state(con, card_id, "submitted", actor, "confirmation page seen")
        con.execute("INSERT OR IGNORE INTO applications(origin, company, title, url, status, at, note, role_key) VALUES (?,?,?,?,?,?,?,?)",
                    ("jobd", card["company"], card["title"], card["url"], "submitted", D.now(), f"card {card_id}", card.get("role_key")))
        con.execute("UPDATE cards SET screenshots=? WHERE id=?", (json.dumps(card["screenshots"] + [shot]), card_id))
        con.commit()
        return {"card": card_id, "state": "submitted", "screenshot": shot}
    if BLOCKERS.search(text):
        return _block(con, card_id, "security code or CAPTCHA after Submit (check Gmail for the code)")
    return _block(con, card_id, "no confirmation seen after Submit; check the screenshot before retrying")
