/* Sign-in for the Tracker, so no device needs the sheet's web app address or passphrase.
 *
 *   GET  /api/login    sends you to Google (only ALLOWED_EMAIL gets in), which posts back here
 *   POST /api/login    checks Google's answer and sets a signed session cookie for 400 days
 *   GET  /api/me       {signed, ready} for the page
 *   POST /api/gs       the page's sheet calls; the passphrase is added here and sent on to the web app
 *   POST /api/logout   forgets this device
 *
 * Cloudflare Pages > claude-jobs > Settings > Variables and Secrets (Production):
 *   GS_URL            the sheet's web app address (…/exec)
 *   GS_PASS           its passphrase (type: Secret)
 *   GOOGLE_CLIENT_ID  OAuth client id (Google Cloud > APIs & Services > Credentials, type Web application,
 *                     redirect URI https://claude-jobs.pages.dev/api/login)
 *   ALLOWED_EMAIL     the Google address allowed in (comma-separate several)
 * The session cookie is signed with a key made from GS_PASS, so changing the passphrase signs every device out.
 */
const enc = new TextEncoder(), dec = new TextDecoder();
const SESSION = 'cj_s', LOGIN = 'cj_login', DAYS = 400;
const NEEDS = ['GS_URL', 'GS_PASS', 'GOOGLE_CLIENT_ID', 'ALLOWED_EMAIL'];

const b64u = buf => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const unb64u = s => Uint8Array.from(atob(String(s).replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((s.length + 3) % 4)), c => c.charCodeAt(0));
const json = (o, status = 200, headers = {}) => new Response(JSON.stringify(o), {status, headers: Object.assign({'Content-Type': 'application/json', 'Cache-Control': 'no-store'}, headers)});
const now = () => Math.floor(Date.now() / 1000);
const ready = env => NEEDS.every(k => env[k]);
const allowed = (env, email) => String(env.ALLOWED_EMAIL || '').toLowerCase().split(/[\s,]+/).filter(Boolean).includes(String(email || '').toLowerCase());

function cookies(req) {
  const o = {};
  (req.headers.get('Cookie') || '').split(/;\s*/).forEach(p => { const i = p.indexOf('='); if (i > 0) o[p.slice(0, i)] = p.slice(i + 1); });
  return o;
}
function cookie(name, value, maxAge, sameSite = 'Lax') {
  return `${name}=${value}; Path=/; Max-Age=${maxAge}; HttpOnly; Secure; SameSite=${sameSite}`;
}

async function key(env) {
  const raw = await crypto.subtle.digest('SHA-256', enc.encode('claude-jobs session v1|' + env.GS_PASS));
  return crypto.subtle.importKey('raw', raw, {name: 'HMAC', hash: 'SHA-256'}, false, ['sign', 'verify']);
}
async function seal(env, obj) {
  const body = b64u(enc.encode(JSON.stringify(obj)));
  return body + '.' + b64u(await crypto.subtle.sign('HMAC', await key(env), enc.encode(body)));
}
async function open(env, token) {
  const [body, sig] = String(token || '').split('.');
  if (!body || !sig) return null;
  try {
    if (!await crypto.subtle.verify('HMAC', await key(env), unb64u(sig), enc.encode(body))) return null;
    const o = JSON.parse(dec.decode(unb64u(body)));
    return o.exp > now() ? o : null;
  } catch (e) { return null; }
}
async function session(env, req) {
  const s = await open(env, cookies(req)[SESSION]);
  return s && allowed(env, s.e) ? s : null;
}

// Google's ID token: RS256 JWT signed with one of the keys at GOOGLE_CERTS.
const GOOGLE_CERTS = 'https://www.googleapis.com/oauth2/v3/certs';
async function verifyIdToken(env, token, nonce) {
  const [h, p, s] = String(token || '').split('.');
  if (!h || !p || !s) throw new Error('no_token');
  const head = JSON.parse(dec.decode(unb64u(h))), claims = JSON.parse(dec.decode(unb64u(p)));
  if (head.alg !== 'RS256') throw new Error('bad_alg');
  const certs = await fetch(GOOGLE_CERTS, {cf: {cacheTtl: 3600}}).then(r => r.json());
  const jwk = (certs.keys || []).find(k => k.kid === head.kid);
  if (!jwk) throw new Error('unknown_key');
  const pub = await crypto.subtle.importKey('jwk', jwk, {name: 'RSASSA-PKCS1-v1_5', hash: 'SHA-256'}, false, ['verify']);
  if (!await crypto.subtle.verify('RSASSA-PKCS1-v1_5', pub, unb64u(s), enc.encode(h + '.' + p))) throw new Error('bad_signature');
  if (!['https://accounts.google.com', 'accounts.google.com'].includes(claims.iss)) throw new Error('bad_issuer');
  if (claims.aud !== env.GOOGLE_CLIENT_ID) throw new Error('bad_audience');
  if (!(claims.exp > now() - 60)) throw new Error('expired');
  if (claims.nonce !== nonce) throw new Error('bad_nonce');
  if (claims.email_verified !== true && claims.email_verified !== 'true') throw new Error('unverified_email');
  return claims;
}

function back(origin, err) { return Response.redirect(origin + '/' + (err ? '?signin=' + encodeURIComponent(err) : '') + '#tracker', 303); }

async function loginStart(env, url) {
  if (!ready(env)) return back(url.origin, 'not_set_up');
  const nonce = b64u(crypto.getRandomValues(new Uint8Array(16))), state = b64u(crypto.getRandomValues(new Uint8Array(16)));
  const q = new URLSearchParams({
    client_id: env.GOOGLE_CLIENT_ID, redirect_uri: url.origin + '/api/login', response_type: 'id_token',
    response_mode: 'form_post', scope: 'openid email', nonce, state,
    login_hint: String(env.ALLOWED_EMAIL).split(/[\s,]+/)[0]
  });
  // Google posts the answer back from its own site, so this short-lived cookie must be SameSite=None.
  const pending = await seal(env, {n: nonce, s: state, exp: now() + 600});
  return new Response(null, {status: 303, headers: {
    Location: 'https://accounts.google.com/o/oauth2/v2/auth?' + q, 'Set-Cookie': cookie(LOGIN, pending, 600, 'None'), 'Cache-Control': 'no-store'}});
}

async function loginFinish(env, req, url) {
  if (!ready(env)) return back(url.origin, 'not_set_up');
  const form = await req.formData(), pending = await open(env, cookies(req)[LOGIN]);
  if (form.get('error')) return back(url.origin, String(form.get('error')));
  if (!pending || form.get('state') !== pending.s) return back(url.origin, 'expired');
  let claims;
  try { claims = await verifyIdToken(env, form.get('id_token'), pending.n); } catch (e) { return back(url.origin, e.message); }
  if (!allowed(env, claims.email)) return back(url.origin, 'not_allowed');
  const s = await seal(env, {e: claims.email, exp: now() + DAYS * 86400});
  const h = new Headers({Location: url.origin + '/#tracker', 'Cache-Control': 'no-store'});
  h.append('Set-Cookie', cookie(SESSION, s, DAYS * 86400));
  h.append('Set-Cookie', cookie(LOGIN, '', 0, 'None'));
  return new Response(null, {status: 303, headers: h});
}

async function sheetCall(env, req, url) {
  // Same-site only: the session cookie is SameSite=Lax, and the Origin check covers older browsers.
  const origin = req.headers.get('Origin');
  if (origin && origin !== url.origin) return json({ok: false, error: 'bad_origin'}, 403);
  if (!await session(env, req)) return json({ok: false, error: 'signed_out'}, 401);
  let body;
  try { body = await req.json(); } catch (e) { return json({ok: false, error: 'bad_request'}, 400); }
  if (!body || typeof body !== 'object' || Array.isArray(body)) return json({ok: false, error: 'bad_request'}, 400);
  body.pass = env.GS_PASS;
  const r = await fetch(env.GS_URL, {method: 'POST', body: JSON.stringify(body), redirect: 'follow'});
  const text = await r.text();
  try { JSON.parse(text); } catch (e) { return json({ok: false, error: 'sheet_error'}, 502); }
  return new Response(text, {status: 200, headers: {'Content-Type': 'application/json', 'Cache-Control': 'no-store'}});
}

export async function onRequest({request: req, env}) {
  const url = new URL(req.url), path = url.pathname.replace(/\/+$/, '');
  try {
    if (path === '/api/login' && req.method === 'GET') return await loginStart(env, url);
    if (path === '/api/login' && req.method === 'POST') return await loginFinish(env, req, url);
    if (path === '/api/me' && req.method === 'GET') return json({ok: true, ready: ready(env), signed: ready(env) && !!await session(env, req)});
    if (path === '/api/gs' && req.method === 'POST') return await sheetCall(env, req, url);
    if (path === '/api/logout' && req.method === 'POST') return json({ok: true}, 200, {'Set-Cookie': cookie(SESSION, '', 0)});
    return json({ok: false, error: 'not_found'}, 404);
  } catch (e) {
    return json({ok: false, error: 'server_error'}, 500);
  }
}
