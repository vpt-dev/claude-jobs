/* Service worker for the home-screen app: keeps the last good copy of the site for offline use,
   and shows push alerts. Same-origin files are fetched fresh first (the server answers 304 when
   nothing changed) and the stored copy is used only when the network fails or is too slow. */
const VERSION = 'v3';
const CACHE = 'cj-' + VERSION;
const FONT_CACHE = 'cj-fonts';
const CORE = ['./', 'index.html', 'data.js', 'elig.js', 'app.js', 'mum.js', 'app.css', 'manifest.webmanifest',
  'icons/apple-touch-icon.png', 'icons/icon-192.png'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(CORE)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(
    keys.filter(k => k.startsWith('cj-') && k !== CACHE && k !== FONT_CACHE).map(k => caches.delete(k))
  )).then(() => self.clients.claim()));
});

function timeout(ms) { return new Promise((_, no) => setTimeout(() => no(new Error('slow')), ms)); }

async function fresh(req, cacheKey) {
  const c = await caches.open(CACHE);
  try {
    // A slow phone signal should not leave the app blank: after 6 s use the stored copy,
    // and let the download finish in the background for next time.
    const net = fetch(req.url, {cache: 'no-cache', credentials: 'same-origin'})
      .then(r => { if (r.ok) c.put(cacheKey, r.clone()); return r; });
    net.catch(() => {});
    const stored = await c.match(cacheKey);
    return stored ? await Promise.race([net, timeout(6000)]).catch(() => stored) : await net;
  } catch (err) {
    const stored = await c.match(cacheKey);
    if (stored) return stored;
    throw err;
  }
}

self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin === location.origin) {
    if (url.pathname.startsWith('/api/')) return; // sign-in and sheet calls always go to the network
    if (req.mode === 'navigate') { e.respondWith(fresh(req, 'index.html')); return; }
    const key = url.pathname.replace(/^\//, '') || 'index.html';
    e.respondWith(fresh(req, key));
    return;
  }
  if (url.hostname === 'fonts.googleapis.com' || url.hostname === 'fonts.gstatic.com') {
    e.respondWith(caches.open(FONT_CACHE).then(async c => {
      const hit = await c.match(req);
      if (hit) return hit;
      const r = await fetch(req);
      if (r.ok || r.type === 'opaque') c.put(req, r.clone());
      return r;
    }));
  }
});

/* Push alerts. The sender puts {title, body, url, tag, badge} in the message. */
self.addEventListener('push', e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (err) { d = {body: e.data && e.data.text()}; }
  const title = d.title || 'Claude Jobs';
  const opts = {body: d.body || 'Something new is waiting.', tag: d.tag || 'cj', data: {url: d.url || '/#for-you'},
    icon: 'icons/icon-192.png', badge: 'icons/icon-192.png'};
  const jobs = [self.registration.showNotification(title, opts)];
  if (typeof d.badge === 'number' && self.navigator && self.navigator.setAppBadge) jobs.push(self.navigator.setAppBadge(d.badge).catch(() => {}));
  e.waitUntil(Promise.all(jobs));
});

self.addEventListener('notificationclick', e => {
  e.notification.close();
  const target = new URL((e.notification.data && e.notification.data.url) || '/', self.location.origin).href;
  // An apply link opens in the browser; a page of this site opens in the app.
  if (new URL(target).origin !== self.location.origin) { e.waitUntil(self.clients.openWindow(target)); return; }
  e.waitUntil(self.clients.matchAll({type: 'window', includeUncontrolled: true}).then(list => {
    for (const w of list) { if ('focus' in w) { w.navigate(target).catch(() => {}); return w.focus(); } }
    return self.clients.openWindow(target);
  }));
});
