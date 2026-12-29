/**
 * Push alerts for the claude-jobs home-screen app (iPhone: Safari > Share > Add to Home Screen).
 *
 * Every 15 minutes this checks for new ★ company picks in the job feed (and job-alert emails, if Inbox.gs is here)
 * and for new rows on the Updates tab, and sends one push alert for each kind to every phone that turned alerts on.
 * Web Push needs no Apple account: the app makes the signing key in the phone's browser and sends it here once,
 * with the subscription, over the same passphrase-protected link the Tracker already uses.
 *
 * Setup: add this file next to Code.gs (Extensions > Apps Script > + > Script, name it Push), paste, save, then
 * Deploy > Manage deployments > edit (pencil) > Version: New version > Deploy, so the web app knows the push calls.
 * Then open the app on the phone, Tracker tab > Phone alerts > Turn on. The 15-minute timer starts by itself.
 *
 * Functions you can run from the editor:
 *   pushCheck      look for new roles and updates now and send alerts.
 *   pushTest       send a test alert to every phone.
 *   pushReset      forget the phones and the signing key (alerts stop until a phone turns them on again).
 */
const PUSH = {
  FEED_URL: 'https://raw.githubusercontent.com/vpt-dev/claude-jobs/job-feed/feed.json',
  SITE: 'https://claude-jobs.pages.dev',
  LOG_TAB: 'Push log',        // hidden: ids already announced, so nothing is sent twice
  MAX_SUBS: 6,
  KEEP_IDS: 30000,
  EVERY_MIN: 15
};

/* ---------------- calls from the app (routed here by Code.gs doPost after the passphrase check) ---------------- */
function pushOp(req) {
  const P = PropertiesService.getScriptProperties();
  if (req.op === 'push-key') {
    // The phone proposes a signing key; the first one stored is kept, so every phone shares one key.
    let v = pushVapid();
    if (!v && req.vapid && /^[\w-]{43}$/.test(req.vapid.d || '') && /^[\w-]{86,87}$/.test(req.vapid.pub || '')) {
      P.setProperty('PUSH_VAPID', JSON.stringify({d: req.vapid.d, pub: req.vapid.pub}));
      v = pushVapid();
    }
    return {ok: true, pub: v ? v.pub : null};
  }
  if (req.op === 'push-sub') {
    const s = req.sub || {};
    if (!/^https:\/\/[\w.-]+\//.test(String(s.endpoint || '')) || !s.keys || !s.keys.p256dh || !s.keys.auth) return {ok: false, error: 'bad_subscription'};
    const subs = pushSubs().filter(function (x) { return x.endpoint !== s.endpoint; });
    subs.unshift({endpoint: String(s.endpoint).slice(0, 800), p256dh: String(s.keys.p256dh).slice(0, 120), auth: String(s.keys.auth).slice(0, 40),
      name: String(req.name || 'phone').slice(0, 40), since: new Date().toISOString().slice(0, 10)});
    P.setProperty('PUSH_SUBS', JSON.stringify(subs.slice(0, PUSH.MAX_SUBS)));
    pushEnsureTimer();
    if (!P.getProperty('PUSH_SEEDED')) pushCheck(true);   // first phone: remember what exists now, announce only what comes later
    const r = pushSend({title: 'Alerts are on', body: 'You will hear about new company picks and application updates here.', url: '/#for-you', tag: 'cj-test'});
    return {ok: true, phones: pushSubs().length, sent: r};
  }
  if (req.op === 'push-off') {
    const subs = pushSubs().filter(function (x) { return x.endpoint !== (req.endpoint || ''); });
    P.setProperty('PUSH_SUBS', JSON.stringify(subs));
    return {ok: true, phones: subs.length};
  }
  if (req.op === 'push-test') return {ok: true, sent: pushSend({title: 'Test alert', body: 'Push alerts are working.', url: '/#tracker', tag: 'cj-test'})};
  if (req.op === 'push-seen') { P.setProperty('PUSH_BADGE', '0'); return {ok: true}; }
  if (req.op === 'push-status') return {ok: true, on: !!pushVapid(), phones: pushSubs().map(function (x) { return {name: x.name, since: x.since}; })};
  return {ok: false, error: 'unknown_op'};
}

function pushVapid() { try { return JSON.parse(PropertiesService.getScriptProperties().getProperty('PUSH_VAPID') || 'null'); } catch (e) { return null; } }
function pushSubs() { try { return JSON.parse(PropertiesService.getScriptProperties().getProperty('PUSH_SUBS') || '[]'); } catch (e) { return []; } }

function pushEnsureTimer() {
  const have = ScriptApp.getProjectTriggers().some(function (t) { return t.getHandlerFunction() === 'pushCheck'; });
  if (!have) ScriptApp.newTrigger('pushCheck').timeBased().everyMinutes(PUSH.EVERY_MIN).create();
}

/* ---------------- what is new ---------------- */
function pushNorm(s) { return String(s || '').toLowerCase().replace(/&/g, 'and').replace(/\b(inc|llc|ltd|limited|plc|corp|corporation|co|group|technologies|technology)\b/g, '').replace(/[^a-z0-9]/g, ''); }

function pushLog() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sh = ss.getSheetByName(PUSH.LOG_TAB);
  if (!sh) { sh = ss.insertSheet(PUSH.LOG_TAB); sh.hideSheet(); }
  const last = sh.getLastRow(), ids = {};
  if (last) sh.getRange(1, 1, last, 1).getValues().forEach(function (r) { if (r[0]) ids[r[0]] = true; });
  return {sh: sh, ids: ids, last: last};
}

function pushApplied() {
  const out = {};
  const sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName('Applications');
  if (sh && sh.getLastRow() > 1) sh.getRange(2, 1, sh.getLastRow() - 1, 5).getDisplayValues().forEach(function (r) {
    if (r[0] && r[4] !== 'Saved' && r[4] !== 'Not interested') out[pushNorm(r[0])] = true;
  });
  return out;
}

// New ★ picks: one role per company, companies you have not applied to yet. Keyed by company, so a company is announced once
// even if its pick changes to another of its roles later.
function pushNewRoles(seen) {
  const res = UrlFetchApp.fetch(PUSH.FEED_URL + '?t=' + Date.now(), {muteHttpExceptions: true});
  const roles = [];
  if (res.getResponseCode() === 200) {
    const feed = JSON.parse(res.getContentText()), fi = {};
    feed.columns.forEach(function (c, i) { fi[c] = i; });
    feed.data.forEach(function (d) {
      if (d[fi.pick]) roles.push({id: 'c:' + pushNorm(d[fi.company]), company: d[fi.company], role: d[fi.role], where: d[fi.locations] || d[fi.countries], fit: d[fi.fit], link: d[fi.link]});
    });
  }
  if (typeof inEmailRoles === 'function') {
    const picked = {}; roles.forEach(function (r) { picked[pushNorm(r.company)] = true; });
    inEmailRoles().forEach(function (d) {
      const c = pushNorm(d.company);
      if (picked[c]) return;
      picked[c] = true;
      roles.push({id: 'c:' + c, company: d.company, role: d.role, where: d.locations || d.countries, fit: d.fit, link: d.link});
    });
  }
  const applied = pushApplied();
  const once = {};
  return roles.filter(function (r) { if (once[r.id] || seen[r.id] || applied[r.id.slice(2)]) return false; once[r.id] = true; return true; });
}

function pushNewUpdates(seen) {
  const sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName('Updates');
  if (!sh || sh.getLastRow() < 2) return [];
  return sh.getRange(2, 1, Math.min(sh.getLastRow() - 1, 300), 12).getDisplayValues()
    // Only emails Claude has read, and only news: a received note or an unread email never buzzes the phone.
    .filter(function (r) { return r[9] && r[11] && ['Offer', 'Interview', 'Online test', 'Info needed', 'Rejected'].indexOf(r[2]) >= 0 && !seen['u:' + r[9]]; })
    .map(function (r) { return {id: 'u:' + r[9], company: r[1], status: r[2], action: r[3], gist: r[6]}; });
}

function pushCheck(seedOnly) {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(5000)) return;
  try {
    const P = PropertiesService.getScriptProperties();
    const log = pushLog(), roles = pushNewRoles(log.ids), ups = pushNewUpdates(log.ids);
    const fresh = roles.map(function (r) { return [r.id]; }).concat(ups.map(function (u) { return [u.id]; }));
    if (fresh.length) {
      log.sh.getRange(log.last + 1, 1, fresh.length, 1).setValues(fresh);
      if (log.last + fresh.length > PUSH.KEEP_IDS + 2000) log.sh.deleteRows(1, log.last + fresh.length - PUSH.KEEP_IDS);
    }
    if (seedOnly === true || !P.getProperty('PUSH_SEEDED')) { P.setProperty('PUSH_SEEDED', '1'); return; }
    if (!pushSubs().length) return;
    let badge = Number(P.getProperty('PUSH_BADGE') || 0);
    if (ups.length) {
      badge += ups.length;
      const act = ups.filter(function (u) { return u.action; });
      const first = act[0] || ups[0];
      pushSend({title: ups.length === 1 ? first.company + ': ' + first.status : ups.length + ' application updates',
        body: ups.length === 1 ? (first.gist || '') : ups.slice(0, 4).map(function (u) { return u.company + ': ' + u.status; }).join(' · '),
        url: '/#tracker', tag: 'cj-updates', badge: badge});
    }
    if (roles.length) {
      badge += roles.length;
      const r = roles[0];
      pushSend({title: roles.length === 1 ? 'New: ' + r.company : roles.length + ' new companies to apply to',
        body: roles.length === 1 ? r.role + (r.where ? ' · ' + r.where : '') : roles.slice(0, 5).map(function (x) { return x.company; }).join(', ') + (roles.length > 5 ? ' and more' : ''),
        url: roles.length === 1 && r.link ? r.link : '/#for-you', tag: 'cj-roles', badge: badge});
    }
    P.setProperty('PUSH_BADGE', String(badge));
  } finally { lock.releaseLock(); }
}

function pushTest() { Logger.log(JSON.stringify(pushSend({title: 'Test alert', body: 'Push alerts are working.', url: '/#tracker', tag: 'cj-test'}))); }
function pushReset() { ['PUSH_VAPID', 'PUSH_SUBS', 'PUSH_SEEDED', 'PUSH_BADGE'].forEach(function (k) { PropertiesService.getScriptProperties().deleteProperty(k); }); }

/* ---------------- sending (Web Push: RFC 8030, 8291, 8292) ---------------- */
// Returns how many phones took it. Phones whose subscription has ended (404/410) are forgotten.
function pushSend(msg) {
  const v = pushVapid(), subs = pushSubs();
  if (!v || !subs.length) return 0;
  const body = JSON.stringify(msg), keep = [];
  let ok = 0;
  subs.forEach(function (s) {
    try {
      const req = wpRequest(s, body, v, PUSH.SITE);
      const res = UrlFetchApp.fetch(s.endpoint, {method: 'post', contentType: 'application/octet-stream', headers: req.headers, payload: req.body, muteHttpExceptions: true});
      const code = res.getResponseCode();
      if (code === 404 || code === 410) return;
      if (code >= 200 && code < 300) ok++; else console.warn('push ' + code + ' ' + res.getContentText().slice(0, 200));
    } catch (err) { console.warn('push failed: ' + err); }
    keep.push(s);
  });
  if (keep.length !== subs.length) PropertiesService.getScriptProperties().setProperty('PUSH_SUBS', JSON.stringify(keep));
  return ok;
}

/* Everything below is plain JavaScript (no Google services) so tests/test_push.js can check it against Node's crypto. */
var WP_IO = {
  sha256: function (b) { return wpU(Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, wpS(b))); },
  hmac: function (key, b) { return wpU(Utilities.computeHmacSha256Signature(wpS(b), wpS(key))); },
  // Apps Script has no crypto.getRandomValues; UUIDs come from Java's SecureRandom, so hash a few of them.
  random: function (n) { let out = []; while (out.length < n) out = out.concat(WP_IO.sha256(wpUtf8(Utilities.getUuid() + Utilities.getUuid() + Date.now()))); return out.slice(0, n); }
};
function wpU(a) { return a.map(function (x) { return x & 255; }); }
function wpS(a) { return a.map(function (x) { return x > 127 ? x - 256 : x; }); }   // Google's byte arrays are signed
function wpUtf8(s) { return Array.prototype.slice.call(unescape(encodeURIComponent(s))).map(function (c) { return c.charCodeAt(0); }); }
function wpB64u(b) { return Utilities.base64EncodeWebSafe(wpS(b)).replace(/=+$/, ''); }
function wpUnB64u(s) { s = String(s).replace(/-/g, '+').replace(/_/g, '/'); while (s.length % 4) s += '='; return wpU(Utilities.base64Decode(s)); }
function wpHkdf(salt, ikm, info, len) { const prk = WP_IO.hmac(salt, ikm); return WP_IO.hmac(prk, info.concat([1])).slice(0, len); }

/* P-256 */
// Apps Script's parser rejects BigInt literals such as 0n, so the small constants are made here.
const WP_0 = BigInt(0), WP_1 = BigInt(1), WP_2 = BigInt(2), WP_3 = BigInt(3), WP_4 = BigInt(4), WP_8 = BigInt(8), WP_120 = BigInt(120), WP_127 = BigInt(127);
const WP_P = BigInt('0xffffffff00000001000000000000000000000000ffffffffffffffffffffffff');
const WP_N = BigInt('0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551');
const WP_B = BigInt('0x5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604b');
const WP_G = [BigInt('0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296'), BigInt('0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5')];
function wpMod(a, m) { a %= m; return a < WP_0 ? a + m : a; }
function wpInv(a, m) { let r0 = wpMod(a, m), r1 = m, s0 = WP_1, s1 = WP_0; while (r1) { const q = r0 / r1; [r0, r1] = [r1, r0 - q * r1]; [s0, s1] = [s1, s0 - q * s1]; } return wpMod(s0, m); }
// Jacobian coordinates; a = -3.
function wpDbl(P) {
  const [X, Y, Z] = P, p = WP_P;
  if (!Y || !Z) return [WP_0, WP_1, WP_0];
  const d = wpMod(Y * Y, p), s = wpMod(WP_4 * X * d, p), z2 = wpMod(Z * Z, p), m = wpMod(WP_3 * (X - z2) * (X + z2), p);
  const x3 = wpMod(m * m - WP_2 * s, p);
  return [x3, wpMod(m * (s - x3) - WP_8 * d * d, p), wpMod(WP_2 * Y * Z, p)];
}
function wpAdd(P, Q) {
  if (!P[2]) return Q; if (!Q[2]) return P;
  const p = WP_P, z1 = wpMod(P[2] * P[2], p), z2 = wpMod(Q[2] * Q[2], p);
  const u1 = wpMod(P[0] * z2, p), u2 = wpMod(Q[0] * z1, p), s1 = wpMod(P[1] * z2 * Q[2], p), s2 = wpMod(Q[1] * z1 * P[2], p);
  if (u1 === u2) return s1 === s2 ? wpDbl(P) : [WP_0, WP_1, WP_0];
  const h = wpMod(u2 - u1, p), r = wpMod(s2 - s1, p), h2 = wpMod(h * h, p), h3 = wpMod(h * h2, p), v = wpMod(u1 * h2, p);
  const x3 = wpMod(r * r - h3 - WP_2 * v, p);
  return [x3, wpMod(r * (v - x3) - s1 * h3, p), wpMod(h * P[2] * Q[2], p)];
}
function wpMul(k, A) {
  let R = [WP_0, WP_1, WP_0], Q = [A[0], A[1], WP_1];
  for (let i = BigInt(k.toString(2).length) - WP_1; i >= WP_0; i--) { R = wpDbl(R); if ((k >> i) & WP_1) R = wpAdd(R, Q); }
  if (!R[2]) throw new Error('point at infinity');
  const zi = wpInv(R[2], WP_P), zi2 = wpMod(zi * zi, WP_P);
  return [wpMod(R[0] * zi2, WP_P), wpMod(R[1] * zi2 * zi, WP_P)];
}
function wpOnCurve(Pt) { const [x, y] = Pt, p = WP_P; return wpMod(y * y - (x * x * x - WP_3 * x + WP_B), p) === WP_0; }
function wpNum(b) { return BigInt('0x' + (b.map(function (x) { return (x < 16 ? '0' : '') + x.toString(16); }).join('') || '0')); }
function wpBytes(n, len) { let h = n.toString(16); while (h.length < len * 2) h = '0' + h; const o = []; for (let i = 0; i < len * 2; i += 2) o.push(parseInt(h.slice(i, i + 2), 16)); return o; }
function wpPub(Pt) { return [4].concat(wpBytes(Pt[0], 32), wpBytes(Pt[1], 32)); }
function wpPoint(b) { if (b.length !== 65 || b[0] !== 4) throw new Error('bad public key'); const Pt = [wpNum(b.slice(1, 33)), wpNum(b.slice(33))]; if (!wpOnCurve(Pt)) throw new Error('key not on curve'); return Pt; }
function wpNewKey() { let d = WP_0; while (d === WP_0 || d >= WP_N) d = wpNum(WP_IO.random(32)); return {d: d, pub: wpPub(wpMul(d, WP_G))}; }
// ECDSA P-256 / SHA-256, r||s. The nonce is hedged: HMAC of the key and fresh randomness, so a weak random source alone cannot leak the key.
function wpSign(dBytes, msg) {
  const d = wpNum(dBytes), e = wpNum(WP_IO.sha256(msg));
  for (;;) {
    const k = wpMod(wpNum(WP_IO.hmac(dBytes, WP_IO.sha256(msg).concat(WP_IO.random(32)))), WP_N);
    if (!k) continue;
    const r = wpMod(wpMul(k, WP_G)[0], WP_N); if (!r) continue;
    const s = wpMod(wpInv(k, WP_N) * (e + r * d), WP_N); if (!s) continue;
    return wpBytes(r, 32).concat(wpBytes(s, 32));
  }
}

/* AES-128 and GCM */
const WP_SBOX = (function () { const h = '637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b27509832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cfd0efaafb434d338545f9027f503c9fa851a3408f929d38f5bcb6da2110fff3d2cd0c13ec5f974417c4a77e3d645d197360814fdc222a908846eeb814de5e0bdbe0323a0a4906245cc2d3ac629195e479e7c8376d8dd54ea96c56f4ea657aae08ba78252e1ca6b4c6e8dd741f4bbd8b8a703eb5664803f60e613557b986c11d9ee1f8981169d98e949b1e87e9ce5528df8ca1890dbfe6426841992d0fb054bb16', s = []; for (let i = 0; i < 512; i += 2) s.push(parseInt(h.slice(i, i + 2), 16)); return s; })();
function wpXt(a) { return ((a << 1) ^ (a & 128 ? 0x1b : 0)) & 255; }
function wpAesKeys(key) {
  const w = key.slice(); let rc = 1;
  for (let i = 16; i < 176; i += 4) {
    let t = w.slice(i - 4, i);
    if (i % 16 === 0) { t = [WP_SBOX[t[1]] ^ rc, WP_SBOX[t[2]], WP_SBOX[t[3]], WP_SBOX[t[0]]]; rc = wpXt(rc); }
    for (let j = 0; j < 4; j++) w[i + j] = w[i - 16 + j] ^ t[j];
  }
  return w;
}
function wpAesBlock(w, inp) {
  let s = inp.map(function (b, i) { return b ^ w[i]; });
  for (let r = 1; r <= 10; r++) {
    const t = [];
    for (let c = 0; c < 4; c++) for (let row = 0; row < 4; row++) t[c * 4 + row] = WP_SBOX[s[((c + row) % 4) * 4 + row]];
    if (r < 10) for (let c = 0; c < 4; c++) {
      const a = t.slice(c * 4, c * 4 + 4), x = a[0] ^ a[1] ^ a[2] ^ a[3];
      for (let i = 0; i < 4; i++) t[c * 4 + i] = a[i] ^ x ^ wpXt(a[i] ^ a[(i + 1) % 4]);
    }
    s = t.map(function (b, i) { return b ^ w[r * 16 + i]; });
  }
  return s;
}
function wpGmul(x, y) {
  const R = BigInt('0xe1') << WP_120; let z = WP_0, v = y;
  for (let i = WP_127; i >= WP_0; i--) { if ((x >> i) & WP_1) z ^= v; v = (v & WP_1) ? (v >> WP_1) ^ R : v >> WP_1; }
  return z;
}
function wpGcm(key, iv, pt) {
  const w = wpAesKeys(key), H = wpNum(wpAesBlock(w, new Array(16).fill(0)));
  const ctr = function (n) { return iv.concat(wpBytes(BigInt(n), 4)); };
  const ct = [];
  for (let i = 0; i < pt.length; i += 16) {
    const ks = wpAesBlock(w, ctr(2 + i / 16));
    for (let j = i; j < Math.min(i + 16, pt.length); j++) ct.push(pt[j] ^ ks[j - i]);
  }
  let g = WP_0;
  for (let i = 0; i < ct.length; i += 16) { const blk = ct.slice(i, i + 16); while (blk.length < 16) blk.push(0); g = wpGmul(g ^ wpNum(blk), H); }
  g = wpGmul(g ^ BigInt(ct.length * 8), H);
  const tag = wpBytes(g ^ wpNum(wpAesBlock(w, ctr(1))), 16);
  return ct.concat(tag);
}

// One Web Push request: encrypted body (aes128gcm) and VAPID headers. sub = {endpoint, p256dh, auth}; vapid = {d, pub} base64url.
function wpRequest(sub, text, vapid, subject) {
  const ua = wpUnB64u(sub.p256dh), auth = wpUnB64u(sub.auth), uaPt = wpPoint(ua);
  const eph = wpNewKey(), shared = wpBytes(wpMul(eph.d, uaPt)[0], 32);
  const ikm = wpHkdf(auth, shared, wpUtf8('WebPush: info\0').concat(ua, eph.pub), 32);
  const salt = WP_IO.random(16);
  const cek = wpHkdf(salt, ikm, wpUtf8('Content-Encoding: aes128gcm\0'), 16);
  const nonce = wpHkdf(salt, ikm, wpUtf8('Content-Encoding: nonce\0'), 12);
  const body = salt.concat([0, 0, 16, 0, 65], eph.pub, wpGcm(cek, nonce, wpUtf8(text).concat([2])));
  const aud = /^https:\/\/[^/]+/.exec(sub.endpoint)[0];
  const head = wpB64u(wpUtf8(JSON.stringify({typ: 'JWT', alg: 'ES256'})));
  const claims = wpB64u(wpUtf8(JSON.stringify({aud: aud, exp: Math.floor(Date.now() / 1000) + 12 * 3600, sub: subject})));
  const jwt = head + '.' + claims + '.' + wpB64u(wpSign(wpUnB64u(vapid.d), wpUtf8(head + '.' + claims)));
  return {body: wpS(body),
    headers: {'Content-Encoding': 'aes128gcm', TTL: '86400', Urgency: 'high', Authorization: 'vapid t=' + jwt + ', k=' + vapid.pub}};
}
