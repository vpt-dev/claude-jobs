"""Temporary: look closer at a few pages. Reads only."""
import sys,re,os
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)));sys.path[:0]=[ROOT,os.path.join(ROOT,'mum')]
import collect as C, rules, crawl
def show(u,n=30,link='.',raw=0):
    try:
        if not C.allowed(u):print('ROBOTS',u);return
        h=C.page(u)
    except Exception as e:print('ERR',u,repr(e)[:90]);return
    r=C.listing(h,u,link);g=[x for x in r if rules.kind(x['title'])]
    print('##',u,len(h),len(r),len(g))
    for x in (g or r)[:n]:print('  ',x['title'][:50],'|',x['company'][:30],'|',x['places'],'|',x['posted'],x['pay'],x['remote'],'|',x['url'][:150])
    if raw:
        i=h.find('ccount');print('RAW',re.sub(r'\s+',' ',h[max(0,i-400):i+raw]))
show('https://www.orlandojobs.com/jobs/?keywords=accounting',25,raw=900)
for t in ('accounts-payable','accounts-receivable','accountant','bookkeeper','accounting-clerk','billing'):
    show(f'https://www.ihireaccounting.com/t-{t}-s-florida-c-orlando-jobs.html',6)
show('https://www.ihireaccounting.com/t-accountant-s-florida-c-ocala-jobs.html',6);show('https://www.ihireaccounting.com/jobs/remote',6);show('https://www.ihireaccounting.com/search?k=accountant&loc=remote',4)
show('https://www.ihireaccounting.com/t-accountant-s-florida-c-orlando-jobs-2.html',3)
show('https://dailyremote.com/remote-jobs?search=accounts+payable',12);show('https://dailyremote.com/remote-jobs?search=accounts+payable&page=2',4)
show('https://builtin.com/jobs/remote/finance/accounting',8);show('https://builtin.com/jobs/remote/finance/accounting?page=2',4)
show('https://jobs.beaconhillstaffing.com/job-search/',5);show('https://www.workingnomads.com/remote-accounting-jobs',5)
for a in('orlando','seminolecountyfl','osceola','lakecountyfl','ocfl','cityofclermont','winterpark','cityofsanfordfl','cityofapopka','cityofocoee','wintergarden','altamonte','cityofgainesville','alachua','hernandocounty','citruscounty','lakemary','cityofkissimmee'):
    try:
        h=crawl.get_html(f'https://www.governmentjobs.com/careers/home/index?agency={a}&sort=PostingDate&isDescendingSort=true&page=1',headers={'X-Requested-With':'XMLHttpRequest'})
        g=C.gov_page(h,(a,'x'));print('GOV',a,len(g),[x['title'][:30] for x in g[:2]])
    except Exception as e:print('GOV',a,repr(e)[:60])
for c in('orlando','clermont','sanford','gainesville'):show(f'https://www.expresspros.com/us-florida-{c}/job-seekers/job-openings',3,'job-detail')
show('https://www.governmentjobs.com/jobs?keyword=accounting&location=Orlando%2C+FL&distance=25',3)
