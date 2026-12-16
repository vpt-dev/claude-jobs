/* Home-screen app layer for claude-jobs: offline copy (sw.js), app-style layout when opened from the home screen,
   pull to refresh, and phone alerts (Web Push, sent by apps_script/Push.gs in the Claude Jobs sheet).
   Kept out of index.html's own script so the page and its tests work exactly as before. */
(function () {
  const root = document.documentElement;
  const inApp = (window.matchMedia && matchMedia('(display-mode: standalone)').matches) || navigator.standalone === true;
  if (inApp) {
    root.classList.add('cj-app');
    // Stops iPhone zooming in when a small text box or menu is tapped; pinch zoom still works.
    const vp = document.querySelector('meta[name=viewport]');
    if (vp && !/maximum-scale/.test(vp.content)) vp.content += ', maximum-scale=1';
  }
  const CFG = 'ecj-sync-v1';
  // Connected either by Google sign-in (the page's window.cjSheet goes through /api/gs) or by hand (address + passphrase).
  const sheet = () => { if (window.cjSheet && window.cjSheet.connected()) return {page: true};
    try { return JSON.parse(localStorage.getItem(CFG) || 'null'); } catch (e) { return null; } };
  const $ = id => document.getElementById(id);

  /* ---------- offline copy and updates ---------- */
  if ('serviceWorker' in navigator && (location.protocol === 'https:' || location.hostname === 'localhost')) {
    navigator.serviceWorker.register('sw.js').then(reg => {
      document.addEventListener('visibilitychange', () => { if (!document.hidden) reg.update().catch(() => {}); });
    }).catch(() => {});
  }

  function bar(text, button, onClick, ms) {
    let el = $('cj-bar');
    if (!el) { el = document.createElement('div'); el.id = 'cj-bar'; el.setAttribute('role', 'status'); document.body.appendChild(el); }
    el.innerHTML = '';
    const s = document.createElement('span'); s.textContent = text; el.appendChild(s);
    if (button) { const b = document.createElement('button'); b.textContent = button; b.onclick = () => { el.remove(); onClick(); }; el.appendChild(b); }
    const x = document.createElement('button'); x.className = 'x'; x.textContent = '✕'; x.setAttribute('aria-label', 'Close'); x.onclick = () => el.remove(); el.appendChild(x);
    if (ms) setTimeout(() => el.remove(), ms);
  }
  window.addEventListener('offline', () => bar('Offline: showing the copy saved on this phone.', null, null, 5000));

  /* ---------- app layout ---------- */
  function shortLabels() {
    document.querySelectorAll('nav.tabs a[data-v="tests"]').forEach(a => {
      if (a.firstChild && a.firstChild.nodeType === 3) a.firstChild.textContent = 'OA tests';
    });
  }

  // The home-screen app has no reload button, so pulling down at the top of the page reloads it.
  function pullToRefresh() {
    let y0 = null, pulled = 0;
    const tip = document.createElement('div'); tip.id = 'cj-ptr'; tip.textContent = 'Release to refresh'; document.body.appendChild(tip);
    addEventListener('touchstart', e => { y0 = scrollY <= 0 && e.touches.length === 1 ? e.touches[0].clientY : null; pulled = 0; }, {passive: true});
    addEventListener('touchmove', e => {
      if (y0 === null) return;
      pulled = e.touches[0].clientY - y0;
      tip.classList.toggle('show', pulled > 90);
    }, {passive: true});
    addEventListener('touchend', () => {
      if (y0 !== null && pulled > 90) { tip.textContent = 'Refreshing…'; location.reload(); }
      else tip.classList.remove('show');
      y0 = null;
    });
  }

  /* ---------- phone alerts ---------- */
  const pushable = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;

  async function call(op, extra) {
    const gs = sheet();
    if (!gs) throw new Error('Connect your Google Sheet first (Sync between your devices, above).');
    const j = gs.page ? await window.cjSheet.post(Object.assign({op}, extra || {}))
      : await fetch(gs.url, {method: 'POST', body: JSON.stringify(Object.assign({pass: gs.pass, op}, extra || {}))}).then(r => r.json());
    if (!j.ok) throw new Error(j.error === 'no_push' || j.error === 'unknown_op'
      ? 'The sheet does not have Push.gs yet, or the web app was not redeployed as a new version.' : (j.error || 'The sheet did not answer.'));
    return j;
  }
  const b64u = buf => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const unb64u = s => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((s.length + 3) % 4)), c => c.charCodeAt(0));

  async function turnOn() {
    const perm = await Notification.requestPermission();
    if (perm !== 'granted') throw new Error('Notifications are blocked. Turn them on in iPhone Settings > Notifications > Jobs.');
    // A signing key made here, on the phone. The sheet keeps the first one it is given, so every device shares it.
    const kp = await crypto.subtle.generateKey({name: 'ECDSA', namedCurve: 'P-256'}, true, ['sign']);
    const jwk = await crypto.subtle.exportKey('jwk', kp.privateKey), raw = await crypto.subtle.exportKey('raw', kp.publicKey);
    const key = await call('push-key', {vapid: {d: jwk.d, pub: b64u(raw)}});
    const reg = await navigator.serviceWorker.ready;
    let sub = await reg.pushManager.getSubscription();
    if (sub) {
      const old = sub.options && sub.options.applicationServerKey && b64u(sub.options.applicationServerKey);
      if (old && old !== key.pub) { await sub.unsubscribe(); sub = null; }
    }
    if (!sub) sub = await reg.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: unb64u(key.pub)});
    const name = /iPhone/.test(navigator.userAgent) ? 'iPhone' : /iPad/.test(navigator.userAgent) ? 'iPad' : /Android/.test(navigator.userAgent) ? 'Android' : 'computer';
    const r = await call('push-sub', {sub: sub.toJSON(), name});
    localStorage.setItem('cj-push', '1');
    return r;
  }

  async function turnOff() {
    const reg = await navigator.serviceWorker.ready, sub = await reg.pushManager.getSubscription();
    if (sub) { await call('push-off', {endpoint: sub.endpoint}).catch(() => {}); await sub.unsubscribe(); }
    localStorage.removeItem('cj-push');
  }

  async function paintAlerts() {
    const card = $('cj-alerts');
    if (!card) return;
    const msg = card.querySelector('p.m'), tools = card.querySelector('.tools');
    tools.innerHTML = '';
    const btn = (label, ghost, fn) => {
      const b = document.createElement('button'); b.className = 'btn' + (ghost ? ' ghost' : ''); b.type = 'button'; b.textContent = label;
      b.onclick = async () => {
        b.disabled = true;
        try { await fn(); } catch (err) { msg.textContent = err.message || String(err); b.disabled = false; return; }
        paintAlerts();
      };
      tools.appendChild(b);
    };
    if (!pushable) {
      msg.textContent = inApp ? 'This phone cannot show web alerts. iPhones need iOS 16.4 or later.'
        : 'On iPhone, alerts work only from the home-screen app: in Safari press Share, then Add to Home Screen, and open Jobs from there.';
      return;
    }
    if (!sheet()) { msg.textContent = 'Connect your Google Sheet above first. Alerts are sent from it.'; return; }
    const reg = await navigator.serviceWorker.ready, sub = await reg.pushManager.getSubscription();
    if (sub && Notification.permission === 'granted') {
      msg.textContent = 'On. You get an alert when a new company pick appears in the feed and when a company emails you about an application. Checked every 15 minutes.';
      btn('Send a test alert', true, async () => { const r = await call('push-test'); msg.textContent = r.sent ? 'Sent. It should arrive in a few seconds.' : 'The sheet sent nothing: turn alerts off and on again.'; });
      btn('Turn off', true, turnOff);
    } else {
      msg.textContent = 'Get an alert on this device for new company picks and for application updates (online tests, interviews, offers). Nothing else.';
      btn('Turn on alerts', false, async () => { const r = await turnOn(); msg.textContent = 'On. A confirmation alert is on its way (' + r.phones + ' device' + (r.phones === 1 ? '' : 's') + ').'; });
    }
  }

  function addAlertsCard() {
    const view = $('v-tracker');
    if (!view || $('cj-alerts')) return;
    const card = document.createElement('div');
    card.className = 'card'; card.id = 'cj-alerts';
    card.innerHTML = '<h2>Phone alerts</h2><p class="m"></p><div class="tools"></div>';
    const gscard = $('gscard');
    view.insertBefore(card, gscard ? gscard.nextSibling : view.firstChild);
    paintAlerts();
    const form = $('gsform'); if (form) form.addEventListener('submit', () => setTimeout(paintAlerts, 1500));
    addEventListener('cj-sheet', () => { paintAlerts(); opened(); });
  }

  function opened() {
    if (navigator.clearAppBadge) navigator.clearAppBadge().catch(() => {});
    if (sheet() && localStorage.getItem('cj-push') === '1') call('push-seen').catch(() => {});
  }

  function start() {
    addAlertsCard();
    if (inApp) { shortLabels(); pullToRefresh(); }
    opened();
    document.addEventListener('visibilitychange', () => { if (!document.hidden) opened(); });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
