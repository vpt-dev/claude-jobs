/**
 * One place for everything: job-alert emails → Job Feed tab, company emails → Updates tab, and one daily digest email.
 * Lives in the same Apps Script project as JobFeed.gs (it uses JF from there). Needs no Claude.
 *
 *   readJobEmails   every job-alert email in your "Job Alerts" Gmail label (LinkedIn, Glassdoor, Indeed, Bright Network,
 *                   Handshake, Gradcracker, Wellfound, company alerts such as Apple, KLA, Intuit...) → the roles in them,
 *                   filtered by the same rules as the feed, shown in the Job Feed tab with source "email: <sender>".
 *   readUpdates     emails from companies about your applications → the Updates tab, newest first, with a
 *                   link to each email. Their status comes from Claude reading them, never from keywords (CHECKING.md).
 *   sendDigest      one email a day to you: what needs action, what changed, and the new roles to apply to.
 * It only reads mail. It never labels, archives, deletes or replies to anything.
 */
const IN = {
  ALERT_QUERY: '{label:"Job Alerts" label:"Job Alerts/Done"} newer_than:3d',
  // Job Updates mail skips the inbox (Veer, 31 Dec), so look under the job labels as well as in the inbox.
  UPDATE_QUERY: '{in:inbox label:"Job Updates" label:"Job Important"} newer_than:3d -label:"Job Alerts" -from:me ' +
    '{application applying applied interest interview assessment unfortunately offer candidacy position challenge hackerrank codesignal hirevue "next steps" "next step" shortlisted}',
  EMAIL_TAB: 'Email jobs',     // hidden store for roles read from alert emails
  UPDATES_TAB: 'Updates',
  CHECK_TAB: 'Email checks',   // Claude's reading of each email, one line each (add lines only)
  READ_TAB: 'Emails to read',  // hidden: the text of the emails not read yet
  KEEP_DAYS: 45,               // email roles older than this leave the feed
  DIGEST_HOUR: 7,              // daily digest at about this hour (the spreadsheet's time zone)
  SITE: 'https://claude-jobs.pages.dev',
  EMAIL_HEAD: ['Key', 'First seen', 'Company', 'Role', 'Location', 'Country', 'Category', 'Link', 'Source', 'Kept'],
  UPD_HEAD: ['Date', 'Company', 'Status', 'Needs action', 'Done', 'Subject', 'What it says', 'Open email', 'From', 'ID', 'Due', 'Checked'],
  CHECK_HEAD: ['ID', 'Company', 'Role', 'Status', 'Needs action', 'Due', 'What it says', 'Checked'],
  READ_HEAD: ['ID', 'Date', 'From', 'Subject', 'Text']
};

/* ---------------- shared helpers ---------------- */
function inUntag(h) {
  return String(h || '').replace(/<(style|script|head)[\s\S]*?<\/\1>/gi, ' ').replace(/<br\s*\/?>|<\/(p|div|tr|td|li|h\d|table)>/gi, '\n')
    .replace(/<[^>]+>/g, ' ').replace(/&nbsp;|&#160;/g, ' ').replace(/&amp;/g, '&').replace(/&#39;|&rsquo;|&lsquo;|&apos;/g, "'")
    .replace(/&quot;|&ldquo;|&rdquo;/g, '"').replace(/&ndash;|&mdash;/g, '-').replace(/&middot;|&#183;|&bull;/g, '·').replace(/&[a-z]+;|&#\d+;/g, ' ')
    .replace(/[ ͏​-‍﻿­]+/g, ' ').replace(/[ \t]+/g, ' ');
}
function inLines(h) { return inUntag(h).replace(/<\/span>/gi, ' ').split('\n').map(function (x) { return x.trim(); }).filter(function (x) { return x; }); }
function inPlain(v, max) { return String(v == null ? '' : v).replace(/[\r\n\t]+/g, ' ').replace(/^[=+@\-\s]+/, '').trim().slice(0, max || 300); }
function inDay(d) { return Utilities.formatDate(d || new Date(), 'UTC', 'yyyy-MM-dd'); }
function inDisplayName(from) { const m = /^\s*"?([^"<]*?)"?\s*<[^>]+>\s*$/.exec(from || ''); return m ? m[1].trim() : ''; }
function inAddress(from) { const m = /<([^>]+)>/.exec(from || ''); return (m ? m[1] : String(from || '')).trim().toLowerCase(); }
function inSheet(name, head, hidden) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sh = ss.getSheetByName(name);
  if (!sh) { sh = ss.insertSheet(name); if (hidden) sh.hideSheet(); }
  sh.getRange(1, 1, 1, head.length).setValues([head]).setFontWeight('bold');
  sh.setFrozenRows(1);
  return sh;
}
function inRows(sh, n) { const last = sh.getLastRow(); return last > 1 ? sh.getRange(2, 1, last - 1, n).getValues() : []; }

/* ---------------- the same rules as fallback/rules.json, for roles read from email ---------------- */
const RULE = {
  intern: /\bintern(ship)?s?\b|placement|co-?op\b|\bsummer\b|industrial (year|trainee)|work experience|working student|\bstudent\b/i,
  newgrad: /new grad|graduate (scheme|programme|program|role|engineer|developer|analyst)|^graduate\b|entry[- ]level|full[- ]time|permanent|apprentice/i,
  senior: /\bsenior\b|\bsr\.?\b|\bstaff\b|principal|\blead\b|manager|director|head of|\bphd\b|doctoral|postdoc/i,
  quant: /\bquant(?!um)|trader\b|trading|quantitative|\bstrats?\b|actuar/i,
  nontech: /marketing|sales|\bhr\b|hris|human resources|recruit|finance intern|accounting|legal|mechanical|civil|chemical|electrical engineer|manufacturing|supply chain|procurement|communications|design intern|graphic|\bux\b|ui designer|business development|audit|\belectrical\b/i,
  swe: /software|\bswe\b|\bsde\b|developer|full[- ]?stack|back[- ]?end|front[- ]?end|mobile|\bios\b|android|platform engineer|infrastructure|devops|site reliability|\bsre\b|cloud|systems engineer|programm|engineering intern|\btechnology\b|\bit\b|cyber|security engineer/i,
  data: /data|machine learning|\bml\b|\bai\b|analytics|artificial intelligence|research scien|applied scien|computer vision|\bnlp\b/i,
  otherTerm: /(winter|fall|autumn|spring)\W{0,3}20\d\d|20\d\d\W{0,3}(winter|fall|autumn|spring)|summer\W{0,3}20(2[0-6]|2[89])|20(2[0-6]|2[89])\W{0,3}summer/i,
  agency: /targetjobs|ededge|jobgether|hays\b|mthree|prospects|ratemyplacement|higherin|talent ?(hub|pool)|staffing|recruitment|careerpuck|jobright|dataannotation|outlier|crossover|confidential|client server|precision technologies/i
};
function inCountry(text) {
  const t = ' ' + String(text || '').toLowerCase() + ' ';
  const uk = /united kingdom|\buk\b|england|scotland|wales|northern ireland|london|manchester|edinburgh|glasgow|bristol|cambridge, uk|oxford|leeds|birmingham, uk|belfast|cardiff|reading, uk/.test(t);
  const ca = /canada|ontario|quebec|british columbia|alberta|manitoba|saskatchewan|nova scotia|toronto|vancouver|montr[eé]al|ottawa|waterloo|calgary|edmonton|mississauga|markham|winnipeg|halifax|, (on|bc|ab|mb|sk|ns|nb|nl|pe|qc)\b/.test(t) || /^(on|bc|ab|mb|sk|ns|nb|nl|pe|qc)$/.test(t.trim());
  const us = /united states|\busa?\b|, (al|ak|az|ar|ca|co|ct|de|fl|ga|hi|id|il|in|ia|ks|ky|la|me|md|ma|mi|mn|ms|mo|mt|ne|nv|nh|nj|nm|ny|nc|nd|oh|ok|or|pa|ri|sc|sd|tn|tx|ut|vt|va|wa|wv|wi|wy|dc)\b|new york|california|texas|florida|seattle|san francisco|boston|chicago|austin|atlanta|remote \(us\)/.test(t);
  const out = []; if (uk) out.push('UK'); if (ca) out.push('CA'); if (us) out.push('US');
  if (!out.length && /germany|france|spain|ireland|india|singapore|netherlands|poland|korea|japan|china|australia|switzerland|italy|sweden|israel|brazil|mexico/.test(t)) return 'other';
  return out.join(', ') || '??';
}
/** '' to keep, else why not. Mirrors fallback/feed.py judge(). */
function inJudge(title, company, country) {
  if (RULE.agency.test(company || '')) return 'agency';
  if (!RULE.intern.test(title) || RULE.newgrad.test(title)) return 'not an internship';
  if (RULE.senior.test(title) || (RULE.nontech.test(title) && !/software (engineer|develop)/i.test(title))) return 'senior, PhD or non-tech';
  if (RULE.quant.test(title)) return 'quant';
  if (RULE.otherTerm.test(title)) return 'term';
  const swe = RULE.swe.test(title) && !/data (engineer|scien|analy)|machine learning|\bml\b/i.test(title);
  if (!swe && !RULE.data.test(title)) return 'not software or data';
  if (country === 'other') return 'country';
  if (country === 'US' && !swe) return 'US non-software';
  return '';
}
function inCategory(title) { return RULE.swe.test(title) && !/data (engineer|scien|analy)|machine learning|\bml\b/i.test(title) ? 'Software' : 'Data & AI'; }

/* ---------------- 1. job-alert emails → Job Feed ---------------- */
// Senders that list many employers' jobs. Any other sender is taken to be the employer itself (Apple, KLA, Intuit...).
const BOARDS = /linkedin|glassdoor|indeed|brightnetwork|gradcracker|joinhandshake|csjobs|higherin|ratemyplacement|wellfound|angel\.co|otta|welcometothejungle|ziprecruiter|monster|totaljobs|reed\.co|cv-library|simplify|jobright|prospects|targetjobs|ycombinator|workatastartup|builtin|dice\.com|eploy/i;
// Links that are never a job: the text test below does most of the work, this drops footers and profile links.
const NOT_JOBLINK = /unsubscribe|privacy|preferences|\/manage|settings|\/profile|\/account|log-?in|sign-?in|\/help|support\.|apps\.apple|play\.google|facebook\.com|twitter\.com|x\.com\/|instagram|youtube|tiktok|linkedin\.com\/(comm\/)?(company|in|feed|school|mynetwork|premium|learning|notifications|search)|\/upgrade|\/save\b|\/save\?|mailto:/i;
const NOT_TITLE = /^(view|see|apply|apply now|easy apply|save|view job|view details|see all|see more|see jobs|unsubscribe|manage|help|learn more\.?|new|promoted|actively recruiting|add to tracker|more|read more|search|jobs?|careers?|privacy|terms|log ?in|sign ?in|settings|view →|view all.*|see all .*|\d+ (new )?(jobs?|matches|more).*|.*(more with pro|with premium|job alert|saved search|jobs? (site|board)|your (profile|preferences)|is hiring|hiring for|based on your).*|hi\b.*)$/i;
const TITLEISH = /intern|placement|co-?op|student|engineer|developer|software|data|analyst|scientist|machine learning|\bai\b|\bml\b|graduate|programm|technolog|research|security|cloud|devops|platform|summer/i;

function inCompanyFromSender(from) {
  const addr = inAddress(from), dom = (addr.split('@')[1] || '').split('.');
  // A recruiter writing from the company's own domain: "Jane Doe <j.doe@draftkings.com>".
  if (/^[A-Z][a-z]+( [A-Z][a-z'-]+){1,2}$/.test(inDisplayName(from)) && dom.length === 2 && !/gmail|outlook|hotmail|yahoo|icloud/.test(dom[0])) return dom[0];
  let n = inDisplayName(from).replace(/^(the )?recruiting team at /i, '').replace(/\b(jobs?|careers?|job alerts?|recruiting( team)?|talent( acquisition| community| team)?( team)?|people operations|hiring( team)?|university|campus|team|no ?reply|noreply|notifications?)\b/gi, '').replace(/[-–|:]+\s*$/, '').trim();
  if (n && !/^(workday|greenhouse|lever|ashby|support|info|admin)$/i.test(n)) return n;
  const host = inAddress(from).split('@')[1] || '';
  const parts = host.replace(/^(mail|email|em|e|info|news|jobs|careers|recruiting|talent|notifications?)\./, '').split('.');
  const myw = /^([\w-]+)@myworkday\.com$/.exec(inAddress(from));
  return myw ? myw[1] : (parts[0] || '');
}

/** Roles in one alert email: every link whose text looks like a job title, with company and place from the text around it. */
function inParseAlert(from, subject, html) {
  const board = BOARDS.test(inAddress(from) + ' ' + inDisplayName(from));
  const employer = board ? '' : inCompanyFromSender(from);
  const re = /<a\b[^>]*?href\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))[^>]*>([\s\S]*?)<\/a>/gi;
  const anchors = []; let m;
  while ((m = re.exec(html))) {
    const href = (m[1] || m[2] || m[3] || '').trim().replace(/&amp;/g, '&');
    const lines = inLines(m[4]);
    anchors.push({href: href, text: lines.join(' ').replace(/\s+/g, ' ').trim(), lines: lines, start: m.index, end: re.lastIndex});
  }
  const out = [], seen = {};
  anchors.forEach(function (a, i) {
    if (!/^https?:/i.test(a.href) || NOT_JOBLINK.test(a.href)) return;
    // A whole job card in one link (Glassdoor, Handshake): company, rating, title, place, pay...
    if (a.lines.length >= 2) {
      const junk = function (x) { return /★|^\d(\.\d)?$|^(US|CA)?[$£€]|\/(yr|hr)\b|^easy apply$|^just posted$|^\d+[hdw]$|^new$/i.test(x); };
      let ti = -1;
      for (let j = 1; j < a.lines.length; j++) if (!junk(a.lines[j]) && TITLEISH.test(a.lines[j]) && !NOT_TITLE.test(a.lines[j])) { ti = j; break; }
      if (ti < 0 || a.lines[ti].length > 150) return;
      const ctitle = a.lines[ti], ck = ctitle.toLowerCase() + '|' + a.lines[0].toLowerCase();
      if (seen[ck]) return;
      seen[ck] = true;
      let cloc = '';
      a.lines.slice(ti + 1).forEach(function (x) { x.split('•').forEach(function (part) { if (!cloc && inCountry(part) !== '??') cloc = part.trim(); }); });
      out.push({title: inPlain(ctitle, 160), company: inPlain(employer || a.lines[0].replace(/\s*\d(\.\d)?\s*★.*$/, ''), 100), loc: inPlain(cloc, 120), url: a.href.slice(0, 1500)});
      return;
    }
    if (a.text.length < 6 || a.text.length > 150 || NOT_TITLE.test(a.text) || !TITLEISH.test(a.text)) return;
    // A title often carries its place: "Software Engineering Intern (Ann Arbor, MI)".
    let title = a.text, loc = '';
    const p = /^(.*?)\s*\(([^()]*,[^()]*|remote[^()]*|[^()]*(united kingdom|canada|united states|london|toronto)[^()]*)\)\s*$/i.exec(title);
    if (p) { title = p[1]; loc = p[2]; }
    const k = title.toLowerCase() + '|' + loc.toLowerCase();
    if (seen[k]) return;
    seen[k] = true;
    // Text between this link and the next job link: company and place on job boards.
    let stop = html.length;
    for (let j = i + 1; j < anchors.length; j++) if (anchors[j].text && anchors[j].text !== a.text && TITLEISH.test(anchors[j].text)) { stop = anchors[j].start; break; }
    const after = inLines(html.slice(a.end, Math.min(stop, a.end + 2500))).filter(function (x) { return x !== a.text && !NOT_TITLE.test(x) && x.length <= 120; });
    let company = employer;
    if (!company) {
      const first = after[0] || '';
      if (first.indexOf('·') > 0) { const parts = first.split('·'); company = parts[0].trim(); loc = loc || parts.slice(1).join(',').trim(); }
      else if (/ - /.test(first) && after[1] && /[£$]|\bhour|\byear|\bago\b|\bday/i.test(after[1])) { const parts = first.split(' - '); company = parts[0].trim(); loc = loc || parts.slice(1).join(' - ').trim(); }
      else if (inCountry(first) !== '??' || /^remote\b/i.test(first)) {
        // The place comes straight after the title, so the employer is the line just before it (Bright Network, Gradcracker).
        let from = 0;
        for (let j = i - 1; j >= 0; j--) if (anchors[j].text && TITLEISH.test(anchors[j].text) && anchors[j].text !== a.text) { from = anchors[j].end; break; }
        const before = inLines(html.slice(Math.max(from, a.start - 2500), a.start)).filter(function (x) { return !NOT_TITLE.test(x) && x.length <= 80 && !/deadline|apply by|posted|salary|^£|^\$/i.test(x); });
        company = before[before.length - 1] || ''; loc = loc || first;
      }
      else { company = first; }
    }
    if (!loc) loc = after.slice(company === employer ? 0 : 1, 4).filter(function (x) { return inCountry(x) !== '??'; })[0] || '';
    out.push({title: inPlain(title, 160), company: inPlain(company, 100), loc: inPlain(loc, 120), url: a.href.slice(0, 1500)});
  });
  return out.filter(function (r) { return r.company && r.company.length <= 80 && !/^(apply|view|\d)/i.test(r.company); });
}

function readJobEmails() {
  const sh = inSheet(IN.EMAIL_TAB, IN.EMAIL_HEAD, true), n = IN.EMAIL_HEAD.length;
  const have = inRows(sh, n), seen = {};
  have.forEach(function (r) { seen[r[0]] = true; });
  const today = inDay(), fresh = [];
  GmailApp.search(IN.ALERT_QUERY, 0, 100).forEach(function (thread) {
    thread.getMessages().forEach(function (msg) {
      const from = msg.getFrom(), src = inDisplayName(from) || inAddress(from);
      let roles;
      try { roles = inParseAlert(from, msg.getSubject(), msg.getBody()); } catch (err) { return; }
      roles.forEach(function (r) {
        const key = (r.company + '|' + r.title).toLowerCase().replace(/[^a-z0-9|]+/g, '');
        if (seen[key]) return;
        seen[key] = true;
        const ctry = inCountry(r.loc + ' ' + r.title);
        const why = inJudge(r.title, r.company, ctry);
        fresh.push([key, today, r.company, r.title, r.loc, ctry, inCategory(r.title), r.url, 'email: ' + src, why ? 'no: ' + why : 'yes']);
      });
    });
  });
  const cutoff = inDay(new Date(Date.now() - IN.KEEP_DAYS * 864e5));
  const keep = fresh.concat(have.filter(function (r) { return String(r[1]) >= cutoff; })).slice(0, 4000);
  if (have.length) sh.getRange(2, 1, have.length, n).clearContent();
  if (keep.length) { const rng = sh.getRange(2, 1, keep.length, n); rng.setNumberFormat('@'); rng.setValues(keep); }
  return fresh.filter(function (r) { return r[9] === 'yes'; }).length;
}

/** Kept email roles, as Job Feed rows keyed by feed column name. Used by refreshJobFeed(). */
function inEmailRoles() {
  const sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(IN.EMAIL_TAB);
  if (!sh) return [];
  const recent = inDay(new Date(Date.now() - 2 * 864e5));
  return inRows(sh, IN.EMAIL_HEAD.length).filter(function (r) { return r[9] === 'yes'; }).map(function (r) {
    return {id: 'em-' + String(r[0]).slice(0, 60), pick: '', new: String(r[1]) >= recent ? 'NEW' : '', company: r[2], role: r[3], category: r[6],
            type: 'Internship', countries: r[5], locations: r[4], fit: 'Unknown', fit_note: 'From a job-alert email; posting not read.',
            posted: '', first_seen: String(r[1]), deadline: '', big_name: '', pay: '', ats: 'Email link', login: 'maybe', link: r[7], sources: r[8]};
  });
}

/* ---------------- 2. company emails → Updates ---------------- */
const NOT_JOB_MAIL = /\.edu\b|\.ac\.uk\b|admission|graduate school|gradapp|credential|transcript|wes\.org|\bets\.org|tutor|vidyalearning|parentsquare|nextdoor|bbb\.org|okta|password|verification code|security code|verify your|one-time|security alert|sign-in|signed in/i;
const IN_STATUS = [
  ['Offer', /pleased to (extend|offer)|offer (letter|of employment)|we('d| would) like to offer you|congratulations[^.]{0,80}offer/i],
  ['Rejected', /unfortunately|not (to )?(be )?(moving|move|proceed|progress)(ing)? forward|not (to )?proceed|other candidates|regret to|not been successful|were not successful|decided not to|no longer (under consideration|being considered)|position has been filled|not (be )?(selected|progressing)|unable to (offer|move|find a good match)|move in a different direction|pursue other|not a match|does not meet/i],
  ['Test done', /thanks? (you )?for (taking|completing)|submission confirmation|successfully (completed|submitted) (the|your) (assessment|challenge|test)/i],
  ['Online test', /hackerrank|codesignal|codility|hirevue|karat|canditech|criteria ?corp|ondemandassessment|pymetrics|testgorilla|invited to (complete|take)|invite you to (complete|take)|(online|coding|technical|competency) (assessment|challenge|test)|assessment invitation|take (an|the) (online )?assessment|complete (the|your|an|our) (online |coding |technical )?(assessment|challenge|test)/i],
  ['Interview', /invite you to (an |a )?(interview|call|chat)|interview (invitation|invite|request)|schedule (an|your|a) (interview|call|chat|time)|book (a|your) (time|slot|interview)|phone screen|superday|assessment cent(er|re)|shortlisted|next (stage|round)|progress(ed)? to the next|pleased to inform you|availability for (an )?(interview|call)/i],
  ['Finish application', /complete your application|finish your application|create (an |your )?account|one more step|additional steps to complete|complete the next steps|incomplete application/i],
  ['Received', /thank(s| you) for (applying|your application|your interest|submitting|considering)|application (received|submitted|confirmation|is on its way)|received your application|successfully submitted|applying (to|for)/i]
];

function inStatus(subject, text) {
  const s = subject + '\n' + text;
  for (let i = 0; i < IN_STATUS.length; i++) if (IN_STATUS[i][1].test(s)) return IN_STATUS[i][0];
  return /application|candidacy|your (status|interest)/i.test(subject) ? 'Update' : '';
}
function inUpdateCompany(from, subject, text) {
  const N = "([A-Z][\\w&.,'’ -]{1,50}?)";
  const pats = [new RegExp(' at ' + N + "(?:[!.:]|: | - |$)"),
                new RegExp('(?:applying|application|applied) (?:to|with) ' + N + "(?:[!.:,]| -| –|$| for | Campus| Recruiting| on )"),
                new RegExp('interest in (?:a career (?:at|with) |joining |working (?:at|for|with) )?' + N + "(?:[!.:,]| -|$| and | for )"),
                new RegExp('(?:from|for) ' + N + "(?: on |[!.:]|$)"),
                /^([A-Z][\w&.'’-]+(?: [A-Z][\w&.'’-]+){0,3})(?: [–|-] | Opportunity\b| Application\b| Careers\b| Recruiting\b)/];
  const roleish = /^(the|our|your|this|a|an|position|role)\b|intern|engineer|develop|software|position|programme|program\b|analyst|scientist/i;
  const texts = [subject, text.slice(0, 600)];
  for (let t = 0; t < texts.length; t++) for (let i = 0; i < pats.length; i++) {
    const m = pats[i].exec(texts[t]);
    if (m && !roleish.test(m[1])) return m[1].replace(/,?\s+(Inc|LLC|Ltd|Limited|plc|Corp)\.?$/i, '').trim();
  }
  return inCompanyFromSender(from);
}

/**
 * New company emails go into the Updates tab as "Not checked yet". The keyword list above only decides whether an email is
 * about an application at all; it never sets a status, because "if you are shortlisted for an interview" and "we
 * unfortunately cannot reply to everyone" fooled it. Claude reads the emails (the "Emails to read" tab holds their text) and
 * writes one line per email in the "Email checks" tab; foldChecks() copies those lines in here. Only this script writes to the
 * Updates tab and only Claude writes to Email checks, so the two can never overwrite each other. See CHECKING.md.
 */
function readUpdates() {
  const sh = inSheet(IN.UPDATES_TAB, IN.UPD_HEAD, false), n = IN.UPD_HEAD.length;
  const have = inRows(sh, n), seen = {}, text = {};
  have.forEach(function (r) { seen[r[9]] = true; });
  const fresh = [];
  GmailApp.search(IN.UPDATE_QUERY, 0, 150).forEach(function (thread) {
    thread.getMessages().forEach(function (msg) {
      const id = msg.getId();
      if (seen[id]) return;
      const from = msg.getFrom(), subject = msg.getSubject() || '';
      if (NOT_JOB_MAIL.test(inAddress(from) + ' ' + subject)) return;
      const body = inMailText(msg);
      if (!inStatus(subject, body.slice(0, 4000)) && !ABOUT_MINE.test(subject + ' ' + body.slice(0, 1500))) return;
      seen[id] = true; text[id] = body;
      fresh.push([Utilities.formatDate(msg.getDate(), SpreadsheetApp.getActiveSpreadsheet().getSpreadsheetTimeZone(), 'yyyy-MM-dd HH:mm'),
        inPlain(inUpdateCompany(from, subject, body), 80), UNCHECKED, '', false, inPlain(subject, 200), inPlain(body, 200),
        'https://mail.google.com/mail/u/0/#all/' + thread.getId(), inPlain(inDisplayName(from) || inAddress(from), 80), id, '', '']);
    });
  });
  const all = foldChecks(fresh.concat(have)).sort(function (a, b) { return String(b[0]).localeCompare(String(a[0])); }).slice(0, 3000);
  if (all.length) {
    const rng = sh.getRange(2, 1, all.length, n);
    rng.setNumberFormat('@');
    sh.getRange(2, 5, all.length, 1).setNumberFormat('General').insertCheckboxes();
    rng.setValues(all);
    inStyleUpdates(sh, all.length);
  }
  listEmailsToRead(all, text);
  return fresh.length;
}

/** Collected even when no status word is in it, such as "you have not yet submitted your OnDemand interview". Claude decides what it is. */
const ABOUT_MINE = /\b(?:your|start your|submit(?:ted)? your|you to(?: an?)?) (?:[\w-]+ ){0,2}(?:application|interview|assessment)\b/i;
const UNCHECKED = 'Not checked yet';
const CHECK_STATUS = ['Offer', 'Interview', 'Online test', 'Test done', 'Info needed', 'Not submitted', 'Received', 'Rejected', 'Other'];

function inMailText(msg) {
  return inUntag(msg.getPlainBody() || msg.getBody()).replace(/[\w.#@:,>*\-\s\[\]="()]{1,80}\{[^{}]*:[^{}]*\}/g, ' ') // style rules some senders leave in the text
    .replace(/https?:\/\/\S{60,}/g, '[link]').replace(/\s+/g, ' ').trim();
}

/** Copy Claude's readings into the Updates rows. A row nobody has read says so and never asks for action. */
function foldChecks(rows) {
  const by = {}, today = inDay();
  let sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(IN.CHECK_TAB);
  if (!sh) { // all plain text: an ID such as 19e1234567890123 must not turn into a number
    sh = inSheet(IN.CHECK_TAB, IN.CHECK_HEAD, true);
    sh.getRange(1, 1, sh.getMaxRows(), IN.CHECK_HEAD.length).setNumberFormat('@');
  }
  if (sh.getLastRow() > 1) sh.getRange(2, 1, sh.getLastRow() - 1, IN.CHECK_HEAD.length).getDisplayValues().forEach(function (c) {
    if (c[0] && CHECK_STATUS.indexOf(c[3]) >= 0) by[c[0]] = c; // a later line for the same email wins
  });
  return rows.map(function (r) {
    const c = by[r[9]], out = r.slice();
    if (!c) { out[2] = UNCHECKED; out[3] = ''; out[10] = ''; out[11] = ''; return out; }
    const due = /^\d{4}-\d{2}-\d{2}$/.test(c[5]) ? c[5] : '';
    out[1] = inPlain(c[1], 80) || out[1];
    out[2] = c[3];
    out[3] = c[4] === 'yes' && !(due && due < today) ? 'yes' : ''; // past its deadline, nothing can be done any more
    out[6] = inPlain(c[6], 300);
    out[10] = due; out[11] = inPlain(c[7], 20) || today;
    return out;
  });
}

/** The full text of every email still to be read, so one look at this tab is enough to check them all. */
function listEmailsToRead(rows, text) {
  const sh = inSheet(IN.READ_TAB, IN.READ_HEAD, true), n = IN.READ_HEAD.length, start = Date.now();
  const old = inRows(sh, n);
  old.forEach(function (r) { if (r[4]) text[r[0]] = text[r[0]] || r[4]; });
  const out = rows.filter(function (r) { return r[2] === UNCHECKED; }).slice(0, 1500).map(function (r) {
    let t = text[r[9]] || '';
    if (!t && Date.now() - start < 200000) { try { t = inMailText(GmailApp.getMessageById(r[9])); } catch (err) { t = '(this email could not be opened)'; } }
    return [r[9], r[0], r[8], r[5], inPlain(t, 6000)];
  });
  if (old.length) sh.getRange(2, 1, old.length, n).clearContent();
  if (out.length) { const rng = sh.getRange(2, 1, out.length, n); rng.setNumberFormat('@'); rng.setValues(out); }
  return out.filter(function (r) { return !r[4]; }).length;
}

function inStyleUpdates(sh, rows) {
  const n = IN.UPD_HEAD.length, all = sh.getRange(2, 1, Math.max(rows, 1), n), col = function (c) { return sh.getRange(2, c, Math.max(rows, 1), 1); };
  sh.setConditionalFormatRules([
    SpreadsheetApp.newConditionalFormatRule().whenFormulaSatisfied('=$E2=TRUE').setFontColor('#9ca3af').setRanges([all]).build(),
    SpreadsheetApp.newConditionalFormatRule().whenTextEqualTo('Offer').setBackground('#86efac').setBold(true).setRanges([col(3)]).build(),
    SpreadsheetApp.newConditionalFormatRule().whenTextEqualTo('Interview').setBackground('#bbf7d0').setBold(true).setRanges([col(3)]).build(),
    SpreadsheetApp.newConditionalFormatRule().whenTextEqualTo('Online test').setBackground('#fde68a').setBold(true).setRanges([col(3)]).build(),
    SpreadsheetApp.newConditionalFormatRule().whenTextEqualTo('Info needed').setBackground('#fed7aa').setRanges([col(3)]).build(),
    SpreadsheetApp.newConditionalFormatRule().whenTextEqualTo('Rejected').setFontColor('#b91c1c').setRanges([col(3)]).build(),
    SpreadsheetApp.newConditionalFormatRule().whenTextEqualTo(UNCHECKED).setFontColor('#9ca3af').setRanges([col(3)]).build()
  ]);
  [140, 160, 110, 80, 50, 300, 380, 120, 160, 10].forEach(function (w, i) { sh.setColumnWidth(i + 1, w); });
  sh.setColumnWidth(11, 90); sh.setColumnWidth(12, 90);
  sh.hideColumns(10);
  if (!sh.getFilter()) sh.getRange(1, 1, Math.max(sh.getLastRow(), 2), n).createFilter();
}

/** Companies with any update (received, test, rejected...): you have applied there. */
function inUpdateCompanies() {
  const sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(IN.UPDATES_TAB), out = {};
  if (sh) inRows(sh, IN.UPD_HEAD.length).forEach(function (r) { if (r[1]) out[jfNorm(r[1])] = r[2]; });
  return out;
}

/* ---------------- 3. the daily digest ---------------- */
function inEsc(s) { return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'); }

function sendDigest() {
  const ss = SpreadsheetApp.getActiveSpreadsheet(), tz = ss.getSpreadsheetTimeZone();
  const props = PropertiesService.getScriptProperties();
  const since = props.getProperty('digestSince') || Utilities.formatDate(new Date(Date.now() - 864e5), tz, 'yyyy-MM-dd HH:mm');
  const now = Utilities.formatDate(new Date(), tz, 'yyyy-MM-dd HH:mm');
  // Updates
  try { readUpdates(); } catch (err) { Logger.log('readUpdates: ' + err); }
  const up = ss.getSheetByName(IN.UPDATES_TAB) ? inRows(ss.getSheetByName(IN.UPDATES_TAB), IN.UPD_HEAD.length) : [];
  const lately = Utilities.formatDate(new Date(Date.now() - 30 * 864e5), tz, 'yyyy-MM-dd');
  const todo = up.filter(function (r) { return r[3] === 'yes' && r[4] !== true && String(r[0]) >= lately; });
  const newUp = up.filter(function (r) { return String(r[0]) > since && r[3] !== 'yes'; });
  // New roles: ★ picks first seen since the last digest, not applied, UK/Canada first.
  const jf = ss.getSheetByName(JF.TAB), roles = [];
  if (jf && jf.getLastRow() > JF.HEADER_ROW) {
    const c = function (name) { return jfCol(name) - 1; };
    jf.getRange(JF.HEADER_ROW + 1, 1, jf.getLastRow() - JF.HEADER_ROW, JF.HEAD.length).getValues().forEach(function (r) {
      if (r[c('New')] === 'NEW' && r[c('★ Pick')] === '★' && r[c('Applied')] !== true && r[c('Applied at company')] !== 'yes') roles.push(r);
    });
    roles.sort(function (a, b) {
      const ua = /UK|CA/.test(a[c('Country')]) ? 0 : 1, ub = /UK|CA/.test(b[c('Country')]) ? 0 : 1;
      return ua - ub || (a[c('Login needed')] === 'no' ? 0 : 1) - (b[c('Login needed')] === 'no' ? 0 : 1);
    });
  }
  if (!todo.length && !newUp.length && !roles.length) { props.setProperty('digestSince', now); return 'nothing to send'; }

  const c = function (name) { return jfCol(name) - 1; };
  const link = function (u, t) { return '<a href="' + inEsc(u) + '">' + inEsc(t) + '</a>'; };
  let h = '<div style="font-family:Arial,sans-serif;font-size:14px;color:#111">';
  if (todo.length) {
    h += '<h3 style="margin:16px 0 6px">Needs action (' + todo.length + ')</h3><ul>';
    todo.forEach(function (r) { h += '<li><b>' + inEsc(r[2]) + '</b> · ' + inEsc(r[1]) + (r[10] ? ' · due ' + inEsc(r[10]) : '') + ' · ' + link(r[7], r[5]) + '<br><span style="color:#555">' + inEsc(r[6]) + '</span></li>'; });
    h += '</ul>';
  }
  if (newUp.length) {
    const groups = {};
    newUp.forEach(function (r) { (groups[r[2]] = groups[r[2]] || []).push(r); });
    h += '<h3 style="margin:16px 0 6px">Other updates</h3><ul>';
    Object.keys(groups).forEach(function (s) { h += '<li><b>' + inEsc(s) + ' (' + groups[s].length + '):</b> ' + groups[s].map(function (r) { return link(r[7], r[1] || r[5]); }).join(', ') + '</li>'; });
    h += '</ul>';
  }
  if (roles.length) {
    h += '<h3 style="margin:16px 0 6px">New roles to apply to (' + roles.length + ')</h3><table cellpadding="4" style="border-collapse:collapse;font-size:13px">';
    roles.slice(0, 60).forEach(function (r) {
      h += '<tr><td><b>' + inEsc(r[c('Company')]) + '</b></td><td>' + link(r[c('Apply link')], r[c('Role')]) + '</td><td>' + inEsc(r[c('Country')]) +
        '</td><td style="color:' + (r[c('Login needed')] === 'no' ? '#15803d' : '#b91c1c') + '">' + (r[c('Login needed')] === 'no' ? 'no login' : r[c('ATS')]) + '</td></tr>';
    });
    h += '</table>' + (roles.length > 60 ? '<p>…and ' + (roles.length - 60) + ' more in the sheet.</p>' : '');
  }
  h += '<p style="margin-top:18px">' + link(ss.getUrl(), 'Open the sheet') + ' · ' + link(IN.SITE, 'Job board') + '</p>' +
    '<p style="color:#888;font-size:12px">Sent by the Job Feed script in your Claude Jobs sheet. Tick Applied or Done in the sheet to drop a line from tomorrow\'s email.</p></div>';
  const subject = 'Daily job digest ' + Utilities.formatDate(new Date(), tz, 'd MMM') + ': ' +
    [todo.length ? todo.length + ' to do' : '', newUp.length ? newUp.length + ' updates' : '', roles.length ? roles.length + ' new picks' : ''].filter(String).join(', ');
  MailApp.sendEmail({to: Session.getEffectiveUser().getEmail(), subject: subject, htmlBody: h, name: 'Job Feed'});
  props.setProperty('digestSince', now);
  return subject;
}

/* ---------------- schedule ---------------- */
/** Every hour: read alert emails and company emails, then rebuild the Job Feed tab (which merges in the email roles). */
function hourlyJobFeed() {
  try { readJobEmails(); } catch (err) { Logger.log('readJobEmails: ' + err); }
  try { readUpdates(); } catch (err) { Logger.log('readUpdates: ' + err); }
  refreshJobFeed();
}

function setupInbox() {
  inSheet(IN.EMAIL_TAB, IN.EMAIL_HEAD, true);
  const sh = inSheet(IN.UPDATES_TAB, IN.UPD_HEAD, false);
  inStyleUpdates(sh, Math.max(sh.getLastRow() - 1, 1));
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (['refreshJobFeed', 'hourlyJobFeed', 'sendDigest'].indexOf(t.getHandlerFunction()) >= 0) ScriptApp.deleteTrigger(t);
  });
  ScriptApp.newTrigger('hourlyJobFeed').timeBased().everyHours(1).create();
  ScriptApp.newTrigger('sendDigest').timeBased().everyDays(1).atHour(IN.DIGEST_HOUR).create();
  const a = readJobEmails(), b = readUpdates();
  refreshJobFeed();
  Logger.log('Read ' + a + ' roles from alert emails and ' + b + ' company emails. Hourly refresh and a daily digest at ' + IN.DIGEST_HOUR + ':00 are on.');
}
