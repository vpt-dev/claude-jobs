import collect as c, io, urllib.request, pypdf, crawl, collections
for u in ("https://remotive.com/api/remote-jobs", "https://www.workingnomads.com/api/exposed_jobs/", "https://himalayas.app/jobs/api/search?q=a", "https://jobicy.com/api/jobs?count=1", "https://remoteok.com/api", "https://weworkremotely.com/remote-jobs.rss", "https://www.governmentjobs.com/careers/home/index?agency=marion"):
    print("ROBOTS", u, c.allowed(u))
h = c.page("https://careersourceclm.com/candidates/job-reports")
u = [x for x in c.re.findall(r'https?://[^"\s]+\.pdf', h) if "Career-Opp" in x][0]
with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": crawl.UA}), timeout=60) as r: b = r.read()
t = "\n".join(p.extract_text() or "" for p in pypdf.PdfReader(io.BytesIO(b)).pages)
print("PDF", u, len(t)); print(t[:3500]); print("WANTED", [l for l in t.splitlines() if c.rules.kind(l)])
for ats, b in [(s["ats"], s["board"]) for s in c.S["extra_boards"][3:]]:
    try:
        rows = (c.OWN.get(ats) or c.watch.FETCH[ats])(dict(ats=ats, board=b, company=b)); print("BOARD", ats, b, len(rows), [r["title"] for r in rows if c.rules.kind(r["title"])][:4])
    except Exception as x: print("BOARD", ats, b, repr(x)[:100])
