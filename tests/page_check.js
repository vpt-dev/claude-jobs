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
  location: {hash: process.env.HASH || '#for-you', reload() {}}, addEventListener() {}, innerWidth: 1200, navigator: {},
  fetch: () => Promise.reject(new Error('offline')),
};
ctx.window = ctx; ctx.window.matchMedia = () => ({matches: true});
if (process.env.TRACKED) store['ecj-tracker-v1'] = process.env.TRACKED;
if (process.env.FY) store['ecj-fy-v2'] = process.env.FY;
vm.createContext(ctx);
for (const f of ['data.js', 'elig.js']) vm.runInContext(fs.readFileSync(path.join(dir, f), 'utf8'), ctx, {filename: f});
vm.runInContext(inline + '\n;globalThis.__t = {D, C, EL, fyAll, fyLists, fyJudge, store, filtered, st, render, paintFY, paintTracker, paintCharts, rehome, setCheck, myCheck, BYID, oaAll, oaList, paintOA, oa, fy, PICK, up, paintUpdates};', ctx, {filename: 'index.html'});
const t = ctx.__t, fails = [];
const check = (ok, label, detail) => { if (!ok) fails.push(label + (detail ? ' -> ' + detail : '')); };
t.paintFY();
const L = t.fyLists();
const count = g => L[g].length;
console.log(`roles ${t.D.length} | in scope ${t.fyAll.length} | match ${count('M')} conditional ${count('C')} unknown ${count('U')} list-only ${count('N')} ruled out ${count('X')} | other fields ${L.offField} other places ${L.offPlace}`);
check(t.D.length > 5000, 'dataset loaded');
check(t.D.every(r => r.length >= 24), 'every row has the new columns');
check(t.fyAll.length > 500, 'For you has roles in scope', String(t.fyAll.length));
check(L.M.length + L.C.length + L.U.length + L.N.length + L.X.length > 100, 'For you lists something by default');
check(t.fyAll.every(r => r.fp.size > 0), 'every in-scope role has a place group');
check(L.X.every(r => r.j.why && r.j.why.length > 10), 'every ruled-out role states its reason');
check(L.M.every(r => r.j.quote || r.j.badge === 'Confirmed by you' || /title|list/.test(r.j.why)), 'every match shows the sentence it rests on');
const groups = els['fy-groups'].innerHTML;
check(/Published match/.test(groups) && /Ruled out, with the reason/.test(groups), 'four groups are drawn');
check(!/undefined|NaN|\[object/.test(groups), 'no broken values in For you', (groups.match(/[\s\S]{0,120}(undefined|NaN|\[object)[\s\S]{0,60}/) || [''])[0]);
check(/Not shown above/.test(els['fy-audit'].innerHTML), 'audit table is drawn');
check(els['fy-facts'].innerHTML.includes('Right to work'), 'profile facts are shown');
t.render();
check(!/undefined|NaN|\[object/.test(els['list'].innerHTML), 'no broken values on the Board', (els["list"].innerHTML.match(/[\s\S]{0,120}(undefined|NaN|\[object)[\s\S]{0,60}/) || [''])[0]);
check(/roles$/.test(els['count'].textContent), 'Board count is drawn', els['count'].textContent);
t.paintCharts();
check(els['health'].innerHTML.length > 50 && !/undefined|NaN/.test(els['health'].innerHTML), 'data check is drawn', els['health'].innerHTML.slice(0, 200));
// each sort and a few filters run without error
for (const sort of ['new', 'pay', 'co']) { t.st.sort = sort; check(t.filtered().length === t.D.filter(() => true).length || t.filtered().length > 0, 'sort ' + sort); }
t.st.country = ['??']; const unk = t.filtered().length; t.st.country = [];
console.log(`board rows with country not stated: ${unk}`);
// your own check with the employer moves a role between groups
const someU = L.U[0];
if (someU) { t.setCheck(someU[t.C.id], 'Employer said no'); const L2 = t.fyLists();
  check(L2.X.some(r => r === someU) && someU.j.badge === 'Ruled out by you', 'a recorded "no" rules the role out');
  t.setCheck(someU[t.C.id], 'Employer confirmed'); const L3 = t.fyLists();
  check(L3.M.some(r => r === someU), 'a recorded confirmation makes it a match');
  t.setCheck(someU[t.C.id], ''); }
t.paintOA(); const oaHtml = els['oa-list'].innerHTML;
console.log(`OA tab: ${t.oaAll.length} roles, ${t.oaList().length} firms shown`);
check(t.oaAll.length > 50 && t.oaList().length > 10, 'OA tab lists roles');
check(!/undefined|NaN|\[object/.test(oaHtml), 'no broken values on the OA tab', (oaHtml.match(/[\s\S]{0,120}(undefined|NaN|\[object)[\s\S]{0,60}/) || [''])[0]);
t.oa.one = false; check(t.oaList().length > t.oa.kind.length, 'OA tab shows every role when asked'); t.oa.one = true;
// US software internships are in scope, and only software ones
const usOnly = t.fyAll.filter(r => r[t.C.ctry].length === 1 && r[t.C.ctry][0] === 'US');
check(usOnly.length > 100 && usOnly.every(r => r[t.C.cat] === 'Software' && r.fp.has('us')), 'US software internships are in For you', String(usOnly.length));
// one role per company: every role left (apart from ruled-out ones) is its company's pick
if (t.PICK.size) { t.fy.one = true; const L1 = t.fyLists();
  check([...L1.M, ...L1.C, ...L1.U, ...L1.N].every(r => t.PICK.has(r[t.C.id])) && L1.notPick > 0, 'company picks only, when asked');
  const firms = new Set(); let twice = 0; for (const r of [...L1.M, ...L1.C, ...L1.U, ...L1.N]) { const k = r[0].toLowerCase(); if (firms.has(k)) twice++; firms.add(k); }
  check(twice < 5, 'about one role per company', String(twice)); t.fy.one = false; t.paintFY(); }
// closed postings are ruled out with the date
const someId = Object.keys(t.EL).find(id => t.EL[id][0] === 'U' && t.BYID.has(id));
if (someId) { const e = t.EL[someId], was = e[9]; e[9] = '2026-12-01'; const j = t.fyJudge(t.BYID.get(someId));
  check(j.g === 'X' && j.badge === 'Closed' && /no longer exists/.test(j.why), 'a taken-down posting is shown closed'); e[9] = was; }
// updates from the inbox
t.up.rows = [{d: '2026-12-16 09:00', c: 'Acme', s: 'Online test', a: 1, done: 0, sub: 'Your HackerRank invite', g: 'Please complete the assessment.', u: 'https://mail.google.com/mail/u/0/#all/abc', id: 'abc123'},
  {d: '2026-12-15 09:00', c: 'Beta', s: 'Rejected', a: 0, done: 1, sub: 'Update', g: '', u: 'javascript:alert(1)', id: 'def456'}];
t.paintUpdates(); const uh = els['up-list'].innerHTML;
check(!els['upcard'].hidden && /needs action/.test(uh) && /Open email/.test(uh) && !/javascript:/.test(uh) && !/Beta/.test(uh) && !/undefined/.test(uh), 'inbox updates are drawn', uh.slice(0, 300));
if (process.env.EXPECT_REHOMED) { const ids = Object.keys(t.store.apps);
  check(ids.every(id => t.BYID.has(id)) === (process.env.EXPECT_REHOMED === 'all'), 'tracked roles follow their role to its new id', ids.filter(id => !t.BYID.has(id)).join(',')); }
if (process.argv.includes('--show')) for (const g of 'MCUNX') for (const r of L[g].slice(0, 4)) console.log(g, '|', r[0], '|', r[1].slice(0, 50), '|', r.j.badge, '|', r.j.why.slice(0, 90));
if (fails.length) { console.log('FAILED:\n  ' + fails.join('\n  ')); process.exit(1); }
console.log('page checks passed');
