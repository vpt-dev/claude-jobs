#!/usr/bin/env python3
"""Job posts from Discord, read by Veer's own bot. No user account is automated (Discord's rules allow this).

How it fits together:
  * Veer's private server "Veer Job Feed" follows job channels from other servers. Discord only lets you follow
    announcement channels; a followed post is copied into his server as a message from that channel.
  * His bot ("claude-jobs reader") is in that server only, with View Channels + Read Message History, and the
    Message Content intent switched on in the Developer Portal. It never posts.
  * .github/workflows/discord.yml runs this every 15 minutes with the bot token (repository secret
    DISCORD_BOT_TOKEN). It reads each channel in discord_channels.json back to the last post saved and writes the
    job posts to discord.json on the discord-data branch, in the SimplifyJobs listings.json shape, so
    fallback/feed.py (the website's Job Feed) and alerts/lists.py (the apply queue) read it like the YC file.

Usage: python3 discord_feed.py --out discord.json [--channels discord_channels.json]
       python3 discord_feed.py --parse messages.json   (parse a saved API reply, for tests)
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

API = "https://discord.com/api/v10"
ROOT = os.path.dirname(os.path.abspath(__file__))
URL = re.compile(r"https?://[^\s<>()\[\]\"']+")
SKIP_HOST = re.compile(r"discord\.(com|gg)|happenstance\.ai|cdn\.discordapp|media\.discordapp|tenor\.com|giphy\.com", re.I)
ROLE_WORDS = re.compile(r"intern|co-?op|student|placement|graduate|new grad|engineer|developer|analyst|scientist|research", re.I)
FIELD_LOC = re.compile(r"^locations?$", re.I)
FIELD_CO = re.compile(r"^(company|employer|organi[sz]ation)$", re.I)
FIELD_ROLE = re.compile(r"^(role|title|position|job)$", re.I)
SEASON = re.compile(r"(summer|fall|autumn|winter|spring)\s*20\d\d|20\d\d\s*(summer|fall|winter|spring)", re.I)


def clean(s):
    s = re.sub(r"<a?:\w+:\d+>", "", s or "")            # custom emoji
    s = re.sub("[\U0001F1E6-\U0001F1FF]", "", s)        # flag emoji (FreeCareerPath titles start with one)
    s = re.sub(r"[*_`~|>#]+", "", s)                     # markdown
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)       # [text](link)
    return re.sub(r"\s+", " ", s).strip(" -–—:•")


def job_urls(text):
    return [u.rstrip(".,;:!?") for u in URL.findall(text or "") if not SKIP_HOST.search(u)]


def from_embed(e):
    """A bot's job card. Common shapes: title = role and author = company (Nordique), or title "Role @ Company",
    or fields named Company / Role / Location."""
    fields = {clean(f.get("name", "")): clean(f.get("value", "")) for f in e.get("fields") or []}
    get = lambda rx: next((v for k, v in fields.items() if rx.match(k)), "")
    title = clean(e.get("title", ""))
    company = get(FIELD_CO) or clean((e.get("author") or {}).get("name", ""))
    role = get(FIELD_ROLE)
    m = re.match(r"(.+?)\s+(?:@|at)\s+(.+)$", title)
    if not role and m and not company:
        role, company = m.group(1), m.group(2)
    elif not role:
        role = title
    if not company:  # "Company — Role" or "Company: Role"
        m = re.match(r"(.+?)\s*[—:|]\s*(.+)$", role)
        if m:
            company, role = m.group(1), m.group(2)
    if not company:  # first description line is often the company
        desc = [clean(x) for x in (e.get("description") or "").split("\n") if clean(x)]
        if desc and not ROLE_WORDS.search(desc[0]) and len(desc[0]) < 60:
            company = desc[0]
    urls = ([e["url"]] if e.get("url") else []) + job_urls(e.get("description")) + \
        [u for v in fields.values() for u in job_urls(v)]
    urls = [u for u in urls if not SKIP_HOST.search(u)]
    loc = get(FIELD_LOC)
    if not loc:  # "Locations: Newton, MA" inside the description
        m = re.search(r"locations?\s*:\s*([^\n]+)", e.get("description") or "", re.I)
        loc = clean(m.group(1)) if m else ""
    return dict(company=company, title=role, url=urls[0] if urls else "", location=loc, fields=fields)


def from_text(content):
    """A person's post, e.g. "Bilt: https://boards.greenhouse.io/... Summer 2024 Internship Program New York"."""
    urls = job_urls(content)
    if not urls:
        return None
    lines = [l for l in (content or "").split("\n") if l.strip()]
    company, title = "", ""
    for l in lines:
        if urls[0] in l:
            company = clean(l.split(urls[0])[0])
            break
    rest = [clean(l) for l in lines if urls[0] not in l and clean(l)]
    title = next((l for l in rest if ROLE_WORDS.search(l)), rest[0] if rest else "")
    return dict(company=company, title=title[:150], url=urls[0], location="", fields={})


def parse(messages, label):
    """Discord API message objects -> listings. One listing per job link; announcements without a link are skipped."""
    out, seen = [], set()
    for m in messages:
        posted = (m.get("timestamp") or "")[:10]
        ref = m.get("message_reference") or {}
        cards = [from_embed(e) for e in m.get("embeds") or [] if e.get("type", "rich") in ("rich", "article", "link")]
        cards = [c for c in cards if c["url"] and c["title"]]
        if not cards:
            c = from_text(m.get("content", ""))
            cards = [c] if c and c["title"] else []
        for c in cards:
            if c["url"] in seen:
                continue
            seen.add(c["url"])
            author = (m.get("author") or {}).get("username", "")
            terms = sorted({t.group(0).title() for t in SEASON.finditer(" ".join([c["title"]] + list(c["fields"].values())))})
            out.append({
                "company_name": c["company"] or author, "title": c["title"], "url": c["url"],
                "locations": [x.strip() for x in re.split(r"\s*[|;]\s*", c["location"]) if x.strip()],
                "terms": terms, "posted": posted, "source": label, "active": True,
                "discord": {"channel": m.get("channel_id"), "message": m.get("id"), "from": author,
                            "guild": ref.get("guild_id"), "origin_channel": ref.get("channel_id")},
            })
    return out


def get(path, token):
    req = urllib.request.Request(API + path, headers={"Authorization": "Bot " + token,
                                                       "User-Agent": "DiscordBot (https://github.com/vpt-dev/claude-jobs, 1)"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(float(json.load(e).get("retry_after", 2)) + 0.5)
                continue
            raise
    raise RuntimeError("rate limited: " + path)


KEEP = 8000  # roles, about three weeks of posts
MAX_PAGES = 30  # of 100 messages: about two weeks of posts at December 2026's pace


def messages(channel, token, last=0, fetch=None):
    """A channel's messages back to the newest one already saved. Runs can be six hours apart and the job bots post about
    100 messages in one hour, so reading only the latest 100 lost about half the posts in some gaps."""
    fetch = fetch or get
    out, before = [], ""
    for _ in range(MAX_PAGES if last else 1):
        page = fetch(f"/channels/{channel}/messages?limit=100" + (f"&before={before}" if before else ""), token)
        out += page
        if len(page) < 100 or min(int(m["id"]) for m in page) <= last:
            break
        before = min(page, key=lambda m: int(m["id"]))["id"]
        time.sleep(0.5)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--channels", default=os.path.join(ROOT, "discord_channels.json"))
    ap.add_argument("--out", default="discord.json")
    ap.add_argument("--parse", help="parse a saved list of API messages instead of calling Discord")
    a = ap.parse_args(argv)
    if a.parse:
        print(json.dumps(parse(json.load(open(a.parse)), "discord"), indent=1, ensure_ascii=False))
        return 0
    token = os.environ.get("DISCORD_BOT_TOKEN", "").strip()
    if not token:
        print("DISCORD_BOT_TOKEN is not set: add it under the repository's Settings > Secrets > Actions.")
        return 0  # not an error until the secret exists: no failure emails every 15 minutes
    cfg = json.load(open(a.channels))
    old = {}
    if os.path.exists(a.out):  # keep what earlier runs saw, so a post stays listed after it scrolls out of the last 100
        for x in json.load(open(a.out)).get("listings", []):
            old[x["url"]] = x
    errors, last = [], {}  # last: channel -> newest message saved from it
    for x in old.values():
        d = x.get("discord") or {}
        if d.get("channel") and str(d.get("message") or "").isdigit():
            last[d["channel"]] = max(last.get(d["channel"], 0), int(d["message"]))
    for ch in cfg["channels"]:
        try:
            msgs = messages(ch["id"], token, last.get(ch["id"], 0))
        except Exception as e:  # one broken channel must not stop the rest
            errors.append(f"{ch.get('name', ch['id'])}: {e}")
            continue
        for x in parse(msgs, "Discord: " + ch.get("name", ch["id"])):
            old.setdefault(x["url"], x)
    keep = sorted(old.values(), key=lambda x: x.get("posted", ""), reverse=True)[:KEEP]
    json.dump({"generated": time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime()), "errors": errors, "listings": keep},
              open(a.out, "w"), ensure_ascii=False, indent=0)
    print(f"{len(keep)} Discord roles; errors: {errors or 'none'}")
    return 1 if errors and len(errors) == len(cfg["channels"]) else 0


if __name__ == "__main__":
    sys.exit(main())
