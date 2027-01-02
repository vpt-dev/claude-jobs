"""Temporary: which extra pages can be read for the Mum tab, and what accounting titles they show. Reads only."""
import sys,re,os,concurrent.futures as cf
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)));sys.path[:0]=[ROOT,os.path.join(ROOT,'mum')]
import collect as C, rules
U='''https://www.expresspros.com/us-florida-orlando/job-seekers/job-openings
https://www.expresspros.com/us-florida-clermont/job-seekers/job-openings
https://www.expresspros.com/us-florida-lake-mary/job-seekers/job-openings
https://www.expresspros.com/us-florida-gainesville/job-seekers/job-openings
https://www.spherion.com/jobs/florida/orlando/
https://www.spherion.com/jobs/florida/sanford/
https://www.spherion.com/jobs/florida/lake-mary/
https://www.spherion.com/jobs/florida/gainesville/
https://www.ihireaccounting.com/t-accounts-payable-s-florida-c-orlando-jobs.html
https://www.ihireaccounting.com/t-accountant-s-florida-c-orlando-jobs.html
https://www.careersingovernment.com/jobs/search?keywords=accounting&location=Orlando%2C+FL
https://www.orlandojobs.com/
https://www.orlandojobs.com/jobs/?keywords=accounting
https://www.orlandojobs.com/jobs/category/accounting
https://jobs.orlandosentinel.com/
https://www.roberthalf.com/us/en/jobs/orlando-fl/accounting
https://www.roberthalf.com/us/en/jobs/orlando-fl/all
https://www.roberthalf.com/us/en/jobs/gainesville-fl/all
https://www.randstadusa.com/jobs/q-accounting/florida/orlando/
https://www.financialjobbank.com/jobs/search?q=accountant&l=Orlando%2C+FL
https://www.financialjobbank.com/jobs/search?q=accounts+payable&l=Orlando%2C+FL
https://jobot.com/find/accounting-jobs-in-orlando-fl
https://jobot.com/find/orlando-accounting-jobs
https://www.hospitalityonline.com/jobs-in-orlando-fl
https://www.hospitalityonline.com/jobs?location=Orlando%2C+FL&q=accounting
https://www.appleone.com/Career_Seeker/Job-Search.aspx
https://www.ajilon.com/jobs/
https://www.lhh.com/us/en/job-search/
https://www.kforce.com/find-work/search-jobs/#/?l=%5B%22FL%22%5D
https://www.ultimatestaffing.com/jobs/
https://addisongroup.com/jobs/
https://jobs.beaconhillstaffing.com/job-search/
https://www.frontlinesourcegroup.com/jobs/
https://www.astoncarter.com/en/jobs
https://www.careerbuilder.com/jobs-accounting-clerk-in-orlando,fl
https://www.monster.com/jobs/q-accounting-specialist-jobs-l-maitland-fl
https://www.simplyhired.com/search?q=accounts+payable&l=orlando%2C+fl
https://builtin.com/jobs/remote/finance/accounting
https://builtin.com/jobs/remote?search=accountant
https://dailyremote.com/remote-accounting-jobs
https://dailyremote.com/remote-jobs?search=accounts+payable
https://justremote.co/remote-accounting-jobs
https://nodesk.co/remote-jobs/accounting/
https://jobgether.com/remote-jobs/accounting
https://www.idealist.org/en/jobs?q=accountant
https://www.workingnomads.com/remote-accounting-jobs
https://remoterocketship.com/country/united-states/jobs/accountant
https://www.remoterocketship.com/country/united-states/jobs/accounts-payable-specialist
https://www.realworkfromanywhere.com/remote-finance-jobs
https://careers.orlandohealth.com/search/jobs?q=accounting
https://careers.westgateresorts.com/
https://jobs.rollins.edu/
https://valenciacollege.peopleadmin.com/postings/search?query=accounting
https://www.governmentjobs.com/careers/orlando
https://www.governmentjobs.com/careers/seminolecountyfl
https://www.governmentjobs.com/careers/lakecountyfl
https://www.governmentjobs.com/careers/ocfl
https://www.governmentjobs.com/careers/osceola
https://www.ouc.com/careers
https://www.ziprecruiter.com/Jobs/Accounts-Payable/-in-Orlando,FL
https://www.snagajob.com/search?q=accounting&w=orlando,+fl
https://www.theladders.com/jobs/searchresults-jobs?keywords=accountant&location=Orlando
https://www.talent.com/jobs?k=accounts+payable&l=Orlando%2C+FL
https://jooble.org/jobs-accounts-payable/Orlando%2C-FL
https://www.learn4good.com/jobs/orlando/florida/accounting/
https://www.postjobfree.com/jobs?q=accounts+payable&l=orlando%2C+fl
https://www.jobs2careers.com/results.php?q=accounts+payable&l=orlando
https://www.nexxt.com/jobs/search?q=accounting&l=orlando%2C+fl
https://www.lensa.com/jobs/orlando-fl/accountant
https://www.adzuna.com/search?q=accounts%20payable&w=orlando%2C%20fl
https://www.careerjet.com/jobs?s=accounts+payable&l=Orlando%2C+FL
https://www.ladders.com/
https://orlando.craigslist.org/search/acc
https://ocala.craigslist.org/search/acc
https://gainesville.craigslist.org/search/acc'''.split()
def one(u):
    try:
        if not C.allowed(u):return u,'robots says no',[]
        h=C.page(u)
        r=C.listing(h,u,'.')
        g=[x for x in r if rules.kind(x['title'])]
        return u,f'{len(h)//1000}k, {len(r)} links, {len(g)} accounting',[(x['title'][:45],x['company'][:25],x['places'],x['url'][:110]) for x in g[:3]]
    except Exception as e:return u,type(e).__name__+' '+str(e)[:70],[]
with cf.ThreadPoolExecutor(20) as ex:
    for u,s,g in ex.map(one,U):
        print(u,'|',s,flush=True)
        for x in g:print('     ',x)
from jobspy import scrape_jobs
for site in('glassdoor','google','zip_recruiter'):
    try:
        d=scrape_jobs(site_name=[site],search_term='accounts payable',google_search_term='accounts payable jobs near Orlando, FL',location='Orlando, FL',distance=25,results_wanted=30,country_indeed='usa')
        print('jobspy',site,len(d))
    except Exception as e:print('jobspy',site,repr(e)[:150])
