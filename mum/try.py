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

s = t("https://www.randstadusa.com/jobs/q-remote-accounts-payable/", n=10)
m = re.findall(r'\{"application_id":.*?"reference_number":"[^"]*"\}', s); print(len(m)); print(m[0][:3500] if m else ""); print(re.findall(r'href="([^"]*page-\d[^"]*)"', s)[:4])
s = t("https://www.higheredjobs.com/rss/", n=10)
print([x for x in re.findall(r'<div class="field">\s*([^<]+?)\s*<a href="(/rss/[^"]+)"', s) if re.search("account|financ|business|remote|florida|bursar|payroll", x[0], re.I)])
for h, p in (("https://x.bamboohr.com", "/careers/list"), ("https://apply.workable.com", "/api/v3/accounts/x/jobs"), ("https://www.workable.com", "/api/accounts/x"), ("https://ats.rippling.com", "/x/jobs"), ("https://api.rippling.com", "/platform/api/ats/v1/board/x/jobs"), ("https://hr.applytojob.com", "/apply"), ("https://api.smartrecruiters.com", "/v1/companies/x/postings"), ("https://jobs.jobvite.com", "/x/jobs"), ("https://seco.breezy.hr", "/json"), ("https://nvidia.wd5.myworkdayjobs.com", "/wday/cxs/x"), ("https://eexs.fa.us2.oraclecloud.com", "/hcmRestApi/resources/latest/recruitingCEJobRequisitions"), ("https://jobs.myflorida.com", "/search/")):
    print(h + p, ok(h + p))
print(R["https://x.bamboohr.com"], crawl._text("https://recruiting2.ultipro.com/robots.txt")[:300])
print(crawl._text("https://secure7.saashr.com/robots.txt")[:300])
