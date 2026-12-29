#!/usr/bin/env python3
"""Record what every application form behind the Mum tab asks: questions, options, length limits and cover letter.

  python3 mum/forms.py --jobs mum.json --out DIR [--minutes 40] [--limit N]

Reading only. It opens the public form and never types, uploads, signs in or submits. Where a site wants an account before it shows the form, the
role is marked "sign-in". DIR/forms.json is kept on the `mum-forms-data` branch by .github/workflows/mum-forms.yml; a form is read once and read
again after two weeks.
"""
import argparse
import asyncio
import datetime
import json
import os
import re
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import form_apis as A  # noqa: E402

NOW = datetime.datetime.now(datetime.timezone.utc)
SIGN_IN = {"indeed.com": "Indeed", "linkedin.com": "LinkedIn"}  # these show their own form only to signed-in people
PAY = re.compile(r"\$\s?\d[\d,]*(?:\.\d+)?\s?[kK]?(?:\s*(?:/|per|an?)\s*(?:hour|hr|year|yr|annum|month|week))?(?:\s*(?:-|–|—|to|and|through)\s*\$?\s?\d[\d,]*(?:\.\d+)?\s?[kK]?)?(?:\s*(?:/|per|an?)\s*(?:hour|hr|year|yr|annum|month|week)|\s+(?:hourly|annually|annual))?")
SCRAPE = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "form_scrape.js"), encoding="utf-8").read()


def from_advert(r):
    """Keep only what is needed from the advert text: the pay it states and what it says about cover letters."""
    d = r.pop("desc", "") or ""
    around = [m for m in PAY.finditer(d) if re.search(r"pay|salary|compensation|hour|hr|annual|year|wage|range|rate", d[max(0, m.start() - 90):m.end() + 40], re.I) and len(re.sub(r"\D", "", m[0])) >= 2]
    r["advert_pay"] = list(dict.fromkeys(m[0].strip() for m in around))[:4]
    r["cover_text"] = [s.strip()[:300] for s in re.findall(r"[^.!?]{0,160}cover letter[^.!?]{0,140}[.!?]?", d, re.I)][:2]
    r["advert_read"] = len(d) > 400
    return r


APPLY = re.compile(r"^\W*(apply( now| here| online| today| for (this|the) (job|position|role|opening).*| to (this|the) (job|position).*| manually| without .*| as (a )?guest| with(out)? account)?|start (your )?application|begin application|i'?m interested|continue as (a )?guest|continue without .*|guest application|quick apply|apply (on|at) .*site|(type|enter|fill) (it|out|in) .*(myself|manually)|enter manually|type it in my ?self)\W*$", re.I)
FIRST = re.compile(r"manually|guest|without|my ?self", re.I)
AVOID = re.compile(r"linkedin|indeed|google|facebook|seek|monster|resume|cv\b|sms|text|whatsapp", re.I)


async def fields(page):
    got, seen = [], set()
    for fr in page.frames:
        try:
            for o in json.loads(await fr.evaluate(SCRAPE)):
                k = (o["label"], o["type"], tuple(o["options"][:4]))
                if k not in seen:
                    seen.add(k)
                    got.append(o)
        except Exception:
            pass
    return got


async def words(page):
    out = []
    for fr in page.frames:
        try:
            out.append(await fr.evaluate("document.body ? document.body.innerText : ''"))
        except Exception:
            pass
    return "\n".join(out)


async def open_lists(page, got):
    """Custom dropdowns only show their options when opened: open each one, read it and close it again."""
    for fr in page.frames:
        try:
            boxes = await fr.query_selector_all('[role=combobox]:not(select), button[aria-haspopup=listbox]')
        except Exception:
            continue
        for b in boxes[:40]:
            try:
                label = await b.evaluate("e => window.__label ? window.__label(e) : ''")
                o = next((x for x in got if x["label"] == label and not x["options"]), None)
                if not o:
                    continue
                await b.click(timeout=1500)
                await page.wait_for_timeout(350)
                o["options"] = await fr.evaluate("[...document.querySelectorAll('[role=option]')].filter(e => e.getClientRects().length).map(e => e.innerText.trim()).filter(Boolean).slice(0, 80)")
                o["type"] = "select"
                await page.keyboard.press("Escape")
            except Exception:
                pass


def is_form(got):
    """An application form, not a search box or a newsletter sign-up."""
    names = " | ".join(o["label"].lower() for o in got)
    return len(got) >= 4 and bool(re.search(r"first name|last name|full name|legal name|\bname\b|resume|\bcv\b|phone", names)) and not any(o["type"] == "password" for o in got)


async def browse(ctx, url):
    page = await ctx.new_page()
    r = dict(status="not read", questions=[], hops=[])
    try:
        resp = await page.goto(url, wait_until="domcontentloaded", timeout=35000)
        try:
            await page.wait_for_load_state("networkidle", timeout=9000)
            await page.wait_for_timeout(1500)
        except Exception:
            pass
        first = await words(page)
        r["desc"] = first
        ld = await page.evaluate("[...document.querySelectorAll('script[type=\"application/ld+json\"]')].map(s => s.textContent)")
        r["ld"] = [x for x in ld if "JobPosting" in x][:1]
        if (resp and resp.status in (404, 410)) or re.search(r"no longer (available|accepting|open|active|posted)|position (has been|is) (filled|closed)|job (is )?(closed|expired|not found)|has expired", first[:3000], re.I):
            r["status"] = "closed"
        for hop in range(5):
            r["hops"].append(page.url)
            for fr in page.frames:  # a known form system inside the page or behind the link
                known = A.from_url(fr.url)
                if known and known.get("status") == "ok":
                    d = r.get("desc")
                    r.update(known, form_url=fr.url)
                    r["desc"] = (known.get("desc") or "") + " " + (d or "")
                    return r
                if known and known.get("status") == "sign-in":
                    r.update(status="sign-in", system="Workday")
                    r["location"] = known.get("location") or ""
                    return r
            got = await fields(page)
            if is_form(got):
                await open_lists(page, got)
                text = await words(page)
                more = bool(re.search(r"^\s*(next|continue|save (and|&) continue|next step|next page)\b.{0,12}$", text, re.I | re.M)) or bool(re.search(r"\b(step|page) 1 (of|/) [2-9]", text, re.I))
                r.update(status="ok", questions=got, form_url=page.url, first_page_only=more)
                return r
            if any(o["type"] == "password" for o in got) or re.search(r"(sign in|log ?in|create an account|register).{0,60}(to (apply|continue)|before)|returning (applicant|candidate|user)s?", await words(page), re.I) and hop:
                r["status"] = "sign-in"
            spot = None
            for fr in page.frames:
                try:
                    items = await fr.query_selector_all("a, button, input[type=button], input[type=submit], [role=button]")
                except Exception:
                    continue
                for e in items[:400]:
                    try:
                        t = ((await e.inner_text()) or (await e.get_attribute("value")) or (await e.get_attribute("aria-label")) or "").strip()
                        if len(t) < 70 and APPLY.match(t) and not AVOID.search(t) and await e.is_visible():
                            if not spot or (FIRST.search(t) and not FIRST.search(spot[1])):
                                spot = (e, t)
                    except Exception:
                        pass
            if not spot:  # some sites draw the button out of plain elements
                for fr in page.frames:
                    try:
                        for e in await fr.get_by_text(re.compile(r"^\s*apply( now| online| to position| for (this )?job)?\s*$", re.I)).all():
                            if await e.is_visible():
                                spot = (e, "Apply (text)")
                                break
                    except Exception:
                        pass
                    if spot:
                        break
            if not spot or sum(h.startswith("clicked") for h in r["hops"]) >= 2 and r["hops"][-1] == r["hops"][-3]:
                break
            before, n = page.url, len(ctx.pages)
            try:
                await spot[0].click(timeout=5000)
            except Exception:
                break
            await page.wait_for_timeout(2500)
            r["hops"].append("clicked " + spot[1])
            pop = [p for p in ctx.pages if p is not page and await p.opener() is page]
            if pop:
                old, page = page, pop[-1]
                await old.close()
            try:
                await page.wait_for_load_state("networkidle", timeout=8000)
            except Exception:
                pass
        text = await words(page)
        if r["status"] == "not read":
            if len(r["hops"]) > 1 and re.search(r"sign in|log ?in", text, re.I) and re.search(r"create (an |a new |your )?(account|profile|one)|don.t have an account|new user|register|first time", text, re.I):
                r["status"] = "sign-in"
            if re.search(r"captcha|verify you are (a )?human|are you a robot|access denied|just a moment|forbidden|unusual traffic", text[:2500], re.I):
                r["status"] = "refused"
        r["last_text"] = re.sub(r"\s+", " ", text)[:500]
        r["last_fields"] = [o["label"][:80] for o in await fields(page)][:12]
    except Exception as e:
        r["status"] = f"error {type(e).__name__}"
        r["why"] = str(e)[:160]
    finally:
        r["hops"] = [h[:250] for h in r["hops"]][:12]
        try:
            await page.close()
        except Exception:
            pass
    return r


def place_and_pay(r):
    for x in r.pop("ld", None) or []:
        try:
            d = json.loads(x)
            d = d if isinstance(d, dict) else d[0]
            d = next((g for g in d.get("@graph", []) if g.get("@type") == "JobPosting"), d)
            at = d.get("jobLocation") or []
            names = []
            for loc in at if isinstance(at, list) else [at]:
                a = loc.get("address") or {}
                if isinstance(a, dict):
                    names.append(", ".join(str(a[k]) for k in ("addressLocality", "addressRegion") if a.get(k)))
            if not r.get("location"):
                r["location"] = "; ".join(dict.fromkeys(n for n in names if n))[:200]
            v = (d.get("baseSalary") or {})
            u = v.get("value") if isinstance(v, dict) else None
            if isinstance(u, dict) and (u.get("minValue") or u.get("value")) and not r.get("form_pay"):
                lo, hi = u.get("minValue") or u.get("value"), u.get("maxValue") or u.get("value")
                nums = list(dict.fromkeys(f"${float(n):,.2f}".replace(".00", "") for n in (lo, hi) if n and float(n) > 0))
                r["form_pay"] = " to ".join(nums) + (f" per {str(u.get('unitText')).lower()}" if u.get("unitText") else "") if nums else ""
            if len(r.get("desc") or "") < 1500:
                r["desc"] = (r.get("desc") or "") + " " + A.clean(d.get("description"))
        except Exception:
            pass
    return r


async def main_(todo, done, until):
    from playwright.async_api import async_playwright
    lanes, hosts = asyncio.Semaphore(8), {}

    def finish(j, r):
        r = from_advert(place_and_pay(r))
        r["read"] = NOW.isoformat(timespec="minutes")
        old = done.get(j["url"])
        if old and old["status"] == "ok" and r["status"] not in ("ok", "closed"):
            old["read"] = r["read"]  # keep what was read before when a site is having a bad day
            return
        done[j["url"]] = r

    async with async_playwright() as p:
        b = await p.chromium.launch()

        async def one(j):
            u = j["url"]
            host = urllib.parse.urlsplit(u).hostname or ""
            own = next((n for h, n in SIGN_IN.items() if host == h or host.endswith("." + h)), None)
            if own:
                finish(j, dict(status="sign-in", system=own, questions=[]))
                return
            async with lanes, hosts.setdefault(".".join(host.split(".")[-2:]), asyncio.Semaphore(2)):
                if time.time() > until:
                    return
                r = None
                try:
                    r = await asyncio.to_thread(A.from_url, u)
                except Exception as e:
                    r = dict(status=f"error {type(e).__name__}", why=str(e)[:160])
                if not r or (r["status"] != "closed" and r["status"] != "ok" and r["status"] != "sign-in"):
                    ctx = await b.new_context(viewport={"width": 1280, "height": 1600})
                    try:
                        r = await asyncio.wait_for(browse(ctx, u), 110)
                    except asyncio.TimeoutError:
                        r = dict(status="error timeout", questions=[])
                    finally:
                        await ctx.close()
                finish(j, r)
                print(done[u]["status"], len(done[u].get("questions") or []), j["company"], "|", j["title"], "|", host, flush=True)
        await asyncio.gather(*(one(j) for j in todo))
        await b.close()


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--minutes", type=float, default=40)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--retry", action="store_true", help="read again every form that did not come out")
    a = ap.parse_args(argv)
    jobs = json.load(open(a.jobs, encoding="utf-8"))["jobs"]
    path = os.path.join(a.out, "forms.json")
    done = json.load(open(path, encoding="utf-8"))["forms"] if os.path.exists(path) else {}
    stale = (NOW - datetime.timedelta(days=14)).isoformat()

    def due(j):
        r = done.get(j["url"])
        return not r or r["read"] < stale or (r["status"] not in ("ok", "closed", "sign-in") and (a.retry or r["read"] < (NOW - datetime.timedelta(hours=20)).isoformat()))
    todo = [j for j in jobs if due(j)]
    todo.sort(key=lambda j: {"town": 0, "near": 1}.get(j["group"], 2))
    if a.limit:
        todo = todo[:a.limit]
    print(len(jobs), "roles,", len(todo), "forms to read", flush=True)
    asyncio.run(main_(todo, done, time.time() + a.minutes * 60))
    live = {j["url"] for j in jobs}
    forms = {u: r for u, r in done.items() if u in live or r["read"] >= (NOW - datetime.timedelta(days=60)).isoformat()}
    os.makedirs(a.out, exist_ok=True)
    json.dump({"built": NOW.isoformat(timespec="minutes"), "forms": forms}, open(path, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    count = {}
    for u in live & set(forms):
        count[forms[u]["status"]] = count.get(forms[u]["status"], 0) + 1
    print(count)


if __name__ == "__main__":
    main(sys.argv[1:])
