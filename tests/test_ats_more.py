# Readers for the hiring systems added in Dec 2026 (Oracle, Jibe, Eightfold, BambooHR, UKG, Rippling, SuccessFactors, iCIMS),
# checked against saved reply shapes, plus the widened "anything technical" title filter. Run through tests/run.py.
import crawl

for t in ["Research Scientist Intern (PhD)", "Quantitative Researcher - PhD Graduate", "AI Residency Program 2027", "Software Engineer I",
          "Postdoctoral Researcher, Machine Learning", "2027 Technology Analyst Program", "Machine Learning Fellow", "Analyst I, Data Engineering"]:
    check(crawl.wanted(t), "crawl (widened): keeps " + t)
for t in ["Member of Technical Staff (New Grad)", "PhD R&D Intern", "PhD Studentship: Causal Reinforcement Learning", "SWE Fellow",
          "Deployment Strategist, New Grad"]:
    check(crawl.wanted(t), "crawl (24 Dec): keeps " + t)
for t in ["Staff Software Engineer, University Programs", "Software Engineer II", "Senior Software Engineer I", "Marketing Fellow", "Senior Fellow, Strategy"]:
    check(not crawl.wanted(t), "crawl (widened): drops " + t)
for t, f in [("Quant Trader Intern", "Quant"), ("Quantum Computing Intern", "Software"), ("Business Analyst Intern", "Analyst"),
             ("Machine Learning Engineer Intern", "Data, AI & Stats"), ("FPGA Engineer Intern", "Hardware"), ("Software Engineer Intern", "Software")]:
    check(crawl.field(t) == f, f"crawl: field of {t}", crawl.field(t))

_real_get, _real_html, _real_pause = crawl.get, crawl.get_html, crawl.PAUSE
crawl.PAUSE = 0
REPLIES = {}


def _fake_get(url, body=None, tries=3):
    for k, v in REPLIES.items():
        if k in url:
            return v(url, body) if callable(v) else v
    return {}


crawl.get = _fake_get
crawl.get_html = lambda url, body=None, headers=None: _fake_get(url) or ""
try:
    REPLIES = {"recruitingCEJobRequisitions": lambda u, b: {"items": [{"TotalJobsCount": 2, "requisitionList": [
        {"Id": "210813440", "Title": "2027 Software Engineer Program - Summer Intern", "PostedDate": "2026-12-01",
         "PrimaryLocation": "London, United Kingdom", "PrimaryLocationCountry": "GB", "secondaryLocations": []},
        {"Id": "210813441", "Title": "Quantitative Research Summer Associate", "PostedDate": "2026-12-02",
         "PrimaryLocation": "New York, NY, United States", "PrimaryLocationCountry": "US", "secondaryLocations": [{"Name": "Toronto, ON, Canada", "CountryCode": "CA"}]}]}]}}
    rows = crawl.oracle({"company": "JPMorgan", "ats": "oracle", "board": "jpmc.fa.oraclecloud.com/CX_1001"})
    check(len(rows) == 2 and rows[0]["url"] == "https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001/job/210813440",
          "oracle: rows and links", str(rows[:1]))
    check(crawl.countries(rows[1]["locations"], rows[1]["hints"]) in (["US", "CA"], ["CA", "US"]), "oracle: countries from codes", str(rows[1]))

    REPLIES = {"/api/jobs": {"totalCount": 1, "jobs": [{"data": {"slug": "22576", "title": "Software Engineer Intern - Summer 2027",
               "full_location": "Olathe, KS, United States", "country_code": "US", "posted_date": "2026-12-03T00:00:00+0000"}}]}}
    rows = crawl.jibe({"company": "Garmin", "ats": "jibe", "board": "careers.garmin.com"})
    check(len(rows) == 1 and rows[0]["url"] == "https://careers.garmin.com/jobs/22576?lang=en-us" and rows[0]["posted"] == "2026-12-03", "jibe: rows", str(rows))

    REPLIES = {"/api/apply/v2/jobs": {"count": 1, "positions": [{"id": 446722706002, "name": "Machine Learning Engineering Intern",
               "locations": ["San Diego, California, United States"], "t_create": 1765000000, "canonicalPositionUrl": "https://careers.qualcomm.com/careers/job/446722706002"}]}}
    rows = crawl.eightfold({"company": "Qualcomm", "ats": "eightfold", "board": "qualcomm.eightfold.ai"})
    check(len(rows) == 1 and rows[0]["url"].endswith("/446722706002") and rows[0]["posted"].startswith("2025"), "eightfold: rows", str(rows))

    REPLIES = {"bamboohr.com/careers/list": {"result": [{"id": "681", "jobOpeningName": "Data Analyst Co-op",
               "atsLocation": {"city": "Toronto", "province": "Ontario", "country": "Canada"}}]}}
    rows = crawl.bamboohr({"company": "Kawartha", "ats": "bamboohr", "board": "kawartha"})
    check(rows[0]["url"] == "https://kawartha.bamboohr.com/careers/681" and crawl.countries(rows[0]["locations"], rows[0]["hints"]) == ["CA"], "bamboohr: rows", str(rows))

    REPLIES = {"LoadSearchResults": {"totalCount": 1, "opportunities": [{"Id": "abc-1", "Title": "Engineering Intern", "PostedDate": "2026-12-04T10:00:00Z",
               "Locations": [{"Address": {"City": "Spokane", "State": {"Code": "WA"}, "Country": {"Code": "USA"}}}]}]}}
    rows = crawl.ukg({"company": "Avista", "ats": "ukg", "board": "recruiting2.ultipro.com/DEN1011DCEC/2615a3dd"})
    check(rows and rows[0]["url"] == "https://recruiting2.ultipro.com/DEN1011DCEC/JobBoard/2615a3dd/OpportunityDetail?opportunityId=abc-1"
          and crawl.countries(rows[0]["locations"], rows[0]["hints"]) == ["US"], "ukg: rows", str(rows))

    REPLIES = {"api.rippling.com": [{"uuid": "u1", "name": "Robotics Software Intern", "url": "https://ats.rippling.com/4ag/jobs/u1", "workLocation": {"label": "Ottawa, ON, Canada"}}]}
    rows = crawl.rippling({"company": "4AG Robotics", "ats": "rippling", "board": "4ag"})
    check(rows and rows[0]["url"] == "https://ats.rippling.com/4ag/jobs/u1", "rippling: rows", str(rows))

    SF = ('<table><tr class="data-row"><td><span><a href="/job/Salt-Lake-City-Associate-Software-Engineer-UT-84116/1458805500/" class="jobTitle-link">'
          'Associate, Software Engineer</a></span></td><td><span class="jobLocation">Salt Lake City, UT, US, 84116</span></td>'
          '<td><span class="jobDate">Dec 1, 2026</span></td></tr></table>')
    REPLIES = {"/search/?q=": SF}
    rows = crawl.successfactors({"company": "L3Harris", "ats": "successfactors", "board": "jobs.l3harris.com"})
    check(len(rows) == 1 and rows[0]["title"] == "Associate, Software Engineer" and rows[0]["posted"] == "2026-12-01"
          and rows[0]["url"] == "https://jobs.l3harris.com/job/Salt-Lake-City-Associate-Software-Engineer-UT-84116/1458805500/", "successfactors: rows", str(rows))

    REPLIES = {"/search/?q=": '<tr class="data-row"><td><a class="jobTitle-link" href="/job/Toronto-Student-Intern-ON/1460691233/">Student Intern, Engineering</a>'
                              '<span class="jobLocation">Toronto, ON, CA</span></td></tr></table>'}
    rows = crawl.successfactors({"company": "Celestica", "ats": "successfactors", "board": "careers.celestica.com"})
    check(len(rows) == 1 and rows[0]["title"] == "Student Intern, Engineering", "successfactors: class before href", str(rows))

    REPLIES = {"job-board/Flock%20Safety?": {"jobs": [{"title": "Software Engineer Intern", "location": "Atlanta, GA", "jobUrl": "https://jobs.ashbyhq.com/Flock%20Safety/1"}]}}
    check(len(crawl.ashby({"company": "Flock Safety", "ats": "ashby", "board": "Flock Safety"})) == 1, "ashby: a board name with a space")

    # each site sets its own page size, some add a section to the link, and a role can be linked twice (desktop and phone)
    _row = lambda n, pre="": (f'<tr><td><a href="{pre}/job/Leeds-Data-Intern/{n}/" class="jobTitle-link x">Data Intern {n}</a><span class="jobTitle visible-phone">'
                              f'<a class="jobTitle-link" href="{pre}/job/Leeds-Data-Intern/{n}/">Data Intern {n}</a></span><span class="jobLocation visible-phone">Leeds, GB</span></td></tr>')
    REPLIES = {"startrow=20": _row(2000001, "/Canada"), "/search/?q=": '<a href="?q=graduate&amp;startrow=20">2</a>' + "".join(_row(1000000 + n) for n in range(20))}
    rows = crawl.successfactors({"company": "Mott MacDonald", "ats": "successfactors", "board": "apply.mottmac.com"})
    check(len(rows) == 21 and rows[20]["url"] == "https://apply.mottmac.com/Canada/job/Leeds-Data-Intern/2000001/" and all(r["locations"] == ["Leeds, GB"] for r in rows),
          "successfactors: page size, section and double links", str(len(rows)) + str(rows[-1:]))

    _sf = {"company": "Acme", "ats": "successfactors", "board": "jobs.acme.com"}
    REPLIES = {"/search/?q=": "<title>Search</title><p>There are currently no open positions matching your search.</p>"}
    check(crawl.successfactors(_sf) == [], "successfactors: a search with no results is not an error")
    REPLIES = {"/search/?q=": "<html><title>Just a moment</title></html>"}
    try:
        crawl.successfactors(_sf)
        check(False, "successfactors: a page with no job list is reported")
    except ValueError as e:
        check("Just a moment" in str(e), "successfactors: a page with no job list is reported", str(e))

    # the page of a newer site fills its list in by script, from JSON
    REPLIES = {"/search/?q=": "<title>Intern - Bombardier Jobs</title>", "/services/recruiting/v1/jobs": {"totalJobs": 1, "jobSearchResult": [
        {"response": {"id": 7001, "unifiedStandardTitle": "Software Intern", "unifiedUrlTitle": "Software-Intern", "jobLocationShort": ["Montreal, Quebec, CA <br/>"]}}]}}
    rows = crawl.successfactors(dict(_sf, board="jobs.bombardier.com"))
    check(len(rows) == 1 and rows[0]["url"] == "https://jobs.bombardier.com/job/Software-Intern/7001-en_US" and rows[0]["locations"] == ["Montreal, Quebec, CA"],
          "successfactors: a list filled in by script", str(rows))
    # no place beside the title: the link names the town; "Requisition ID" is not Idaho
    REPLIES = {"/search/?q=": '<a href="/job/New-York-HSBC-Data-Internship-NY-10001/1378904457/">HSBC Data Internship</a><span>Requisition ID</span>'}
    rows = crawl.successfactors(_sf)
    check(rows[0]["locations"] == ["New York"], "successfactors: the town from the link", str(rows))

    # small systems whose list is one page or one file
    REPLIES = {"techinsights.applytojob.com/apply": '<li><h4><a href="https://techinsights.applytojob.com/apply/bhcd7JN3Lw/Junior-Data-Analyst-Coop"> Junior Data Analyst Co-op </a></h4><ul><li>Ottawa, ON, Canada</li><li>Co-op Student</li></ul></li>'
                                                    '<li><h4><a href="https://techinsights.applytojob.com/apply/RO1h57R7Tw/Data-Analyst">Data Analyst</a></h4><ul><li>Remote</li></ul></li><a href="https://techinsights.applytojob.com/apply">All</a>'}
    rows = crawl.jazzhr({"company": "TechInsights", "ats": "jazzhr", "board": "techinsights"})
    check([(r["title"], r["locations"]) for r in rows] == [("Junior Data Analyst Co-op", ["Ottawa, ON, Canada"]), ("Data Analyst", ["Remote"])], "jazzhr: rows", str(rows))
    REPLIES = {"hadean.teamtailor.com/jobs": '<li><a href="https://hadean.teamtailor.com/jobs/8660838-software-engineer-intern"><span>Software Engineer Intern (2027 Start) - London</span></a><div><span>London</span><span>&middot;</span><span>Hybrid</span></div></li>'}
    rows = crawl.teamtailor({"company": "Hadean", "ats": "teamtailor", "board": "hadean"})
    check(len(rows) == 1 and rows[0]["locations"] == ["London"] and rows[0]["title"].startswith("Software"), "teamtailor: rows", str(rows))
    REPLIES = {"search?q=intern": '<td><a href="/mta/job/opRWAfww">Data Analysis Intern</a></td><td>\n  New York,\n  NY\n</td>', "mta/jobs": '<td><a href="/mta/job/oOvWAfwz">IT Trainee</a></td><td>Brooklyn, NY</td>'}
    rows = crawl.jobvite({"company": "MTA", "ats": "jobvite", "board": "mta"})
    check([r["url"][-8:] for r in rows] == ["oOvWAfwz", "opRWAfww"] and rows[1]["locations"] == ["New York, NY"], "jobvite: main page and searches", str(rows))
    REPLIES = {"beli.breezy.hr/json": [{"id": "7f", "name": "Data Science Intern - Summer 2027", "url": "https://beli.breezy.hr/p/7f-data-science-intern", "published_date": "2026-11-10T01:00:00Z",
               "location": {"country": {"id": "US", "name": "United States"}, "city": "New York", "name": "New York, NY"}, "locations": [{"name": "New York, NY"}]}]}
    rows = crawl.breezy({"company": "Beli", "ats": "breezy", "board": "beli"})
    check(rows[0]["locations"] == ["New York, NY"] and rows[0]["posted"] == "2026-11-10" and crawl.countries(rows[0]["locations"], rows[0]["hints"]) == ["US"], "breezy: rows", str(rows))
    REPLIES = {"gentrack.pinpointhq.com/postings.json": {"data": [{"id": "1", "title": "Graduate Data Scientist", "url": "https://gentrack.pinpointhq.com/en/postings/4003", "location": {"city": "London", "province": "England", "name": "London"}}]}}
    rows = crawl.pinpoint({"company": "Gentrack", "ats": "pinpoint", "board": "gentrack"})
    check(rows[0]["locations"] == ["London, England"] and crawl.countries(rows[0]["locations"]) == ["UK"], "pinpoint: rows", str(rows))

    IC = ('<div class="row"><a href="https://careers-gdms.icims.com/jobs/90612/software-engineer-intern/job?in_iframe=1" class="iCIMS_Anchor" title="90612 - Software Engineer Intern">'
          '<h3>Software Engineer Intern</h3></a><div class="col-xs-6 header left"><span>US-AZ-Scottsdale</span></div></div>')
    REPLIES = {"/jobs/search": IC}
    rows = crawl.icims({"company": "General Dynamics Mission Systems", "ats": "icims", "board": "careers-gdms.icims.com"})
    check(len(rows) == 1 and rows[0]["title"] == "Software Engineer Intern" and crawl.countries(rows[0]["locations"], rows[0]["hints"]) == ["US"],
          "icims: rows", str(rows))

    # Avature: a brand beside the place, a second link per role, and a next page (Tesco's and Deloitte's layout)
    _av = {"company": "Tesco", "ats": "avature", "board": "careers.tesco.com/en_GB/careers"}
    _p1 = ('<a href="/en_GB/careers/SearchJobs/intern/?jobRecordsPerPage=2&amp;jobOffset=2">Next &gt;&gt;</a>'
           '<article><h3><a href="https://careers.tesco.com/en_GB/careers/JobDetail/Software-Engineer-Intern/209108?businessTitle=x">Software Engineer Intern</a></h3>'
           '<div>Tesco UK &#8226; Welwyn Garden City &#8226; Posted 09-Dec-2026</div><a href="https://careers.tesco.com/en_GB/careers/JobDetail/Software-Engineer-Intern/209108">Read more</a></article>'
           '<article><h3><a href="/en_GB/careers/JobDetail/Data-Intern/209109">Data Intern</a></h3><div>Tesco UK</div><span>Bengaluru, India</span></article>')
    _p2 = '<article><a href="/en_GB/careers/JobDetail/209110"><b>Cyber Security Placement</b></a><span>London, UK</span></article>'
    REPLIES = {"jobOffset=2": _p2, "/SearchJobs/intern/": _p1, "/SearchJobs/": "<title>Search</title><form action='/en_GB/careers/SearchJobs/'></form><p>0 results</p>"}
    rows = crawl.avature(_av)
    check([r["title"] for r in rows] == ["Software Engineer Intern", "Data Intern", "Cyber Security Placement"], "avature: titles over two pages", str(rows))
    check(rows[0]["url"] == "https://careers.tesco.com/en_GB/careers/JobDetail/Software-Engineer-Intern/209108" and rows[0]["posted"] == "2026-12-09"
          and rows[0]["locations"] == ["Welwyn Garden City"], "avature: link, date and place", str(rows[0]))
    check(crawl.countries(rows[1]["locations"]) == [] and crawl.countries(rows[2]["locations"]) == ["UK"], "avature: the brand is not the place", str(rows[1:]))
    # Synopsys and Booz Allen name no place in the list, so the posting is read
    REPLIES = {"JobDetail?jobId=134878": "<dl><dt>Remote Work:</dt><dd>Hybrid</dd><dt>Location:</dt><dd>McLean,VA,US</dd></dl>",
               "/SearchJobs/": '<a href="https://careers.boozallen.com/careers/JobDetail?jobId=134878">Software Engineer Intern</a><p>Ref #R0255712</p>'}
    rows = crawl.avature({"company": "Booz Allen Hamilton", "ats": "avature", "board": "careers.boozallen.com/careers"})
    check(len(rows) == 1 and rows[0]["url"].endswith("JobDetail?jobId=134878") and rows[0]["locations"] == [], "avature: a list with no places", str(rows))
    crawl.detail(rows[0])
    check(crawl.countries(rows[0]["locations"]) == ["US"], "avature: the posting names the place", str(rows[0]))
    REPLIES = {"/SearchJobs/": "<title>Search</title><form action='/careers/SearchJobs/'></form><p>0 results</p>"}
    check(crawl.avature(_av) == [], "avature: a search with no results is not an error")
    REPLIES = {"careers.tesco.com": "<html><title>Just a moment</title></html>"}
    try:
        crawl.avature(_av)
        check(False, "avature: a page with no job list is reported")
    except ValueError as e:
        check("Just a moment" in str(e), "avature: a page with no job list is reported", str(e))
finally:
    crawl.get, crawl.get_html, crawl.PAUSE = _real_get, _real_html, _real_pause
