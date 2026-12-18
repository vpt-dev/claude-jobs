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
vm.runInContext(inline + '\n;globalThis.__t = {D, C, EL, store, filtered, st, render, paintTracker, rehome, BYID, up, paintUpdates, route};', ctx, {filename: 'index.html'});
const t = ctx.__t, fails = [];
const check = (ok, label, detail) => { if (!ok) fails.push(label + (detail ? ' -> ' + detail : '')); };
const broken = h => (h.match(/[\s\S]{0,120}(undefined|NaN|\[object)[\s\S]{0,60}/) || [''])[0];
check(t.D.length > 5000, 'dataset loaded');
check(t.D.every(r => r.length >= 24), 'every row has the new columns');
t.render();
check(els['list'].innerHTML.length > 1000 && !/undefined|NaN|\[object/.test(els['list'].innerHTML), 'no broken values on the Board', broken(els['list'].innerHTML));
check(/roles$/.test(els['count'].textContent), 'Board count is drawn', els['count'].textContent);
// each sort and a few filters run without error
for (const sort of ['new', 'pay', 'co']) { t.st.sort = sort; check(t.filtered().length > 0, 'sort ' + sort); }
t.st.sort = 'new';
t.st.country = ['??']; const unk = t.filtered().length; t.st.country = [];
console.log(`roles ${t.D.length} | board rows with country not stated: ${unk}`);
// The page has only the Board and the Tracker; the For you, OA and Insights tabs were removed (18 Dec 2026).
check(!/id="v-(for-you|tests|insights)"|data-v="(for-you|tests|insights)"/.test(html), 'only the Board and Tracker tabs are in the page');
for (const h of ['#for-you', '#tests', '#insights', '#board', '']) { ctx.location.hash = h; t.route(); check(!els['v-board'].hidden && els['v-tracker'].hidden, 'an old or empty link opens the Board', h); }
ctx.location.hash = '#tracker'; t.route(); check(els['v-board'].hidden && !els['v-tracker'].hidden, 'the Tracker link opens the Tracker');
t.paintTracker();
check(!/undefined|NaN|\[object/.test(els['apps'].innerHTML), 'no broken values in the Tracker', broken(els['apps'].innerHTML));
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
t.up.rows = [{d: '2026-12-16 09:00', c: 'Acme', s: 'Online test', a: 1, done: 0, sub: 'Your HackerRank invite', g: 'Please complete the assessment.', u: 'https://mail.google.com/mail/u/0/#all/abc', id: 'abc123'},
  {d: '2026-12-15 09:00', c: 'Beta', s: 'Rejected', a: 0, done: 1, sub: 'Update', g: '', u: 'javascript:alert(1)', id: 'def456'}];
t.paintUpdates(); const uh = els['up-list'].innerHTML;
check(!els['upcard'].hidden && /needs action/.test(uh) && /Open email/.test(uh) && !/javascript:/.test(uh) && !/Beta/.test(uh) && !/undefined/.test(uh), 'inbox updates are drawn', uh.slice(0, 300));
if (process.env.EXPECT_REHOMED) { const ids = Object.keys(t.store.apps);
  check(ids.every(id => t.BYID.has(id)) === (process.env.EXPECT_REHOMED === 'all'), 'tracked roles follow their role to its new id', ids.filter(id => !t.BYID.has(id)).join(',')); }
if (fails.length) { console.log('FAILED:\n  ' + fails.join('\n  ')); process.exit(1); }
console.log('page checks passed');
