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

d = json.loads(t("https://api.hireology.com/v2/public/careers/cumberlandinternational-ocala?page_size=100", n=10))
print({k: v for k, v in d["data"][0].items() if k != "job_description"}, {k: v for k, v in d.items() if k != "data"})
d = json.loads(t("https://jobs.workable.com/api/v1/jobs?query=accountant&location=United%20States&workplace=remote", n=10))
print({k: v for k, v in d.items() if k != "jobs"}); print({k: str(v)[:300] for k, v in d["jobs"][0].items() if k not in ("description", "requirementsSection", "benefitsSection")}); print([(j["title"], j.get("locations"), j.get("workplace")) for j in d["jobs"]])
s = t("https://www.roberthalf.com/us/en/jobs/all/remote-accounts-payable?pagenumber=2", r'data-subslot="date|pagenumber=|slot="[a-z-]*date', 500)
print(re.findall(r'<li data-subslot="(?!copy)[^>]*>.*?</li>', s, re.S)[:12])
t("https://www.governmentjobs.com/jobs?keyword=accounting&location=Lady%20Lake%2C%20FL&distance=50&page=2", r'data-job-id', 300)
t("https://www.governmentjobs.com/jobs?keyword=remote%20accountant", r'data-job-id', 600)
for p in ("https://recruiting2.ultipro.com/SPI1/JobBoard/x/JobBoardView/LoadSearchResults", "https://recruiting.ultipro.com/SPI1/JobBoard/x/JobBoardView/LoadSearchResults", "https://recruiting.paylocity.com/recruiting/jobs/All/x", "https://workforcenow.adp.com/mascsr/default/careercenter/public/events/staffing/v1/job-requisitions", "https://index.commoncrawl.org/x"):
    print(p, ok(p))
t("https://www.randstadusa.com/jobs/s-accounting-finance/florida/", r'/jobs/\d|href="/jobs/', 900)
t("https://www.randstadusa.com/jobs/q-remote-accounts-payable/", r'/jobs/\d|href="/jobs/', 900)
t("https://www.adeccousa.com/jobs/accounting/", r'job-details|/jobs/', 600)
t("https://careers.astoncarter.com/us/en/search-results?keywords=accounts%20payable", r'"jobs":\[', 1500)
t("https://www.kforce.com/find-work/search-jobs/", r'job-details|jobs/', 600)
t("https://www.higheredjobs.com/rss/", r'categoryFeed', 900)
t("https://api.schoolspring.com/api/Jobs/GetPagedJobsWithSearch?domainName=&keyword=accounting&location=Ocala,%20FL&category=&gradelevel=&jobtype=&organization=&swLat=&swLon=&neLat=&neLon=&page=1&size=25&sortDateAscending=false", n=900)
t("https://dailyremote.com/remote-accounting-jobs", r'/remote-job/', 900)
t("https://www.flexjobs.com/rss", n=200)
t("https://jobs.accaglobal.com/jobsrss/?countrycode=US", "<item", 500)
t("https://careers.journalofaccountancy.com/jobs/rss", "<item", 500)
