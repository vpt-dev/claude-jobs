/* The Mum tab: accounting roles from its own list (/fresh/mum.json, built by mum/collect.py). It shares nothing with the
   Board or the Tracker, and its list is only downloaded when the tab is opened. */
(() => {
  const box = document.getElementById('mum');
  const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
  const safe = u => /^https?:\/\//i.test(u || '') ? u : '';
  const GROUPS = [['town', 'In town'], ['near', 'Nearby'], ['hour', 'Up to an hour away'], ['remote', 'Remote']];
  const KINDS = ['Accounts payable', 'Accounts receivable', 'Billing and collections', 'Clerk and bookkeeper', 'Staff accountant'];
  const NAMES = {indeed: 'Indeed', linkedin: 'LinkedIn', himalayas: 'Himalayas', jobicy: 'Jobicy', remoteok: 'Remote OK', workingnomads: 'Working Nomads', weworkremotely: 'We Work Remotely',
    government: 'City and county jobs', state: 'State of Florida', boards: "Employers' own job pages", searched: "Employers' own sites that have to be searched", workableboards: "Employers' job pages on Workable", adp: "Employers' job pages on ADP", paylocity: "Employers' job pages on Paylocity", isolved: "Employers' job pages on isolved", hireology: "Employers' job pages on Hireology",
    realwork: 'Real Work From Anywhere', workable: 'Workable', roberthalf: 'Robert Half', randstad: 'Randstad', insidehighered: 'Inside Higher Ed', highered: 'HigherEdJobs', nearby: 'City and county jobs around the towns and Orlando',
    jobseveryhour: 'Jobs Every Hour', remotefirst: 'Remote First Jobs', remotejobsorg: 'RemoteJobs.org', remowork: 'RemoWork', localpages: 'Local employers and agencies', agencies: 'Staffing agencies', accountingboards: 'Accounting and industry job boards'};
  // Feeds that are free to show as long as they are credited with a link.
  const HOME = {jobseveryhour: 'https://jobseveryhour.com/', remotefirst: 'https://remotefirstjobs.com/', remotejobsorg: 'https://remotejobs.org/', remowork: 'https://remowork.life/', himalayas: 'https://himalayas.app/', jobicy: 'https://jobicy.com/', remoteok: 'https://remoteok.com/', weworkremotely: 'https://weworkremotely.com/'};
  const PAGE = 100;
  const st = {q: '', group: '', kind: '', senior: true, shown: PAGE};
  let data = null, asked = false;

  const day = iso => { const d = new Date(String(iso).slice(0, 10) + 'T12:00:00Z'); return isNaN(d) ? '' : d.toLocaleDateString('en-GB', {day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC'}); };
  const when = iso => { const d = new Date(iso); return isNaN(d) ? '' : d.toLocaleString('en-GB', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'}); };

  function match(j, skip) {
    if (skip !== 'group' && st.group && j.group !== st.group) return false;
    // A role that covers both payables and receivables is found under either.
    if (skip !== 'kind' && st.kind && j.kind !== st.kind && !(j.kind === 'Payable and receivable' && /^Accounts/.test(st.kind))) return false;
    if (!st.senior && j.senior) return false;
    const text = (j.title + ' ' + j.company + ' ' + j.town + ' ' + (j.places || []).join(' ')).toLowerCase();
    return st.q.toLowerCase().split(/\s+/).every(w => text.includes(w));
  }

  function row(j, start) {
    const url = safe(j.url), tags = [`<span class="tag">${esc(j.town)}</span>`, `<span class="tag">${esc(j.kind)}</span>`];
    if (j.pay) tags.push(`<span class="tag">${esc(j.pay)}</span>`);
    if (j.hours) tags.push(`<span class="tag">${esc(j.hours)}</span>`);
    if (j.senior) tags.push('<span class="tag">Senior</span>');
    if (j.note) tags.push(`<span class="tag chk">${esc(j.note)}</span>`);
    return `<li class="job"><div class="head"><span class="co">${esc(j.company)}</span>${j.seen > start ? '<span class="tag new">Added ' + esc(day(j.seen)) + '</span>' : ''}</div>
      ${url ? `<a class="ti" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(j.title)}</a>` : `<span class="ti">${esc(j.title)}</span>`}
      <div class="meta">${tags.join('')}<span>${j.posted ? 'Posted ' + esc(day(j.posted)) : 'Post date not given'}</span><span>from ${esc((j.via || []).join(', '))}</span></div></li>`;
  }

  const chip = (k, v, label, n) => `<button type="button" class="chip" data-mum="${k}" data-v="${esc(v)}" aria-pressed="${st[k] === v}">${esc(label)}<small>${n}</small></button>`;

  function results() {
    const rows = data.jobs.filter(j => match(j)), start = data.jobs.reduce((a, j) => j.seen < a ? j.seen : a, '9999');
    const chips = (k, opts) => { const all = data.jobs.filter(j => match(j, k)), was = st[k];
      const h = opts.map(([v, label]) => { st[k] = v; const n = all.filter(j => match(j)).length; st[k] = was; return chip(k, v, label, n); }).join(''); return h; };
    document.getElementById('mum-where').innerHTML = chips('group', [['', 'Everywhere'], ...GROUPS]);
    document.getElementById('mum-kind').innerHTML = chips('kind', [['', 'All kinds'], ...KINDS.map(k => [k, k])]);
    let left = st.shown, h = '';
    for (const [g, label] of GROUPS) { const js = rows.filter(j => j.group === g), some = js.slice(0, left); left -= some.length;
      if (some.length) h += `<h2 style="margin-top:16px">${label} <small class="hint">${js.length}</small></h2><ul class="list">${some.map(j => row(j, start)).join('')}</ul>`; }
    document.getElementById('mum-n').textContent = `${rows.length} ${rows.length === 1 ? 'role' : 'roles'}`;
    document.getElementById('mum-list').innerHTML = (h || '<p class="hint">Nothing matches these filters.</p>') + (rows.length > st.shown ? `<p><button type="button" class="btn ghost" data-mum="more">Show more (${rows.length - st.shown} left)</button></p>` : '');
  }

  function source([k, r]) {
    const found = r.boards ? `read ${r.read.toLocaleString('en-GB')} of ${r.boards.toLocaleString('en-GB')} on the last run, the rest are next in line`
      : r.read ? `read ${r.read.toLocaleString('en-GB')}, ${r.kept} fit` : 'gave nothing on the last run';
    return `<li>${HOME[k] ? `<a href="${HOME[k]}" target="_blank" rel="noopener">${esc(NAMES[k])}</a>` : esc(NAMES[k] || k)}: ${found}${(r.problems || []).length && !r.read ? ' (the site turned the request away)' : ''}</li>`;
  }

  function draw() {
    box.innerHTML = `<div class="bar"><p id="mum-n" role="status"></p><span class="hint">Updated ${esc(when(data.built))}, every six hours</span></div>
      <div class="fbody"><input type="search" id="mum-q" placeholder="Search title, company or town" aria-label="Search these roles">
      <div class="chips" id="mum-where" role="group" aria-label="Where"></div><div class="chips" id="mum-kind" role="group" aria-label="Kind of work"></div>
      <label class="check"><input type="checkbox" id="mum-senior" checked> Include senior roles</label>
      <p class="hint">In town means ${esc(data.towns.join(', '))}. Nearby is within about 20 miles. Remote is anywhere in the USA.</p></div>
      <div id="mum-list"></div>
      <details style="margin-top:18px"><summary>Where these come from</summary><ul class="hint">${Object.entries(data.report).map(source).join('')}</ul></details>`;
    document.getElementById('mum-q').addEventListener('input', e => { st.q = e.target.value.trim(); st.shown = PAGE; results(); });
    document.getElementById('mum-senior').addEventListener('change', e => { st.senior = e.target.checked; st.shown = PAGE; results(); });
    results();
  }

  box.addEventListener('click', e => {
    const b = e.target.closest('[data-mum]'); if (!b) return;
    if (b.dataset.mum === 'again') return load();
    if (b.dataset.mum === 'more') st.shown += PAGE; else { st[b.dataset.mum] = b.dataset.v; st.shown = PAGE; }
    results();
  });

  async function load() {
    asked = true;
    try {
      const r = await fetch('fresh/mum.json'); if (!r.ok) throw new Error(r.status);
      data = await r.json(); draw();
    } catch (e) {
      asked = false;
      box.innerHTML = '<p>The list could not be loaded just now.</p><button type="button" class="btn ghost" data-mum="again">Try again</button>';
    }
  }
  const open = () => { if (location.hash === '#mum' && !asked) load(); };
  addEventListener('hashchange', open); open();
})();
