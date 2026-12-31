"""Temporary: one polite look at each suggested public page (robots.txt respected, plain reader name), to see which can be read."""
import concurrent.futures as cf, gzip, io, json, re, sys, time, urllib.parse, urllib.request, collections
import collect as c, crawl
ENT = json.load(open("mum/try.json"))
ATS = re.compile(r"paycom|paylocity|ultipro|ukg|icims|myworkday|applytojob|bamboohr|greenhouse|lever\.co|ashby|smartrecruiters|workable|jobvite|breezy|recruitee|teamtailor|pinpoint|rippling|oraclecloud|successfactors|taleo|adp\.com|dayforce|isolved|applicantpro|hireology|careerplug|clearcompany|apploi|applicantstack|appone|workstream|jazz|silkroad|avature|eightfold|phenom|talentreef|jobapscloud|governmentjobs|schooljobs|schoolspring|e3applicants|frontline|applitrack|peopleadmin|paycor|newton|gusto|zohorecruit|hrmdirect|cadient|harri|birddog|vikus|indeed|csod|jobs\.net|jobscore|jobdiva|bullhorn|haleymarketing|catsone|tracker-rms|ceipal|talentnest|jibe|radancy|symphony|kronos|saashr|paychex|myapps|prismhr|asuresoftware|trakstar|recruiterbox|snaphire|personio|homerun|dover|polymer|careers-page|heyrecruit|apply|naylor|jobtarget|ymcareers|madgex|webscribble|boxwood", re.I)
def look(e):
    try:
        return _look(e)
    except Exception as x:
        return e[0], 'parse ' + repr(x)[:80]
def join(a, b):
    try:
        return urllib.parse.urljoin(a, b.replace('&amp;', '&'))
    except ValueError:
        return ''
def host(u):
    try:
        return urllib.parse.urlparse(u).netloc
    except ValueError:
        return ''
def _look(e):
    n, url = e[0], e[3]
    try:
        h = c.page(url)
    except Exception as x:
        return n, f"{type(x).__name__} {str(x)[:70]}", "", "", "", ""
    links = {join(url, u) for u in re.findall(r"(?:href|src|action|data-\w*url)=[\"']([^\"']+)", h)} | set(re.findall(r"https?://[^\s\"'<>\\]+", h))
    links = {u for u in links if host(u)}
    boards = sorted({":".join(b) for u in links for b in [c.board_of(u)] if b})[:6]
    here = host(url)
    ats = sorted({u[:140] for u in links if ATS.search(host(u)) and host(u) != here and not re.search(r"\.(js|css|png|svg|woff2?|jpg)(\?|$)", u)})[:6]
    jobs = [u for u in links if re.search(r"/(jobs?|careers?|openings?|positions?|posting|requisition)[/-]\w", u)]
    return n, "ok", f"{len(h)//1000}k", " ".join(boards), " | ".join(ats), f"joblinks={len(jobs)} jp={h.count('JobPosting')} rss={len(re.findall(r'application/rss', h))} acct={len(re.findall(r'(?i)account(?:ing|ant|s)|billing|bookkeep', c.crawl.text(h)))} ex={jobs[0][:110] if jobs else ''}"
def pages():
    by = collections.defaultdict(list)
    for e in ENT["pages"]:
        by[urllib.parse.urlparse(e[3]).netloc].append(e)
    def one(es):
        out = []
        for e in es:
            out.append(look(e)); time.sleep(2)
        return out
    with cf.ThreadPoolExecutor(8) as p:
        for r in sorted(sum(p.map(one, by.values()), [])):
            print(" ; ".join(r), flush=True)
def boards():
    for ats, b, co in ENT["boards"]:
        try:
            rows = (c.OWN.get(ats) or c.watch.FETCH[ats])(dict(ats=ats, board=b, company=co))
            k = [(r["title"], r["locations"][:2]) for r in rows if c.rules.kind(r["title"])]
            print("BOARD", ats, b, len(rows), "wanted", len(k), k[:3], flush=True)
        except Exception as x:
            print("BOARD", ats, b, type(x).__name__, str(x)[:80], flush=True)
def show(name, f):
    try:
        print("FEED", name, f(), flush=True)
    except Exception as x:
        print("FEED", name, type(x).__name__, str(x)[:150], flush=True)
def js(u):
    if not c.allowed(u): return "robots says no"
    d = crawl.get(u); rows = d.get("jobs") or d.get("data")
    return {k: (v if not isinstance(v, (list, dict)) else f"{type(v).__name__} {len(v)}") for k, v in d.items()}, json.dumps({k: str(v)[:160] for k, v in (rows or [{}])[0].items()})[:1800]
def feeds():
    show("jeh index", lambda: c.page("https://jobseveryhour.com/feeds/index.xml")[:1500])
    show("jeh ap rss", lambda: c.page("https://jobseveryhour.com/roles/accounts-payable/feed.xml")[:1500])
    show("rfj", lambda: js("https://remotefirstjobs.com/api/search-jobs?query=accounts%20payable"))
    show("rjo", lambda: js("https://remotejobs.org/api/v1/jobs?q=accounts%20receivable&limit=50&offset=0"))
    show("remowork", lambda: c.page("https://remowork.life/feeds/jobs/finance-and-accounting")[:2500])
    show("stride", lambda: js("https://striderecruit.com/api/v1/public/jobs?q=bookkeeper&country=US&limit=50"))
    def big():
        u = "https://jobseveryhour.com/feeds/jobs.xml.gz"
        if not c.allowed(u): return "robots says no"
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": crawl.UA}), timeout=120) as r: b = r.read()
        x = b if b[:1] == b"<" else gzip.decompress(b)
        t = x.decode("utf-8", "replace"); jobs = re.findall(r"<job>.*?</job>", t, re.S)
        tag = lambda j, n: c.crawl.text(re.sub(r"<!\[CDATA\[|\]\]>", "", (re.search(rf"<{n}>(.*?)</{n}>", j, re.S) or [0, ""])[1]))
        co = collections.Counter(tag(j, "country") for j in jobs)
        k = [j for j in jobs if c.rules.kind(tag(j, "title"))]
        fl = [(tag(j, "title"), tag(j, "company"), tag(j, "city")) for j in jobs if tag(j, "city").lower() in {x.lower() for x in c.S["towns"] + c.S["nearby"]} and tag(j, "state") in ("FL", "Florida")]
        rem = [j for j in k if "remote" in tag(j, "remotetype").lower()]
        return len(b), len(x), len(jobs), co.most_common(4), "wanted", len(k), "remote wanted", len(rem), "towns", len(fl), fl[:15], re.sub(r"<description>.*?</description>", "", k[0], flags=re.S)[:1200]
    show("jeh big", big)
def dump():
    import os
    os.makedirs("dump", exist_ok=True)
    ids = set(ENT["dump"])
    todo = [(e[0], e[3]) for e in ENT["pages"] if e[0] in ids] + [tuple(x) for x in ENT["more"]]
    def one(t):
        try:
            open(f"dump/{t[0]}.html", "w").write(c.page(t[1])); return t[0], "ok"
        except Exception as x:
            return t[0], repr(x)[:120]
    with cf.ThreadPoolExecutor(6) as p:
        for r in p.map(one, todo): print("DUMP", *r)
    import base64, glob
    for f in sorted(glob.glob("dump/*.html")):
        b = base64.b64encode(gzip.compress(open(f, "rb").read())).decode()
        for i in range(0, len(b), 8000): print("B64", os.path.basename(f), b[i:i+8000])
{"pages": pages, "boards": boards, "feeds": feeds}
for w in sys.argv[1:]: globals()[w]()
