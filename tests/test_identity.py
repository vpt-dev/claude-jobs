import identity as ID

SAME = [("https://boards.greenhouse.io/cloudflare/jobs/8245211?gh_src=abc", "https://job-boards.greenhouse.io/cloudflare/jobs/8245211"),
        ("https://careers.withwaymo.com/jobs?gh_jid=7001", "https://boards.greenhouse.io/waymo/jobs/7001"),
        ("https://lseg.wd3.myworkdayjobs.com/en-US/Graduate_Careers/job/London-United-Kingdom/Intern---Software-Engineer_R0124267",
         "https://lseg.wd3.myworkdayjobs.com/Careers/job/Intern---Software-Engineer_R0124267?source=x")]
DIFFERENT = [("https://careers.withwaymo.com/jobs?gh_jid=7001", "https://careers.withwaymo.com/jobs?gh_jid=7002"),
             ("https://boards.greenhouse.io/embed/job_app?token=111", "https://boards.greenhouse.io/embed/job_app?token=222"),
             ("https://careers.ibm.com/careers/JobDetail?jobId=1", "https://careers.ibm.com/careers/JobDetail?jobId=2"),
             ("https://lseg.wd3.myworkdayjobs.com/Careers/job/Intern---Software-Engineer_R0124267",
              "https://lseg.wd3.myworkdayjobs.com/Careers/job/Intern---Software-Engineer_R0124266-1"),
             ("https://boards.greenhouse.io/cloudflare/jobs/8245211", "https://boards.greenhouse.io/cloudflare/jobs/8199958"),
             ("https://careers.oracle.com/jobs/#en/sites/jobsearch/job/312345", "https://careers.oracle.com/jobs/#en/sites/jobsearch/job/399999")]
for a, b in SAME:
    check(ID.key_of(a) == ID.key_of(b), f"identity: same vacancy {a[:60]}", f"{ID.key_of(a)} vs {ID.key_of(b)}")
for a, b in DIFFERENT:
    check(ID.key_of(a) != ID.key_of(b), f"identity: different vacancies {a[:60]}", str(ID.key_of(a)))
check(ID.key_of("https://go.vansh.nyc/abc") is None and ID.key_of("https://www.linkedin.com/jobs/view/1") is None, "identity: list links carry no requisition")
check(ID.nurl("https://x.com/careers/?utm_source=a#openings") == ID.nurl("https://x.com/careers"), "identity: tracking and anchors dropped")
check(ID.no_read("https://www.linkedin.com/jobs/view/1") and not ID.no_read("https://boards.greenhouse.io/x/jobs/1"), "identity: sites not read")

# Short links are case-sensitive: go.vansh.nyc/1zx, /1zX, /1Zx and /1ZX were four employers' postings (Dec 2026).
check(len({ID.nurl(u) for u in ("https://go.vansh.nyc/1zx", "https://go.vansh.nyc/1zX", "https://go.vansh.nyc/1Zx", "https://GO.vansh.nyc/1ZX")}) == 4,
      "identity: short links differing only in case stay apart")
check(ID.nurl("https://GO.Vansh.NYC/1zX/?utm_source=x") == "https://go.vansh.nyc/1zX", "identity: short link keeps its case, host and tracking cleaned")
check(ID.nurl("https://Boards.Greenhouse.io/Acme/Jobs/1") == "https://boards.greenhouse.io/acme/jobs/1", "identity: other links still lower-cased")
check(ID.stale_short_key("https://go.vansh.nyc/1zx") and not ID.stale_short_key("https://go.vansh.nyc/123")
      and not ID.stale_short_key("https://boards.greenhouse.io/acme/jobs/1") and not ID.stale_short_key("_v"), "identity: old short-link records with letters are not trusted")
import importlib.util as _ilu
_spec = _ilu.spec_from_file_location("fix_short_links", ROOT + "/tools/fix_short_links.py")
_fx = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(_fx)
_got, _n = _fx.repair({"https://go.vansh.nyc/1zx": "https://solace.example/840", "https://go.vansh.nyc/9ab": "https://acme.example/1",
                       "https://go.vansh.nyc/77": "https://seven.example/7", "https://go.vansh.nyc/old": "https://gone.example/1"},
                      ['"url": "https://go.vansh.nyc/1zx" "url": "https://go.vansh.nyc/1ZX"', "[Role](https://go.vansh.nyc/9aB?utm_source=x)"])
check(_got == {"https://go.vansh.nyc/9aB": "https://acme.example/1", "https://go.vansh.nyc/77": "https://seven.example/7", "_v": 2},
      "identity: link repair keeps single matches under their real case and drops ambiguous or vanished ones", str(_got))
