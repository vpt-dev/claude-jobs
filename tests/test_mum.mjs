// Draws the Mum tab without a browser. Run: node tests/test_mum.mjs [mum.json]
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const code = fs.readFileSync(new URL('../site/mum.js', import.meta.url), 'utf8');
const job = o => ({title: 'AP Clerk', company: 'Acme', kind: 'Accounts payable', group: 'town', town: 'Ocala', note: '', senior: false, places: ['Ocala, FL'], url: 'https://a.example/1', posted: '2026-12-20', pay: '', hours: '', via: ['Indeed'], seen: '2026-12-29', ...o});
const sample = process.argv[2] ? JSON.parse(fs.readFileSync(process.argv[2], 'utf8')) : {built: '2026-12-29T22:00Z', towns: ['Ocala'], report: {indeed: {read: 1200, kept: 2, problems: []}, google: {read: 0, kept: 0, problems: ['x']}, boards: {boards: 9000, read: 8000, not_read: {}}},
  jobs: [job({}), job({title: '<img src=x onerror=1>', group: 'remote', kind: 'Payable and receivable', url: 'javascript:alert(1)', senior: true, seen: '2026-12-30'}), job({title: 'Staff Accountant', kind: 'Staff accountant', group: 'near', town: 'Tavares', posted: ''})]};
const els = {}, on = {}, el = id => els[id] ||= {innerHTML: '', textContent: '', h: {}, addEventListener(t, f) { this.h[t] = f; }};
let asked = 0, up = true;
const ctx = {document: {getElementById: el}, location: {hash: '#board'}, addEventListener: (t, f) => { on[t] = f; }, fetch: async u => { asked++; assert.equal(u, 'fresh/mum.json'); return {ok: up, status: 503, json: async () => sample}; }};
vm.runInNewContext(code, ctx);
const tick = () => new Promise(r => setTimeout(r, 5));
assert.equal(asked, 0, 'nothing is downloaded on the other tabs');
up = false; ctx.location.hash = '#mum'; on.hashchange(); await tick(); assert.match(els.mum.innerHTML, /could not be loaded/);
up = true; on.hashchange(); await tick(); assert.equal(asked, 2);
const list = () => els['mum-list'].innerHTML, press = (k, v) => els.mum.h.click({target: {closest: () => ({dataset: {mum: k, v}})}});
for (const h of [els.mum.innerHTML, list(), els['mum-where'].innerHTML]) assert.doesNotMatch(h, /undefined|NaN|\[object|Invalid Date/);
assert.equal(els['mum-n'].textContent, sample.jobs.length + ' roles');
if (!process.argv[2]) {
  assert.doesNotMatch(list(), /<img|javascript:/); assert.match(list(), /In town[\s\S]*Nearby[\s\S]*Remote/); assert.equal((list().match(/tag new/g) || []).length, 1);
  press('kind', 'Accounts payable'); assert.equal(els['mum-n'].textContent, '2 roles'); press('kind', '');
  press('group', 'near'); assert.equal(els['mum-n'].textContent, '1 role'); press('group', '');
  els['mum-senior'].h.change({target: {checked: false}}); assert.equal(els['mum-n'].textContent, '2 roles'); els['mum-senior'].h.change({target: {checked: true}});
  els['mum-q'].h.input({target: {value: ' tavares staff '}}); assert.equal(els['mum-n'].textContent, '1 role');
}
console.log('mum tab checks passed:', sample.jobs.length, 'roles');
