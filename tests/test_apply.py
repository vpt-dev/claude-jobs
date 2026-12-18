# Application system, login and one pick per company (pipeline/apply.py); closed postings (check_postings.py); scope (targets.py).
import sys as _sys
_sys.path.insert(0, ROOT + "/pipeline")
import apply as AP  # noqa: E402
import targets as TG  # noqa: E402
import check_postings as CP  # noqa: E402

for url, ats, login in [("https://boards.greenhouse.io/acme/jobs/1", "greenhouse", "none"),
                        ("https://jobs.ashbyhq.com/acme/0b1c", "ashby", "none"),
                        ("https://nvidia.wd5.myworkdayjobs.com/en-US/X/job/Y_R1", "workday", "account"),
                        ("https://kla.wd1.myworkdayjobs.com/Search/job/Y_R1", "workday", "google"),
                        ("https://proofpoint.wd5.myworkdayjobs.com/proofpointcareers/job/Y", "workday", "none"),
                        ("https://go.vansh.nyc/abc", "list", "unknown"),
                        ("https://www.csjobs.ca/job/1", "list", "unknown"),
                        ("https://careers-acme.icims.com/jobs/1/job", "icims", "account"),
                        ("https://example.com/careers/1", "other", "unknown")]:
    check(AP.ats_of(url) == ats and AP.login_of(url) == login, f"apply: {url[:50]}", f"{AP.ats_of(url)} {AP.login_of(url)}")

check(AP.field_rank("Software Engineer Intern", "Software") == 0, "apply: SWE title ranks first")
check(AP.field_rank("Software Engineer Intern", "Software") < AP.field_rank("IT Support Intern", "Software") < AP.field_rank("Frontend Developer Intern", "Software")
      < AP.field_rank("Data Science Intern", "Data, AI & Stats"), "apply: software, then front end, then data")
check(AP.field_rank("Quantitative Developer Intern", "Quant") is None, "apply: no quant roles")


def row(i, co, title, cat, ctry, url="https://boards.greenhouse.io/x/jobs/1", seen="2026-12-01"):
    r = [co, title, [], ctry, "Internship", cat, url, "", "", 0, "", "", [], 0, 0, 0, "", [], f"id{i}", seen, "", "", [], "", []]
    return r


E_ = lambda s="U", closed="": [s, "none", "", "", "", "", "", 0, "", closed]
rows = [row(1, "Acme Inc", "Data Science Intern", "Data, AI & Stats", ["UK"]),
        row(2, "Acme", "Software Engineer Intern", "Software", ["UK"]),
        row(3, "Acme", "Software Engineer Intern", "Software", ["US"]),
        row(4, "Beta", "Data Analyst Intern", "Data, AI & Stats", ["US"]),          # US: software only
        row(5, "Gamma", "Software Engineer Intern", "Software", ["CA"]),
        row(6, "Gamma", "Software Developer Intern", "Software", ["CA"]),
        row(7, "Delta", "Software Engineer Intern", "Software", ["UK"]),
        row(8, "Eps", "Quant Researcher Intern", "Quant", ["UK"])]
elig = {"id1": E_("M"), "id2": E_("U"), "id3": E_("M"), "id4": E_("M"), "id5": E_("C"), "id6": E_("M"), "id7": E_("U", "2026-12-10"), "id8": E_("M")}
got = AP.picks(rows, elig, "2026-12-16")
check(got == {"id2", "id6"}, "apply: one pick per company (SWE over data, UK over US, match over conditional, never closed/quant/US data)", str(sorted(got)))

# A link listed under two employers, or one that ends on an error page, is held and never picked (review, Dec 2026).
SOL = "https://solace.bamboohr.com/careers/840"
hrows = [row(20, "Solace", "Software Developer in Test Co-op", "Software", ["CA"], SOL),
         row(21, "KBR Wyle Services", "Image Processing Software Engineer Intern", "Software", ["US"], SOL),
         row(22, "NetApp", "Data Analyst Intern", "Data, AI & Stats", ["US"], SOL),
         row(23, "Huawei", "Intern Engineer - GPU", "Software", ["CA"], "https://huaweicanada.recruitee.com/o/gpu"),
         row(24, "Huawei Canada", "Intern Engineer", "Software", ["CA"], "https://huaweicanada.recruitee.com/o/gpu"),
         row(25, "Monzo", "Software Engineer Intern", "Software", ["UK"], "https://job-boards.greenhouse.io/monzo?error=true"),
         row(26, "ENFOS", "Software Engineer Intern", "Software", ["US"], "https://apply.workable.com/enfos-inc/?not_found=true"),
         row(27, "DRW", "Software Developer Intern", "Software", ["US"], "https://www.drw.com/500"),
         row(28, "Synopsys", "Engineer Intern", "Software", ["US"], "https://synopsys.avature.net/careers/Error"),
         row(29, "Acme", "Software Engineer Intern", "Software", ["UK"], "https://boards.greenhouse.io/acme/jobs/500"),
         row(30, "Acme", "Software Engineer Intern", "Software", ["CA"], "https://boards.greenhouse.io/acme/jobs/500"),
         row(31, "KBR Wyle Services", "Software Engineer Intern, Data", "Software", ["US"], "https://boards.greenhouse.io/kbr/jobs/7")]
held = AP.holds(hrows)
check(set(held) == {"id21", "id22", "id25", "id26", "id27", "id28"}, "apply: shared and dead-end links are held; the link's own employer, aliases and job ids like /500 are not", str(sorted(held)))
check("another employer" in held["id21"] and "error page" in held["id25"], "apply: a hold says why")
hel = {r[18]: E_("U") for r in hrows}
hp = AP.picks(hrows, hel, "2026-12-16", held)
check("id21" not in hp and "id31" in hp and "id20" in hp and "id25" not in hp, "apply: a held role is never the pick; the company's next role is", str(sorted(hp)))

rrows = [row(40, "Rho", "Software Engineer Intern", "Software", ["US"]), row(41, "Rho", "Software Developer Intern", "Software", ["US"])]
rel = {"id40": ["C", "full", "", "", "", "rights", "", 0, "", ""], "id41": E_("U")}
check(AP.picks(rrows, rel, "2026-12-16") == {"id41"}, "apply: a role needing US work rights is not preferred over the company's other roles")

us_data, us_sw = row(9, "Z", "Data Intern", "Data, AI & Stats", ["US"]), row(10, "Z", "SWE Intern", "Software", ["US"])
check(TG.in_scope(us_sw) and not TG.in_scope(us_data) and TG.in_scope(row(11, "Z", "Data Intern", "Data, AI & Stats", ["UK"])), "targets: US software only")

for t, closed in [("Sorry, this job is no longer available.", True), ("We are no longer accepting applications for this position.", True),
                  ("The position has been filled.", True), ("Some roles may close early, so apply soon.", False),
                  ("You will work on our backend systems.", False)]:
    check(bool(CP.CLOSED_TEXT.search(t)) == closed, f"closed text: {t}")
