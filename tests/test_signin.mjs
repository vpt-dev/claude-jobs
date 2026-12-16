// Checks functions/api/[[path]].js (Google sign-in + sheet proxy) with a fake Google and a fake sheet.
import assert from 'node:assert/strict';
const {onRequest} = await import('../functions/api/[[path]].js');

const ORIGIN = 'https://claude-jobs.pages.dev', CID = 'cid.apps.googleusercontent.com';
const env = {GS_URL: 'https://script.google.com/macros/s/X/exec', GS_PASS: 'sheet-pass-123', GOOGLE_CLIENT_ID: CID, ALLOWED_EMAIL: 'me@example.com'};
const b64u = b => Buffer.from(b).toString('base64url');
const kp = await crypto.subtle.generateKey({name: 'RSASSA-PKCS1-v1_5', modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: 'SHA-256'}, true, ['sign', 'verify']);
const jwk = Object.assign(await crypto.subtle.exportKey('jwk', kp.publicKey), {kid: 'k1', alg: 'RS256', use: 'sig'});
async function idToken(claims) {
  const h = b64u(JSON.stringify({alg: 'RS256', kid: 'k1', typ: 'JWT'})), p = b64u(JSON.stringify(claims));
  return h + '.' + p + '.' + b64u(new Uint8Array(await crypto.subtle.sign('RSASSA-PKCS1-v1_5', kp.privateKey, new TextEncoder().encode(h + '.' + p))));
}
let sheetGot = null;
globalThis.fetch = async (url, opt) => {
  if (url === 'https://www.googleapis.com/oauth2/v3/certs') return new Response(JSON.stringify({keys: [jwk]}));
  if (url === env.GS_URL) { sheetGot = JSON.parse(opt.body); return new Response(JSON.stringify({ok: true, apps: {}})); }
  throw new Error('unexpected fetch ' + url);
};
const call = (path, init = {}) => onRequest({request: new Request(ORIGIN + path, init), env});
const setCookies = r => r.headers.getSetCookie().map(c => c.split(';')[0]);
let n = 0; const ok = (name, fn) => fn().then(() => { n++; console.log('ok  ', name); });

await ok('not set up', async () => {
  const r = await onRequest({request: new Request(ORIGIN + '/api/me'), env: {}});
  assert.deepEqual(await r.json(), {ok: true, ready: false, signed: false});
});
await ok('signed out', async () => {
  assert.deepEqual(await (await call('/api/me')).json(), {ok: true, ready: true, signed: false});
  const r = await call('/api/gs', {method: 'POST', body: '{"op":"sync"}'});
  assert.equal(r.status, 401);
});

async function login(claims, opts = {}) {
  const start = await call('/api/login');
  assert.equal(start.status, 303);
  const loc = new URL(start.headers.get('Location'));
  assert.equal(loc.origin, 'https://accounts.google.com');
  assert.equal(loc.searchParams.get('redirect_uri'), ORIGIN + '/api/login');
  assert.equal(loc.searchParams.get('login_hint'), 'me@example.com');
  const pending = setCookies(start)[0];
  assert.match(start.headers.get('Set-Cookie'), /SameSite=None/);
  const tok = await idToken(Object.assign({iss: 'https://accounts.google.com', aud: CID, exp: Math.floor(Date.now() / 1000) + 600,
    nonce: loc.searchParams.get('nonce'), email: 'me@example.com', email_verified: true}, claims));
  const form = new URLSearchParams({id_token: tok, state: opts.state || loc.searchParams.get('state')});
  return call('/api/login', {method: 'POST', body: form, headers: {Cookie: pending, 'Content-Type': 'application/x-www-form-urlencoded'}});
}
const errOf = r => new URL(r.headers.get('Location')).searchParams.get('signin');

await ok('wrong account refused', async () => assert.equal(errOf(await login({email: 'other@example.com'})), 'not_allowed'));
await ok('wrong audience refused', async () => assert.equal(errOf(await login({aud: 'someone-else'})), 'bad_audience'));
await ok('wrong nonce refused', async () => assert.equal(errOf(await login({nonce: 'x'})), 'bad_nonce'));
await ok('wrong state refused', async () => assert.equal(errOf(await login({}, {state: 'x'})), 'expired'));
await ok('expired token refused', async () => assert.equal(errOf(await login({exp: 1000})), 'expired'));
await ok('tampered token refused', async () => {
  const start = await call('/api/login'), loc = new URL(start.headers.get('Location'));
  const tok = (await idToken({iss: 'https://accounts.google.com', aud: CID, exp: Math.floor(Date.now() / 1000) + 600, nonce: loc.searchParams.get('nonce'), email: 'me@example.com', email_verified: true}));
  const [h, , s] = tok.split('.'), p = b64u(JSON.stringify({iss: 'https://accounts.google.com', aud: CID, exp: 9e9, nonce: loc.searchParams.get('nonce'), email: 'me@example.com', email_verified: true}));
  const r = await call('/api/login', {method: 'POST', body: new URLSearchParams({id_token: h + '.' + p + '.' + s, state: loc.searchParams.get('state')}),
    headers: {Cookie: setCookies(start)[0], 'Content-Type': 'application/x-www-form-urlencoded'}});
  assert.equal(errOf(r), 'bad_signature');
});

let session;
await ok('sign in, then sheet calls carry the passphrase', async () => {
  const r = await login({email: 'Me@Example.com'});
  assert.equal(r.status, 303);
  assert.equal(r.headers.get('Location'), ORIGIN + '/#tracker');
  session = setCookies(r).find(c => c.startsWith('cj_s='));
  assert.ok(session && session.length > 10);
  assert.match(r.headers.getSetCookie().find(c => c.startsWith('cj_s=')), /HttpOnly; Secure; SameSite=Lax/);
  assert.deepEqual(await (await call('/api/me', {headers: {Cookie: session}})).json(), {ok: true, ready: true, signed: true});
  const g = await call('/api/gs', {method: 'POST', body: JSON.stringify({op: 'sync', pass: 'ignored'}), headers: {Cookie: session, Origin: ORIGIN}});
  assert.equal(g.status, 200);
  assert.deepEqual(sheetGot, {op: 'sync', pass: env.GS_PASS});
});
await ok('other sites cannot use the session', async () => {
  const g = await call('/api/gs', {method: 'POST', body: '{}', headers: {Cookie: session, Origin: 'https://evil.example'}});
  assert.equal(g.status, 403);
});
await ok('forged or stale sessions refused', async () => {
  const bad = session.slice(0, -3) + (session.endsWith('AAA') ? 'BBB' : 'AAA');
  assert.equal((await call('/api/gs', {method: 'POST', body: '{}', headers: {Cookie: bad}})).status, 401);
  const env2 = Object.assign({}, env, {GS_PASS: 'changed-pass'});
  const r = await onRequest({request: new Request(ORIGIN + '/api/me', {headers: {Cookie: session}}), env: env2});
  assert.equal((await r.json()).signed, false);
  const env3 = Object.assign({}, env, {ALLOWED_EMAIL: 'someone@else.com'});
  const r3 = await onRequest({request: new Request(ORIGIN + '/api/me', {headers: {Cookie: session}}), env: env3});
  assert.equal((await r3.json()).signed, false);
});
await ok('sign out clears the cookie', async () => {
  const r = await call('/api/logout', {method: 'POST'});
  assert.match(r.headers.get('Set-Cookie'), /^cj_s=; .*Max-Age=0/);
});
console.log(`all ${n} sign-in checks passed`);
