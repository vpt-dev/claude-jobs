// Runs inside a form page and lists its fields as JSON. Reads only.
(() => {
  const T = s => (s || '').replace(/\s+/g, ' ').trim();
  const named = e => (e.getAttribute('aria-labelledby') || '').split(/\s+/).map(i => T(i && document.getElementById(i)?.innerText)).join(' ');
  const shown = e => ['file', 'radio', 'checkbox'].includes(e.type) || e.getClientRects().length > 0;
  const label = e => {
    let t = named(e);
    if (!T(t) && e.id) t = document.querySelector('label[for="' + CSS.escape(e.id) + '"]')?.innerText;
    if (!T(t)) t = e.closest('label')?.innerText;
    if (!T(t)) t = e.getAttribute('aria-label');
    for (let p = e.parentElement, i = 0; !T(t) && p && i < 5; i++, p = p.parentElement) { const c = T(p.innerText); if (c && c.length < 700) t = c; }
    return T(t) || e.placeholder || e.name || '';
  };
  window.__label = label;
  const group = e => {
    const g = e.closest('fieldset,[role=radiogroup],[role=group]');
    let t = g && (T(g.querySelector('legend')?.innerText) || T(named(g)) || T(g.getAttribute('aria-label')));
    if (t) return t;
    const sel = 'input[name="' + CSS.escape(e.name) + '"]', all = document.querySelectorAll(sel).length;
    for (let p = e.parentElement, i = 0; p && i < 8; i++, p = p.parentElement) {
      if (p.querySelectorAll(sel).length !== all) continue;
      const opts = [...p.querySelectorAll('label')].map(x => T(x.innerText)).filter(Boolean);
      let c = T(p.innerText);
      if (c.length > T(opts.join(' ')).length + 4) { for (const o of [...opts].reverse()) { const k = c.lastIndexOf(o); if (k > 3) c = T(c.slice(0, k) + ' ' + c.slice(k + o.length)); } return c.slice(0, 900); }
    }
    return '';
  };
  const out = [], sets = {};
  for (const e of document.querySelectorAll('input,select,textarea,[role=combobox],button[aria-haspopup=listbox]')) {
    const type = e.tagName === 'SELECT' ? 'select' : e.tagName === 'BUTTON' ? 'combobox' : e.type || e.getAttribute('role');
    if (['hidden', 'submit', 'button', 'image', 'search', 'reset'].includes(type) || !shown(e)) continue;
    if (e.closest('#onetrust-consent-sdk, [id*=cookie i], [class*=cookie i], [aria-hidden=true]')) continue;
    if (/recaptcha|h-captcha/.test(e.name || '')) continue;
    const required = !!(e.required || e.getAttribute('aria-required') === 'true');
    if (type === 'radio' || type === 'checkbox') {
      const k = type + e.name;
      if (e.name && sets[k]) { sets[k].options.push(label(e)); continue; }
      const o = { label: (e.name && group(e)) || label(e), type, required, options: [label(e)], max: null, help: '', section: '' };
      if (e.name) sets[k] = o;
      out.push(o);
      continue;
    }
    const l = label(e);
    out.push({ label: l, type, required: required || /\*\s*$|\(required\)/i.test(l), options: e.tagName === 'SELECT' ? [...e.options].map(o => T(o.text)).filter(Boolean).slice(0, 300) : [],
      max: e.maxLength > 0 && e.maxLength < 100000 ? e.maxLength : null, help: T((e.getAttribute('aria-describedby') || '').split(/\s+/).map(i => T(i && document.getElementById(i)?.innerText)).join(' ')).slice(0, 400), section: '' });
  }
  return JSON.stringify(out);
})()
