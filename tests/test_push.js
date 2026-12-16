// Checks the Web Push code in apps_script/Push.gs (pure JavaScript part) against Node's own crypto.
// Usage: node tests/test_push.js
const fs = require('fs'), path = require('path'), vm = require('vm'), crypto = require('crypto');
const src = fs.readFileSync(path.join(__dirname, '..', 'apps_script', 'Push.gs'), 'utf8');
const B = a => Buffer.from(a.map(x => x & 255));
const Utilities = {
  base64EncodeWebSafe: b => B(b).toString('base64').replace(/\+/g, '-').replace(/\//g, '_'),
  base64Decode: s => [...Buffer.from(s, 'base64')].map(x => (x > 127 ? x - 256 : x)),
};
const ctx = {Utilities, BigInt, console, Date, Math, JSON, unescape, encodeURIComponent, Array, String, Number, Object};
vm.createContext(ctx);
vm.runInContext(src + `
;WP_IO.sha256 = b => [...require_.createHash('sha256').update(Buffer_.from(b)).digest()];
WP_IO.hmac = (k, b) => [...require_.createHmac('sha256', Buffer_.from(k)).update(Buffer_.from(b)).digest()];
WP_IO.random = n => [...require_.randomBytes(n)];
globalThis.T = {wpGcm, wpSign, wpNewKey, wpMul, wpPoint, wpBytes, wpRequest, WP_G, wpUtf8, wpB64u};`,
  Object.assign(ctx, {require_: crypto, Buffer_: Buffer}), {filename: 'Push.gs'});
const T = ctx.T;
let fails = 0;
const check = (name, ok) => { console.log((ok ? 'ok   ' : 'FAIL ') + name); if (!ok) fails++; };

// AES-128-GCM
for (const len of [0, 1, 15, 16, 17, 100, 333]) {
  const key = crypto.randomBytes(16), iv = crypto.randomBytes(12), pt = crypto.randomBytes(len);
  const c = crypto.createCipheriv('aes-128-gcm', key, iv);
  const want = Buffer.concat([c.update(pt), c.final(), c.getAuthTag()]);
  check('aes-128-gcm ' + len + ' bytes', B(T.wpGcm([...key], [...iv], [...pt])).equals(want));
}

// ECDH
const ua = crypto.createECDH('prime256v1'); ua.generateKeys();
const k = T.wpNewKey();
const ours = B(T.wpBytes(T.wpMul(k.d, T.wpPoint([...ua.getPublicKey()]))[0], 32));
check('ecdh shared secret', ours.equals(ua.computeSecret(B(k.pub))));

// ECDSA (ES256, r||s)
const msg = T.wpUtf8('header.claims');
const sig = B(T.wpSign(T.wpBytes(k.d, 32), msg));
const jwk = {kty: 'EC', crv: 'P-256', x: B(k.pub.slice(1, 33)).toString('base64url'), y: B(k.pub.slice(33)).toString('base64url')};
const pub = crypto.createPublicKey({key: jwk, format: 'jwk'});
check('es256 signature verifies', crypto.verify('sha256', Buffer.from(msg), {key: pub, dsaEncoding: 'ieee-p1363'}, sig));

// A whole push message, decrypted the RFC 8291 way with Node.
const auth = crypto.randomBytes(16);
const vk = T.wpNewKey();
const vapid = {d: T.wpB64u(T.wpBytes(vk.d, 32)), pub: T.wpB64u(vk.pub)};
const sub = {endpoint: 'https://web.push.apple.com/abc', p256dh: ua.getPublicKey().toString('base64url'), auth: auth.toString('base64url')};
const text = JSON.stringify({title: 'New: Stripe', body: 'Software Engineer Intern · London — £'});
const req = T.wpRequest(sub, text, vapid, 'https://claude-jobs.pages.dev');
const body = B(req.body);
const salt = body.subarray(0, 16), rs = body.readUInt32BE(16), idlen = body[20], asPub = body.subarray(21, 21 + idlen), ct = body.subarray(21 + idlen);
const hk = (s, ikm, info, n) => Buffer.from(crypto.hkdfSync('sha256', ikm, s, info, n));
const ikm = hk(auth, ua.computeSecret(asPub), Buffer.concat([Buffer.from('WebPush: info\0'), ua.getPublicKey(), asPub]), 32);
const cek = hk(salt, ikm, Buffer.from('Content-Encoding: aes128gcm\0'), 16), nonce = hk(salt, ikm, Buffer.from('Content-Encoding: nonce\0'), 12);
const d = crypto.createDecipheriv('aes-128-gcm', cek, nonce); d.setAuthTag(ct.subarray(ct.length - 16));
const plain = Buffer.concat([d.update(ct.subarray(0, ct.length - 16)), d.final()]);
check('push body decrypts (rs ' + rs + ')', plain.subarray(0, -1).toString() === text && plain[plain.length - 1] === 2);
const m = /^vapid t=([^.]+)\.([^.]+)\.([^,]+), k=(.+)$/.exec(req.headers.Authorization);
const claims = JSON.parse(Buffer.from(m[2], 'base64url'));
const vpub = crypto.createPublicKey({key: {kty: 'EC', crv: 'P-256', x: B(vk.pub.slice(1, 33)).toString('base64url'), y: B(vk.pub.slice(33)).toString('base64url')}, format: 'jwk'});
check('vapid jwt verifies', crypto.verify('sha256', Buffer.from(m[1] + '.' + m[2]), {key: vpub, dsaEncoding: 'ieee-p1363'}, Buffer.from(m[3], 'base64url')));
check('vapid claims', claims.aud === 'https://web.push.apple.com' && claims.sub === 'https://claude-jobs.pages.dev' && m[4] === vapid.pub);
console.log(fails ? fails + ' failed' : 'all push checks passed');
process.exit(fails ? 1 : 0);
