// Checks functions/fresh/[[path]].js: the listings from the 30-minute refresh, with the deployed copy as the fallback.
// Run: node tests/test_fresh.mjs
import assert from 'node:assert/strict';
const {onRequest} = await import('../functions/fresh/[[path]].js');

const ORIGIN = 'https://claude-jobs.pages.dev';
let upstream = 0, mode = 'ok';
globalThis.fetch = async url => {
  assert.ok(['site-data/data.js', 'mum-data/mum.json'].some(f => String(url) === 'https://raw.githubusercontent.com/vpt-dev/claude-jobs/' + f), String(url));
  upstream++;
  if (mode === 'down') throw new Error('network');
  if (mode === '404') return new Response('Not found', {status: 404});
  if (String(url).endsWith('mum.json')) return new Response('{"jobs":[]}', {headers: {ETag: '"m"'}});
  return new Response('window.JOBS=["fresh"];', {headers: {ETag: 'W/"abc"', 'Content-Type': 'text/plain'}});
};
const store = new Map();
globalThis.caches = {default: {match: async k => (store.has(k.url) ? store.get(k.url).clone() : undefined), put: async (k, r) => { store.set(k.url, r); }}};
const env = {ASSETS: {fetch: async req => { assert.equal(new URL(req.url).pathname, '/data.js'); return new Response('window.JOBS=["deployed"];', {headers: {'Content-Type': 'application/javascript'}}); }}};
const waits = [];
const call = (path, headers = {}, method = 'GET') => onRequest({request: new Request(ORIGIN + path, {headers, method}), env, params: {path: path.replace('/fresh/', '').split('/')}, waitUntil: p => waits.push(p)});
let n = 0; const ok = async (name, fn) => { await fn(); n++; console.log('ok  ', name); };

await ok('the fresh copy is served as a script and kept for five minutes', async () => {
  const r = await call('/fresh/data.js'); await Promise.all(waits);
  assert.equal(r.status, 200); assert.equal(await r.text(), 'window.JOBS=["fresh"];');
  assert.match(r.headers.get('Content-Type'), /^application\/javascript/); assert.equal(r.headers.get('X-Listings'), 'fresh');
  assert.equal(r.headers.get('Cache-Control'), 'public, max-age=300'); assert.equal(upstream, 1);
});
await ok('a second request is answered from the edge copy, not from GitHub', async () => {
  const r = await call('/fresh/data.js'); assert.equal(await r.text(), 'window.JOBS=["fresh"];'); assert.equal(upstream, 1);
});
await ok('an unchanged copy answers 304', async () => {
  const r = await call('/fresh/data.js', {'If-None-Match': '"abc"'}); assert.equal(r.status, 304); assert.equal(await r.text(), '');
});
await ok('when GitHub cannot be reached, the copy published with the site is sent', async () => {
  for (const m of ['down', '404']) { store.clear(); mode = m;
    const r = await call('/fresh/data.js'); assert.equal(r.status, 200); assert.equal(await r.text(), 'window.JOBS=["deployed"];');
    assert.equal(r.headers.get('X-Listings'), 'deploy'); assert.equal(r.headers.get('Cache-Control'), 'no-cache'); assert.equal(store.size, 0); }
  mode = 'ok';
});
await ok("the Mum tab's list comes from its own branch, and says so when it cannot be read", async () => {
  store.clear(); const r = await call('/fresh/mum.json'); await Promise.all(waits);
  assert.equal(r.status, 200); assert.equal(await r.text(), '{"jobs":[]}'); assert.match(r.headers.get('Content-Type'), /^application\/json/);
  assert.equal(await (await call('/fresh/data.js')).text(), 'window.JOBS=["fresh"];');
  store.clear(); mode = 'down'; assert.equal((await call('/fresh/mum.json')).status, 503); mode = 'ok';
});
await ok('nothing else is served from here', async () => {
  assert.equal((await call('/fresh/first_seen.json')).status, 404); assert.equal((await call('/fresh/constructor')).status, 404); assert.equal((await call('/fresh/../api/me')).status, 404);
  assert.equal((await call('/fresh/data.js', {}, 'POST')).status, 405);
});
console.log(`${n} checks passed`);
