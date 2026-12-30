"""Temporary: print what a few public job feeds answer, asked as ourselves and only where robots.txt allows it."""
import json, os, re, sys, time, urllib.parse as u, urllib.robotparser as rp
sys.path[:0] = [os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
import crawl
import socket; socket.setdefaulttimeout(25)
R = {}
def ok(url):
    h = "https://" + u.urlparse(url).netloc
    if h not in R:
        R[h] = p = rp.RobotFileParser()
        try: p.parse(crawl._text(h + "/robots.txt").splitlines())
        except Exception as e:
            print("  robots:", type(e).__name__, str(e)[:60]); p.parse([])
    return R[h].can_fetch(crawl.UA, url)
def t(url, find=None, n=700, body=None):
    print("\n##", url[:170])
    if not ok(url): print("  robots.txt says no"); return ""
    try: s = crawl._text(url, body)
    except Exception as e: print("  ", type(e).__name__, str(e)[:100]); return ""
    i = 0
    if find:
        m = re.search(find, s); i = max(0, m.start() - 100) if m else 0
        print("  found", len(re.findall(find, s)))
    print("  len", len(s), "|", re.sub(r"\s+", " ", s[i:i + n])); time.sleep(1); return s
muse = "https://www.themuse.com/api/public/jobs?"
t(muse + "page=1", n=300); t(muse + u.urlencode({"location": "Flexible / Remote", "page": 1}), n=1500)
t(muse + u.urlencode({"category": "Accounting and Finance", "page": 1}), n=200); t(muse + "page=0&category=Accounting", n=200)
t("https://jobs.workable.com/api/v1/jobs?query=accounts%20payable&location=United%20States&workplace=remote", n=2500)
t("https://www.roberthalf.com/us/en/jobs/florida/all", r"/us/en/job/", 1800)
t("https://www.roberthalf.com/us/en/jobs/all/remote-accounts-payable", r"/us/en/job/", 1800)
t("https://careers.insidehighered.com/jobsrss/?keywords=accountant&countrycode=US", "<item", 1500)
t("https://www.realworkfromanywhere.com/rss.xml", "<item", 900)
t("https://nodesk.co/remote-jobs/index.xml", "<item", 900)
t("https://jobspresso.co/?feed=job_feed", "<item", 1500)
t("https://c.lakecountyfl.gov/offices/human_resources_and_risk_management/employment/employment_opportunities.aspx", r"Job_Details", 700)
t("https://www.governmentjobs.com/jobs?keyword=accounting&location=Lady%20Lake%2C%20FL&distance=50", r'href="/jobs/', 1500)
t("https://sunhospitality.isolvedhire.com/jobs/", r"domain_id", 400)
s = t("https://mavistire.applicantpro.com/jobs/", r"domain_id", 400)
m = re.search(r'domain_id\W+(\d+)', s)
if m: t(f"https://mavistire.applicantpro.com/core/jobs/{m.group(1)}?getParams=%7B%7D", n=1800)
t("https://secure7.saashr.com/ta/rest/ui/recruitment/companies/%7C6215012/job-requisitions?offset=1&size=50&sort=desc&ein_id=&lang=en-US", n=1500)
t("https://api.hireology.com/v2/public/careers/cumberlandinternational-ocala?page_size=100", n=1800)
t("https://careers.hireology.com/cumberlandinternational-ocala", n=500)
t("https://recruitingbypaycor.com/career/JobIntroduction.action?id=8a7887aca0abfca001a0b5b6b2c81291", "clientId", 500)
t("https://columbushm.rec.pro.ukg.net/COL1509COHM/JobBoard/2e3f1168-3c11-4999-b324-1e33a26ac02d/JobBoardView/LoadSearchResults", n=500, body={"opportunitySearch": {"Top": 5, "Skip": 0, "QueryString": "", "Filters": [], "OrderBy": []}})
