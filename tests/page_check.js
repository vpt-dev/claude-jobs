// Runs the page's own script against a built site, without a browser, and checks what it draws.
// Usage: node tests/page_check.js site_dir [--tracked '{"id":{...}}']
const fs = require('fs'), path = require('path'), vm = require('vm');
const dir = process.argv[2] || 'site';
const html = fs.readFileSync(path.join(dir, 'index.html'), 'utf8');
const inline = html.split('<script>').pop().split('</script>')[0];
const els = {}, handlers = {};
function el(id) {
  if (els[id]) return els[id];
  const o = {id, innerHTML: '', textContent: '', hidden: false, checked: true, value: '', open: false, dataset: {}, style: {}, href: '',
    classList: {toggle() {}, add() {}, remove() {}},
    addEventListener(type, fn) { (handlers[id + ':' + type] = handlers[id + ':' + type] || []).push(fn); },
    setAttribute() {}, removeAttribute() {}, scrollIntoView() {}, closest() { return null; }, querySelectorAll() { return []; }, focus() {}};
  return (els[id] = o);
}
const store = {};
const ctx = {
  window: {}, console, setTimeout: () => 0, clearTimeout() {}, setInterval: () => 0, URL, Date, Math, JSON, Intl, Promise,
  localStorage: {getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: k => { delete store[k]; }},
  document: {getElementById: el, querySelectorAll: () => [], addEventListener() {}, hidden: false, activeElement: null},
  location: {hash: process.env.HASH || '#board', reload() {}}, addEventListener() {}, innerWidth: 1200, navigator: {},
  fetch: () => Promise.reject(new Error('offline')),
};
ctx.window = ctx; ctx.window.matchMedia = () => ({matches: true});
if (process.env.TRACKED) store['ecj-tracker-v1'] = process.env.TRACKED;
vm.createContext(ctx);
for (const f of ['data.js', 'elig.js']) vm.runInContext(fs.readFileSync(path.join(dir, f), 'utf8'), ctx, {filename: f});
/* Applications to test "my status" with, made from the data itself: one on a listed role (by id), one whose role has left
   the board but whose company still has roles, and one the sheet holds without a board id (matched by its link). */
/* The 30-minute refresh stamps data.js with its build time and each new role with the time it was first seen (column 25).
   A copy from before that has neither, so the check gives it a build time and stamps two roles: one found ten minutes ago,
   one three hours ago. */
if (typeof ctx.BUILT !== 'string') ctx.BUILT = new Date().toISOString();
const stamp = ms => new Date(Date.now() - ms).toISOString().slice(0, 16) + 'Z';
const rNew = (ctx.JOBS || [])[40], rOld = (ctx.JOBS || [])[41];
if (rNew && rOld) { rNew[25] = stamp(10 * 60e3); rOld[25] = stamp(3 * 3600e3); }
const J = (ctx.JOBS || []).filter(r => !['Hardware', 'Product', 'Other'].includes(r[5])), perCo = new Map(); // roles in these fields may not be listed, so they cannot carry a test status
J.forEach(r => perCo.set(r[0], (perCo.get(r[0]) || 0) + 1));
const key = n => String(n).toLowerCase().replace(/[^a-z0-9]/g, '');
const pick = (ok) => J.find(r => perCo.get(r[0]) >= 3 && key(r[0]).length > 3 && /^https?:/.test(r[6]) && ok(r));
const rId = pick(() => true), rCo = pick(r => key(r[0]) !== key(rId[0])), rLink = pick(r => key(r[0]) !== key(rId[0]) && key(r[0]) !== key(rCo[0]));
if (!process.env.TRACKED && !process.env.NO_APPS && rId && rCo && rLink) {
  store['ecj-tracker-v1'] = JSON.stringify({apps: {
    [rId[18]]: {s: 'Online test', c: rId[0], t: rId[1], ty: rId[4], l: '', u: rId[6], up: '2026-12-10'},
    'gone00000001': {s: 'Applied', c: rCo[0], t: 'A role that has since closed', ty: 'Internship', l: '', u: 'https://example.invalid/closed-role', up: '2026-12-01'}}});
  store['ecj-extra-v1'] = JSON.stringify([{c: rLink[0], t: rLink[1], ty: rLink[4], l: '', s: 'Rejected', ad: '', up: '1 Dec 2026', u: rLink[6] + '/apply',
    n: '2026-12-01 Gmail: 2026-11-30 rejection email\n\n[Rejection email] 2026-11-29 | From: Careers Team <jobs@example.invalid> | Subject: Your application | an update\nThank you <b>for</b> applying.\n\nUnfortunately we will not move forward.'}]);
}
vm.runInContext(inline + '\n;globalThis.__t = {D, ALL, stampOf, ageLabel, asDay, statusDay, CITY, cityParts, cityLabel, N_REMOTE, calDays, paintCal, calTip, splitNote, rejDay, paintRole, linkKey, BUILT, C, EL, store, filtered, st, render, paintTracker, rehome, BYID, up, paintUpdates, route, myStatus, mineIndex, AGES, HAS_HOUR, FX, sankey, bucketOf};', ctx, {filename: 'index.html'});
const t = ctx.__t, fails = [];
const check = (ok, label, detail) => { if (!ok) fails.push(label + (detail ? ' -> ' + detail : '')); };
const broken = h => (h.match(/[\s\S]{0,120}(undefined|NaN|\[object)[\s\S]{0,60}/) || [''])[0];
check(t.D.length > 5000, 'dataset loaded');
// Only brain-based roles are listed: hardware, product management and non-technical roles are left off the page. The data still
// carries them, and a software, data, analysis or research role misfiled under one of those is kept.
const hwAll = t.ALL.filter(r => !t.D.includes(r)), offCats = {};
hwAll.forEach(r => { offCats[r[5]] = (offCats[r[5]] || 0) + 1; });
console.log(`left off the page: ${hwAll.length} of ${t.ALL.length} | ${JSON.stringify(offCats)}`);
check(t.D.every(r => r[5] !== 'Hardware' && r[5] !== 'Product') && !/data-v="(Hardware|Product)"/.test(els['f-cat'].innerHTML), 'no hardware or product role, and no filter for them, on the Board');
check(hwAll.every(r => ['Hardware', 'Product', 'Other'].includes(r[5])) && hwAll.length < t.ALL.length * 0.3, 'only hardware, product and non-technical roles are left off', JSON.stringify(offCats));
check(!hwAll.some(r => /\bsoftware engineer/i.test(r[1])), 'a software engineer role filed under another field stays listed', (hwAll.find(r => /\bsoftware engineer/i.test(r[1])) || [])[1]);
check(!hwAll.some(r => /\b(data scientist|research scientist|quantitative)\b/i.test(r[1])), 'data, research and quant roles filed under another field stay listed', (hwAll.find(r => /\b(data scientist|research scientist|quantitative)\b/i.test(r[1])) || [])[1]);
check(t.D.filter(r => r[5] === 'Other').length < t.D.length * 0.03, 'few roles are left under Other', String(t.D.filter(r => r[5] === 'Other').length));
check(hwAll.every(r => t.BYID.has(r[18])), 'a tracked role that is not listed is still known to the Tracker');
check(t.D.every(r => r.length >= 24), 'every row has the new columns');
t.render();
check(els['list'].innerHTML.length > 1000 && !/undefined|NaN|\[object/.test(els['list'].innerHTML), 'no broken values on the Board', broken(els['list'].innerHTML));
check(/roles$/.test(els['count'].textContent), 'Board count is drawn', els['count'].textContent);
check(/^[\d,]+ roles$/.test(els['count'].textContent), 'Board count is a plain number of roles', els['count'].textContent);
// "Show more" once showed "Show -479 more" under a one-role list: its class set display, which undid the hidden attribute.
check(/\[hidden\]\{display:none !important\}/.test(html), 'hidden parts of the page stay hidden whatever their class');
t.st.q = t.D[0][0].toLowerCase() + ' ' + t.D[0][1].toLowerCase(); t.render(); const few = t.filtered().length;
check(few >= 1 && few < 60 && els['more'].hidden && !/-\d/.test(els['more'].textContent) && (few !== 1 || els['count'].textContent === '1 role'), 'a short list hides "Show more" and never shows a negative number', els['more'].textContent + ' | ' + els['count'].textContent);
t.st.q = ''; t.render();
check(!/id="stats"|id="saved"|id="sort"|id="bar"|id="visa"|id="deg"/.test(html), 'the number tiles, saved searches and extra filters are gone');
check((els['list'].innerHTML.match(/<a class="ti" href="https?:/g) || []).length >= 50, 'every listing drawn carries its link');
// the basic filters
const total = t.D.length, order = t.filtered();
check(order.length === total, 'no filter set shows every role');
check(order.slice(0, 300).every((r, i) => i === 0 || (order[i - 1][7] || order[i - 1][19] || '') >= (r[7] || r[19] || '')), 'newest first');
t.st.country = ['UK']; const uk = t.filtered().length; check(uk > 0 && uk < total, 'country filter', String(uk)); t.st.country = [];
t.st.type = ['Internship']; const it = t.filtered().length; check(it > 0 && it < total, 'role type filter', String(it)); t.st.type = [];
t.st.cat = ['Software']; const sw = t.filtered().length; check(sw > 0 && sw < total, 'field filter', String(sw)); t.st.cat = [];
// Posted slider: last day, 2 to 6 days, a week, 2 to 4 weeks, then any time. "Last hour" is offered only when the data carries times.
const ANY = t.AGES.length - 1, days = t.AGES.map(a => a[0]);
check(t.st.age === ANY && t.AGES[ANY][0] === 0 && String(els['age'].max) === String(ANY), 'the posted slider starts at any time');
check(JSON.stringify(days.filter(d => d >= 1)) === '[1,2,3,4,5,6,7,14,21,28]' && (days[0] < 1) === t.HAS_HOUR && els['age-h'].hidden === t.HAS_HOUR, 'the posted slider has the stops asked for', JSON.stringify(days));
let prev = -1, grows = true;
for (let i = 0; i <= ANY; i++) { t.st.age = i; const n = t.filtered().length; if (n < prev) grows = false; prev = n; }
check(grows && prev === total, 'each posted stop shows at least as many roles as the one before');
check(t.HAS_HOUR && days[0] < 1 && t.BUILT instanceof Date && /\d{4}/.test(els['snap'].textContent) && /\d\d:\d\d/.test(els['snap'].textContent), 'a copy with a build time offers "Last hour" and shows when it was built', els['snap'].textContent);
t.st.age = 0; const hr = t.filtered(); t.st.age = ANY;
check(hr.every(r => t.stampOf(r) && Date.now() - t.stampOf(r) <= 36e5) && (!t.D.includes(rNew) || hr.includes(rNew)) && !hr.includes(rOld), '"Last hour" shows only roles first seen in the last hour', String(hr.length));
// each listing says when it was added: date and time where the refresh recorded one, the day alone for older roles; no "New" tag
const dayOnly = Object.assign(t.ALL[60].slice(), {25: '', 19: '2026-11-05'});
check(/added \d{1,2} \w{3}( \d{4})?,? \d\d:\d\d$/.test(t.ageLabel(rNew)) && /added 5 Nov( 2026)?$/.test(t.ageLabel(dayOnly)) && !/\d\d:\d\d/.test(t.ageLabel(dayOnly)), 'a listing says the date and time it was added', t.ageLabel(rNew) + ' | ' + t.ageLabel(dayOnly));
check(!/class="tag new"/.test(els['list'].innerHTML) && !/undefined|Invalid/.test(t.ageLabel(Object.assign(t.ALL[60].slice(), {25: '', 19: '', 7: ''}))), 'the "New" tag is gone and a role with no dates still reads cleanly');
// links are compared without regard to capitals, except a short link's code, where /1kk and /1KK are different roles
check(t.linkKey('https://go.vansh.nyc/1KK') !== t.linkKey('https://go.vansh.nyc/1kk') && t.linkKey('HTTPS://Go.Vansh.NYC/1KK/') === t.linkKey('https://go.vansh.nyc/1KK')
  && t.linkKey('https://kla.wd1.myworkdayjobs.com/Search/job/Milpitas-CA/Intern_2641572-1?utm_source=x') === t.linkKey('https://kla.wd1.myworkdayjobs.com/search/job/Milpitas-CA/Intern_2641572-1/'),
  'a short link keeps the capitals of its code; any other link is compared in lower case', t.linkKey('HTTPS://Go.Vansh.NYC/1KK/'));
// the city filter: each location boils down to a town, filed under its country; Remote is one more choice beside the towns
const town = l => t.cityParts(l).find(Boolean) || '';
check(town('Hybrid - New York, NY') === 'new york' && town('US, CA, Santa Clara') === 'santa clara' && town('United States, Washington, Redmond') === 'redmond' && town('Greater London, United Kingdom') === 'london'
  && town('🇨🇦 Toronto, Ontario, Canada') === 'toronto' && town('Washington, D.C.') === 'washington, dc' && town('Remote in USA') === '' && town('United Kingdom') === '' && town('4 locationsNew York, NY') === 'new york',
  'a location in any wording gives its town', ['Hybrid - New York, NY', 'US, CA, Santa Clara', 'Washington, D.C.', 'Remote in USA'].map(town).join(' | '));
{
  const lon = t.CITY.get('london|UK'), tor = t.CITY.get('toronto|CA'), ny = t.CITY.get('new york|US');
  check(lon && tor && ny && lon.n > 50 && tor.n > 50 && ny.n > 50 && t.cityLabel(lon) === 'London' && t.cityLabel(ny) === 'New York', 'London, Toronto and New York are towns on the board', JSON.stringify([lon, tor, ny]));
  check(/data-k="city" data-v="remote"/.test(els['f-city'].innerHTML) && /data-v="london\|UK"/.test(els['f-city'].innerHTML) && /<optgroup label="United Kingdom">/.test(els['city-more'].innerHTML) && !broken(els['f-city'].innerHTML + els['city-more'].innerHTML),
    'the city filter offers Remote, the biggest towns and a list of the rest', broken(els['f-city'].innerHTML + els['city-more'].innerHTML));
  const total = t.filtered().length;
  t.st.city = ['london|UK']; const inLon = t.filtered();
  check(lon && inLon.length === lon.n && inLon.length < total && inLon.every(r => /london|canary wharf|ldn/i.test(r[2].join(' '))), 'picking London lists the London roles only', inLon.length + ' of ' + total);
  t.st.city = ['remote']; const rem = t.filtered();
  check(rem.length === t.N_REMOTE && rem.length > 0 && rem.every(r => /remote|home[- ]based|work from home|virtual|t[ée]l[ée]travail/i.test(r[2].join(' '))), 'picking Remote lists the remote roles only', String(rem.length));
  t.st.city = ['london|UK', 'remote']; const both = t.filtered().length;
  check(both >= Math.max(inLon.length, rem.length) && both <= inLon.length + rem.length, 'London and Remote together list either', String(both));
  t.st.city = [];
  const other = [...t.CITY.values()].find(o => o.n >= 2 && !els['f-city'].innerHTML.includes('data-v="' + o.k + '"'));
  (handlers['city-more:change'] || []).forEach(fn => fn({target: {value: other.k}}));
  check(t.st.city.length === 1 && t.st.city[0] === other.k && els['f-city'].innerHTML.includes('data-v="' + other.k + '"') && t.filtered().length === other.n, 'a town chosen from the list is added to the filter and gets a chip', other.k);
  (handlers['reset:click'] || []).forEach(fn => fn({}));
  check(t.st.city.length === 0 && t.filtered().length === total, 'Clear all filters clears the city filter');
  check(/<aside[\s\S]*id="f-city"[\s\S]*<\/aside>/.test(html) && html.indexOf('id="cal"') > html.indexOf('</aside>') && html.indexOf('id="cal"') < html.indexOf('<main>'), 'the city filter is in the sidebar and the calendar is its own block beside the list');
}
// the calendar: applications counted on the day applied, rejections and offers on the day the status was set
if (process.env.NO_APPS) check(els['cal'].hidden === true, 'no calendar without applications');
else if (!process.env.TRACKED) {
  const cd = t.calDays();
  check(cd.n === 3 && cd.undated === 2 && JSON.stringify(cd.d) === '{"2026-12-01":{"wait":1,"no":0,"yes":0},"2026-11-29":{"wait":0,"no":1,"yes":0}}', 'the calendar counts each application on its day', JSON.stringify(cd));
  t.paintCal();
  for (let i = 0; i < 60 && !/December 2026/.test(els['cal-m'].textContent); i++) (handlers['cal-prev:click'] || []).forEach(fn => fn({}));
  const g = els['cal-grid'].innerHTML;
  check(els['cal'].hidden === false && /December 2026/.test(els['cal-m'].textContent) && (g.match(/class="wd"/g) || []).length === 7 && (g.match(/class="cd[ "]/g) || []).length === 31 && (g.match(/<span><\/span>/g) || []).length === 1,
    'the calendar draws December 2026 from a Tuesday', els['cal-m'].textContent);
  check(/data-d="2026-12-01" aria-label="1 Dec: 1 applied, 0 rejected, 0 accepted"><span>1<\/span><span class="dots"><i class="b-wait"><\/i><\/span>/.test(g) && /data-d="2026-12-02" aria-label="2 Dec: nothing"/.test(g) && !broken(g),
    'a day with activity is marked and named', (g.match(/.{0,40}2026-12-01.{0,160}/) || [''])[0] + broken(g));
  check(els['cal-sum'].textContent === 'This month: 1 applied, 0 rejected, 0 accepted.' && /^2 applications have no applied date/.test(els['cal-note'].textContent) && els['cal-note'].hidden === false, 'the month is summed and applications with no applied date are owned up to', els['cal-sum'].textContent + ' ' + els['cal-note'].textContent);
  t.calTip({dataset: {d: '2026-12-01'}, offsetLeft: 0, offsetTop: 0, offsetWidth: 30, offsetHeight: 30});
  const tip = els['cal-tip'].innerHTML;
  check(els['cal-tip'].hidden === false && /Tue,? 1 Dec/.test(tip) && /Applied<span>1<\/span>/.test(tip) && /Rejected<span>0<\/span>/.test(tip) && /Accepted<span>0<\/span>/.test(tip), 'the popup for a day gives the three counts', tip);
  t.calTip(null); check(els['cal-tip'].hidden === true, 'the popup goes away');
  (handlers['cal-prev:click'] || []).forEach(fn => fn({}));
  check(/November 2026/.test(els['cal-m'].textContent) && /data-d="2026-11-29" aria-label="29 Nov: 0 applied, 1 rejected, 0 accepted"><span>29<\/span><span class="dots"><i class="b-no"><\/i>/.test(els['cal-grid'].innerHTML), 'a rejection is counted on the day of its email', els['cal-m'].textContent);
}
check(t.asDay('2026-12-16') === '2026-12-16' && t.asDay('2026-12-16T09:00:00.000Z') === '2026-12-16' && t.asDay('1 Dec 2026') === '2026-12-01' && t.asDay('30 Nov 2026') === '2026-11-30' && t.asDay('46357') === '2026-12-01' && t.asDay('') === '' && t.asDay('soon') === '' && t.asDay('2026-13-40') === '', 'sheet dates in every form the sheet holds are read', [t.asDay('46357'), t.asDay('1 Dec 2026')].join(' '));
check(/^30 Nov/.test(t.statusDay({s: 'Applied', ad: '', up: '30 Nov 2026'})) && /^2 Dec/.test(t.statusDay({s: 'Applied', ad: '2026-12-02', up: '2026-12-16'})) && /^16 Dec/.test(t.statusDay({s: 'Rejected', ad: '2026-12-02', up: '2026-12-16'})) && t.statusDay({s: 'Applied'}) === '', 'an application waiting shows the day applied, any other status the day it changed');
check(/<script src="fresh\/data\.js"><\/script>\s*<script>window\.JOBS \|\| document\.write\('<script src="data\.js"><\\\/script>'\);<\/script>/.test(html), 'the page asks for the 30-minute copy first and falls back to the one published with the site');
t.st.age = days.indexOf(7); const wk = t.filtered().length; check(wk < total, 'posted filter', String(wk)); t.st.age = ANY;
// Pay sliders: one per country, each changing only that country's roles.
const inC = (rows, c) => rows.filter(r => r[3].includes(c)).length, only = (rows, c) => rows.filter(r => r[3].length === 1 && r[3][0] === c).length;
for (const [c, v] of [['US', 120], ['UK', 50], ['CA', 90]]) {
  t.st.pay[c] = v; const f = t.filtered(), others = ['US', 'UK', 'CA', '??'].filter(x => x !== c);
  check(only(f, c) > 0 && only(f, c) < only(order, c), 'the ' + c + ' pay slider narrows that country', only(f, c) + ' of ' + only(order, c));
  check(others.every(x => only(f, x) === only(order, x)), 'the ' + c + ' pay slider leaves the other countries alone');
  check(f.filter(r => r[3].length === 1 && r[3][0] === c).every(r => r[9] / t.FX[c] >= v * 1000), 'every ' + c + ' role left pays at least the amount set');
  t.st.nopay = true; const g = t.filtered(); t.st.nopay = false;
  check(g.length > f.length && g.filter(r => r[3].length === 1 && r[3][0] === c).every(r => !r[9] || r[9] / t.FX[c] >= v * 1000), 'roles with no pay figure can be kept');
  t.st.pay[c] = 0;
}
check(t.filtered().length === total && ['pay-US', 'pay-UK', 'pay-CA', 'nopay'].every(id => html.includes('id="' + id + '"')), 'the three pay sliders are in the page');
t.st.q = 'london'; const ldn = t.filtered().length; check(ldn > 0 && ldn < total, 'search finds a place', String(ldn)); t.st.q = '';
// my status on each listing
if (process.env.NO_APPS) {
  check(t.myStatus(t.D[0]) === null && !/class="mine/.test(els['list'].innerHTML) && !els['st-note'].hidden && els['f-mine'].hidden, 'with no applications loaded, no status is shown and the note says why');
} else if (!process.env.TRACKED && rId && rCo && rLink) {
  t.mineIndex();
  const sId = t.myStatus(rId), sLink = t.myStatus(rLink), others = t.D.filter(r => key(r[0]) === key(rCo[0])), free = t.D.find(r => ![rId, rCo, rLink].some(x => key(x[0]) === key(r[0])));
  check(sId.own && sId.s === 'Online test', 'a tracked role shows its own status', JSON.stringify(sId));
  check(sLink.own && sLink.s === 'Rejected', 'a sheet row with no board id is matched by its link', JSON.stringify(sLink));
  check(others.length >= 3 && others.every(r => { const m = t.myStatus(r); return !m.own && m.s === 'Applied'; }), 'other roles at a company applied to say so');
  check(free && t.myStatus(free).s === '' && !t.myStatus(free).own, 'a role at an untouched company is not applied');
  check(els['st-note'].hidden, 'the sign-in note is hidden once applications are loaded');
  // the four statuses: not applied, applied (waiting), rejected, accepted
  const by = b => { t.st.mine = [b]; const f = t.filtered(); t.st.mine = []; return f; };
  const none = by('none'), wait = by('wait'), no = by('no'), yes = by('yes');
  check(none.length + wait.length + no.length + yes.length === total && wait.includes(rId) && no.includes(rLink) && others.every(r => none.includes(r)) && none.includes(free) && !yes.length,
    'the status filter splits the board into the four statuses', [none.length, wait.length, no.length, yes.length].join(' + '));
  t.st.mine = ['wait', 'no']; check(t.filtered().length === wait.length + no.length, 'two statuses can be picked together'); t.st.mine = [];
  check(t.bucketOf('Offer') === 'yes' && t.bucketOf('Interview') === 'wait' && t.bucketOf('Saved') === 'none' && t.bucketOf('') === 'none', 'sheet stages fold into the four statuses');
  const blocks = q => { t.st.q = q.toLowerCase(); t.render(); t.st.q = ''; return els['list'].innerHTML; };
  check(/class="job st-wait"[\s\S]{0,200}Applied · online test 10 Dec/.test(blocks(rId[0] + ' ' + rId[1])), 'a role applied to is an orange block with its date');
  const rejBlock = blocks(rLink[0] + ' ' + rLink[1]);
  check(/class="job st-no"[\s\S]{0,200}Rejected 29 Nov/.test(rejBlock), 'a rejected role is a red block with the date of its rejection email', (rejBlock.match(/Rejected[^<]*/) || [''])[0]);
  // a rejected role has a "More info" button that opens the role on a page of its own, in a new tab
  check(rejBlock.includes(`<div class="foot"><a class="more-i" href="#role/${rLink[18]}" target="_blank" rel="noopener">More info</a></div>`) && !/more-i/.test(blocks(rId[0] + ' ' + rId[1])) && !/more-i/.test(blocks(free[0])),
    'only a rejected role has the More info button');
  const sn = t.splitNote(t.myStatus(rLink).a.n);
  check(sn.note === '2026-12-01 Gmail: 2026-11-30 rejection email' && sn.mails.length === 1 && sn.mails[0].day === '2026-11-29' && sn.mails[0].from === 'Careers Team <jobs@example.invalid>' && sn.mails[0].sub === 'Your application | an update'
    && sn.mails[0].body === 'Thank you <b>for</b> applying.\n\nUnfortunately we will not move forward.', 'the saved email is read out of the note, word for word', JSON.stringify(sn));
  check(t.rejDay({s: 'Rejected', up: '2026-12-16', n: '2026-12-16 Gmail: 2026-12-07 rejection email, no interview'}) === '2026-12-07' && t.rejDay({s: 'Rejected', up: '16 Dec 2026', n: 'by phone'}) === '2026-12-16' && t.splitNote('').mails.length === 0 && t.splitNote(undefined).note === '',
    'the rejection day comes from the email, then the note, then the sheet');
  ctx.location.hash = '#role/' + rLink[18]; t.route(); const page = els['role'].innerHTML;
  check(!els['v-role'].hidden && els['v-board'].hidden && els['v-tracker'].hidden, 'a role link opens the role on its own');
  check(page.includes('<h2>' + rLink[1].replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')) && /<h3>The listing<\/h3>/.test(page) && /<h3>Your application<\/h3>/.test(page) && /<dt>Rejected<\/dt><dd>29 Nov 2026<\/dd>/.test(page) && /Open the posting/.test(page) && !broken(page),
    'the role page gives the listing and the application', broken(page) || page.slice(0, 300));
  check(/<h3>Why it was rejected<\/h3><div class="mail"><div class="mh">Rejection email · 29 Nov 2026 · from Careers Team &lt;jobs@example.invalid&gt;<\/div><div class="ms">Your application \| an update<\/div><p class="mb">Thank you &lt;b&gt;for&lt;\/b&gt; applying.\n\nUnfortunately we will not move forward.<\/p>/.test(page) && !page.includes('<b>for</b>'),
    'the role page shows the rejection email word for word, as plain text', (page.match(/Why it was rejected[\s\S]{0,400}/) || [''])[0]);
  check(/<dt>Notes<\/dt><dd><p class="pre">2026-12-01 Gmail: 2026-11-30 rejection email<\/p>/.test(page), 'the note is shown without the email');
  t.paintRole('~0'); check(els['role'].innerHTML === page, 'an application without a board id opens the same page by its own key');
  t.paintRole('gone00000001'); check(/no longer in the listings/.test(els['role'].innerHTML) && /<h3>Your application<\/h3>/.test(els['role'].innerHTML) && els['role'].innerHTML.includes('A role that has since closed') && !/Why it was rejected/.test(els['role'].innerHTML) && !broken(els['role'].innerHTML), 'an application whose listing has gone still has a page');
  t.paintRole(rId[18]); check(/<h3>The listing<\/h3>/.test(els['role'].innerHTML) && /<dt>Status<\/dt><dd>Online test<\/dd>/.test(els['role'].innerHTML) && !/Why it was rejected/.test(els['role'].innerHTML), 'a role that was not rejected has no rejection section');
  t.paintRole('nope1234'); check(/class="empty">This role is no longer in the listings/.test(els['role'].innerHTML), 'an unknown role says so');
  ctx.location.hash = '#board'; t.route();
  check(/class="job st-none co-wait"[\s\S]{0,200}Other role: Applied/.test(blocks(rCo[0])), 'the company-level status is drawn on a grey block');
  check(/class="job st-none"[\s\S]{0,200}Not applied/.test(blocks(free[0])), 'a role not applied to is a grey block');
  t.render();
  check(!els['f-mine'].hidden && !/id="mine"|id="legend"/.test(html) && /<div class="bar">[\s\S]{0,120}id="f-mine"/.test(html) && !/<aside[\s\S]*id="f-mine"[\s\S]*<\/aside>/.test(html), 'My status sits beside the role count, not in the sidebar');
  // the colour key counts the roles listed on each status, and the four counts add up to the total shown
  const keyN = () => ['none', 'wait', 'no', 'yes'].map(b => +String(els['n-' + b].textContent).replace(/,/g, '')), shownN = () => +els['count'].textContent.replace(/[^\d]/g, '');
  check(JSON.stringify(keyN()) === JSON.stringify([none.length, wait.length, no.length, yes.length]) && keyN().reduce((a, b) => a + b, 0) === shownN(), 'the colour key counts each status', keyN().join(' + ') + ' of ' + shownN());
  t.st.country = ['UK']; t.render(); const ukN = keyN();
  check(ukN.reduce((a, b) => a + b, 0) === shownN() && shownN() === uk && ukN[0] < none.length, 'the counts follow the filters', ukN.join(' + ') + ' of ' + shownN());
  t.st.mine = ['wait']; t.render(); check(JSON.stringify(keyN()) === JSON.stringify(ukN) && shownN() === ukN[1], 'picking a status keeps the other counts, and the total becomes that status', keyN().join(' + ') + ' of ' + shownN()); t.st.mine = [];
  t.st.country = []; t.render();
  t.paintTracker();
  check(els['apps'].innerHTML.includes('A role that has since closed') && /Rejected \(1\)/.test(els['apps'].innerHTML) && els['ntrack'].textContent == 3, 'the Tracker lists every application, with or without a board id', String(els['ntrack'].textContent));
  check(els['apps'].innerHTML.includes('href="#role/~0"') && els['apps'].innerHTML.includes('2026-11-30 rejection email') && !els['apps'].innerHTML.includes('Unfortunately we will not move forward'), 'the Tracker links a rejected application to its page and keeps the email text out of the list');
}
if (process.env.NO_APPS) { t.paintRole(t.D[5][18]); check(/<h3>The listing<\/h3>/.test(els['role'].innerHTML) && /Sign in on the Tracker tab/.test(els['role'].innerHTML) && !/Your application<\/h3>/.test(els['role'].innerHTML) && !broken(els['role'].innerHTML), 'without applications a role page shows the listing and asks for sign-in', broken(els['role'].innerHTML));
  t.render(); check(!/more-i/.test(els['list'].innerHTML), 'no More info button without applications'); }
console.log(`my status: ${process.env.NO_APPS ? 'no applications loaded' : 'checked with three test applications'}`);
t.st.country = ['??']; const unk = t.filtered().length; t.st.country = [];
console.log(`roles ${t.D.length} | board rows with country not stated: ${unk}`);
// The page has the Board, the Tracker and the Mum tab (its own script, tests/test_mum.mjs); the For you, OA and Insights tabs were removed (18 Dec 2026).
check(!/id="v-(for-you|tests|insights)"|data-v="(for-you|tests|insights)"/.test(html), 'none of the removed tabs is in the page');
for (const h of ['#for-you', '#tests', '#insights', '#board', '']) { ctx.location.hash = h; t.route(); check(!els['v-board'].hidden && els['v-tracker'].hidden, 'an old or empty link opens the Board', h); }
ctx.location.hash = '#tracker'; t.route(); check(els['v-board'].hidden && !els['v-tracker'].hidden, 'the Tracker link opens the Tracker');
ctx.location.hash = '#mum'; t.route(); check(!els['v-mum'].hidden && els['v-board'].hidden && els['v-tracker'].hidden, 'the Mum link opens the Mum tab');
ctx.location.hash = '#tracker'; t.route(); check(els['v-mum'].hidden, 'and it closes again');
t.paintTracker();
check(!/undefined|NaN|\[object/.test(els['apps'].innerHTML), 'no broken values in the Tracker', broken(els['apps'].innerHTML));
// the pipeline is drawn as a flow (Sankey), not bars
const sk = t.sankey({wait: 301, test: 3, talk: 0, no: 53, yes: 1});
check(/^<svg /.test(sk) && (sk.match(/<path class="rb /g) || []).length === 5 && (sk.match(/<rect /g) || []).length === 6 && !/undefined|NaN|Infinity|Interview/.test(sk)
  && /358 applications/.test(sk) && /Rejected<\/tspan> 53 · 15%/.test(sk) && /Accepted<\/tspan> 1 · under 1%/.test(sk) && /Online test<\/tspan> 3/.test(sk), 'the pipeline flow draws every stage that has applications', sk.slice(0, 200));
check(!/<svg/.test(t.sankey({wait: 0, test: 0, talk: 0, no: 0, yes: 0})) && !/NaN/.test(t.sankey({wait: 0, test: 0, talk: 0, no: 2, yes: 0})), 'the pipeline flow copes with no applications or one stage');
check(!/funnel/.test(html) && (process.env.NO_APPS || process.env.TRACKED || /<svg /.test(els['flow'].innerHTML)), 'the Tracker draws the flow');
/* elig.js is no longer drawn by the page, but the apply runs still read it, so the refresh still refuses to publish a broken one.
   window.ELIG[id] = [state, how well read, reason, sentence, checked, kind, closing date, rolling, could not open, taken down, system, login]. */
const E = Object.entries(ctx.ELIG || {}), states = {M: 0, C: 0, U: 0, X: 0};
E.forEach(([, e]) => { if (e[0] in states) states[e[0]]++; });
console.log(`eligibility: ${E.length} roles judged | match ${states.M} conditional ${states.C} unknown ${states.U} ruled out ${states.X}`);
check(E.length > 500, 'elig.js judges the roles in scope', String(E.length));
check(E.every(([, e]) => Array.isArray(e) && e.length >= 9 && e[0] in states && ['full', 'partial', 'none'].includes(e[1])), 'every judgement has a state and a read quality');
check(E.filter(([id]) => t.BYID.has(id)).length > E.length * 0.9, 'judged roles are on the board', String(E.filter(([id]) => t.BYID.has(id)).length));
check(E.every(([, e]) => e[0] !== 'X' || (e[2] && e[2].length > 10)), 'every ruled-out role states its reason');
check(E.every(([, e]) => e[0] !== 'M' || e[3] || /title|list/.test(e[2])), 'every match shows the sentence it rests on');
check(E.every(([, e]) => !e[6] || /^\d{4}-\d{2}-\d{2}$/.test(e[6])), 'closing dates are dates');
// updates from the inbox
t.up.rows = [{d: '2026-12-16 09:00', c: 'Acme', s: 'Online test', a: 1, k: 1, due: '2099-01-03', done: 0, sub: 'Your HackerRank invite', g: 'Please complete the assessment.', u: 'https://mail.google.com/mail/u/0/#all/abc', id: 'abc123'},
  {d: '2026-12-15 09:00', c: 'Beta', s: 'Rejected', a: 0, done: 1, sub: 'Update', g: '', u: 'javascript:alert(1)', id: 'def456'},
  {d: '2026-12-14 09:00', c: 'Gamma', s: 'Interview', a: 1, done: 0, sub: 'We got your application', g: '', u: '', id: 'aaa111'},
  {d: '2026-12-13 09:00', c: 'Delta', s: 'Online test', a: 1, k: 1, due: '2026-12-14', done: 0, sub: 'Test', g: '', u: '', id: 'bbb222'}];
t.paintUpdates(); const uh = els['up-list'].innerHTML;
check(!els['upcard'].hidden && /needs action/.test(uh) && /Open email/.test(uh) && !/javascript:/.test(uh) && !/Beta/.test(uh) && !/undefined/.test(uh), 'inbox updates are drawn', uh.slice(0, 300));
check((uh.match(/needs action/g) || []).length === 1 && /due .*Jan/.test(uh), 'only a read email with time left asks for action', uh.slice(0, 900));
check(/Gamma<\/b><span class="up-s">Not checked yet/.test(uh) && !/Interview/.test(uh), 'an unread email never shows a guessed status');
if (process.env.EXPECT_REHOMED) { const ids = Object.keys(t.store.apps);
  check(ids.every(id => t.BYID.has(id)) === (process.env.EXPECT_REHOMED === 'all'), 'tracked roles follow their role to its new id', ids.filter(id => !t.BYID.has(id)).join(',')); }
if (fails.length) { console.log('FAILED:\n  ' + fails.join('\n  ')); process.exit(1); }
console.log('page checks passed');
