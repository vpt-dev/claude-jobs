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
const J = ctx.JOBS || [], perCo = new Map();
J.forEach(r => perCo.set(r[0], (perCo.get(r[0]) || 0) + 1));
const key = n => String(n).toLowerCase().replace(/[^a-z0-9]/g, '');
const pick = (ok) => J.find(r => perCo.get(r[0]) >= 3 && key(r[0]).length > 3 && /^https?:/.test(r[6]) && ok(r));
const rId = pick(() => true), rCo = pick(r => key(r[0]) !== key(rId[0])), rLink = pick(r => key(r[0]) !== key(rId[0]) && key(r[0]) !== key(rCo[0]));
if (!process.env.TRACKED && !process.env.NO_APPS && rId && rCo && rLink) {
  store['ecj-tracker-v1'] = JSON.stringify({apps: {
    [rId[18]]: {s: 'Online test', c: rId[0], t: rId[1], ty: rId[4], l: '', u: rId[6], up: '2026-12-10'},
    'gone00000001': {s: 'Applied', c: rCo[0], t: 'A role that has since closed', ty: 'Internship', l: '', u: 'https://example.invalid/closed-role', up: '2026-12-01'}}});
  store['ecj-extra-v1'] = JSON.stringify([{c: rLink[0], t: rLink[1], ty: rLink[4], l: '', s: 'Rejected', ad: '', up: '1 Dec 2026', n: '', u: rLink[6] + '/apply'}]);
}
vm.runInContext(inline + '\n;globalThis.__t = {D, C, EL, store, filtered, st, render, paintTracker, rehome, BYID, up, paintUpdates, route, myStatus, mineIndex};', ctx, {filename: 'index.html'});
const t = ctx.__t, fails = [];
const check = (ok, label, detail) => { if (!ok) fails.push(label + (detail ? ' -> ' + detail : '')); };
const broken = h => (h.match(/[\s\S]{0,120}(undefined|NaN|\[object)[\s\S]{0,60}/) || [''])[0];
check(t.D.length > 5000, 'dataset loaded');
check(t.D.every(r => r.length >= 24), 'every row has the new columns');
t.render();
check(els['list'].innerHTML.length > 1000 && !/undefined|NaN|\[object/.test(els['list'].innerHTML), 'no broken values on the Board', broken(els['list'].innerHTML));
check(/roles$/.test(els['count'].textContent), 'Board count is drawn', els['count'].textContent);
check(/^[\d,]+ roles$/.test(els['count'].textContent), 'Board count is a plain number of roles', els['count'].textContent);
check(!/id="stats"|id="saved"|id="sort"|id="pay"|id="bar"|id="visa"|id="deg"/.test(html), 'the number tiles, saved searches and extra filters are gone');
check((els['list'].innerHTML.match(/<a class="ti" href="https?:/g) || []).length >= 50, 'every listing drawn carries its link');
// the basic filters
const total = t.D.length, order = t.filtered();
check(order.length === total, 'no filter set shows every role');
check(order.slice(0, 300).every((r, i) => i === 0 || (order[i - 1][7] || order[i - 1][19] || '') >= (r[7] || r[19] || '')), 'newest first');
t.st.country = ['UK']; const uk = t.filtered().length; check(uk > 0 && uk < total, 'country filter', String(uk)); t.st.country = [];
t.st.type = ['Internship']; const it = t.filtered().length; check(it > 0 && it < total, 'role type filter', String(it)); t.st.type = [];
t.st.cat = ['Software']; const sw = t.filtered().length; check(sw > 0 && sw < total, 'field filter', String(sw)); t.st.cat = [];
t.st.age = 7; const wk = t.filtered().length; check(wk < total, 'posted filter', String(wk)); t.st.age = 0;
t.st.q = 'london'; const ldn = t.filtered().length; check(ldn > 0 && ldn < total, 'search finds a place', String(ldn)); t.st.q = '';
// my status on each listing
if (process.env.NO_APPS) {
  check(t.myStatus(t.D[0]) === null && !/class="mine/.test(els['list'].innerHTML) && !els['st-note'].hidden, 'with no applications loaded, no status is shown and the note says why');
} else if (!process.env.TRACKED && rId && rCo && rLink) {
  t.mineIndex();
  const sId = t.myStatus(rId), sLink = t.myStatus(rLink), others = t.D.filter(r => key(r[0]) === key(rCo[0])), free = t.D.find(r => ![rId, rCo, rLink].some(x => key(x[0]) === key(r[0])));
  check(sId.own && sId.s === 'Online test', 'a tracked role shows its own status', JSON.stringify(sId));
  check(sLink.own && sLink.s === 'Rejected', 'a sheet row with no board id is matched by its link', JSON.stringify(sLink));
  check(others.length >= 3 && others.every(r => { const m = t.myStatus(r); return !m.own && m.s === 'Applied'; }), 'other roles at a company applied to say so');
  check(free && t.myStatus(free).s === '' && !t.myStatus(free).own, 'a role at an untouched company is not applied');
  check(els['st-note'].hidden, 'the sign-in note is hidden once applications are loaded');
  t.st.mine = 'done'; const done = t.filtered(); t.st.mine = 'todo'; const todo = t.filtered(); t.st.mine = 'all';
  check(done.length + todo.length === total && done.includes(rId) && done.includes(rLink) && others.every(r => done.includes(r)) && todo.includes(free), 'the status filter splits applied from not applied', done.length + ' + ' + todo.length);
  t.st.q = rCo[0].toLowerCase(); t.render(); t.st.q = '';
  check(/Applied to another role here/.test(els['list'].innerHTML), 'the company-level status is drawn');
  t.render();
  t.paintTracker();
  check(els['apps'].innerHTML.includes('A role that has since closed') && /Rejected \(1\)/.test(els['apps'].innerHTML) && els['ntrack'].textContent == 3, 'the Tracker lists every application, with or without a board id', String(els['ntrack'].textContent));
}
console.log(`my status: ${process.env.NO_APPS ? 'no applications loaded' : 'checked with three test applications'}`);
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
