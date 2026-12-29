// Checks that fallback/Inbox.gs never turns keywords into a status. Usage: node tests/test_inbox.js
const fs = require('fs'), path = require('path'), vm = require('vm');
const src = fs.readFileSync(path.join(__dirname, '..', 'fallback', 'Inbox.gs'), 'utf8');
const tabs = {};
function sheet(name) {
  const g = []; const cell = (r, c) => (g[r - 1] || [])[c - 1] ?? '';
  const chain = r => new Proxy(r, {get: (t, k) => k in t ? t[k] : () => chain(r)});
  const sh = {g, getMaxRows: () => 1000, getLastRow: () => { let n = g.length; while (n && !(g[n - 1] || []).some(x => x !== '' && x !== undefined)) n--; return n; },
    getRange: (r, c, h = 1, w = 1) => { const read = () => Array.from({length: h}, (_, i) => Array.from({length: w}, (_, j) => cell(r + i, c + j)));
      return chain({getValues: read, getDisplayValues: () => read().map(x => x.map(String)),
        setValues: v => { v.forEach((row, i) => { g[r - 1 + i] = g[r - 1 + i] || []; row.forEach((x, j) => { g[r - 1 + i][c - 1 + j] = x; }); }); return chain({}); },
        clearContent: () => { for (let i = 0; i < h; i++) for (let j = 0; j < w; j++) if (g[r - 1 + i]) g[r - 1 + i][c - 1 + j] = ''; }}); }};
  return tabs[name] = new Proxy(sh, {get: (t, k) => k in t ? t[k] : () => null});
}
const ss = {getSheetByName: n => tabs[n] || null, insertSheet: sheet, getSpreadsheetTimeZone: () => 'UTC'};
const rule = () => { const p = new Proxy({}, {get: () => () => p}); return p; };
const msg = (id, subject, body, day) => ({getId: () => id, getFrom: () => 'Acme Careers <jobs@acme.com>', getSubject: () => subject, getDate: () => new Date(day), getPlainBody: () => body});
const mails = [msg('19e1000000000001', 'Thank you for applying to Acme', 'We received your application. If you are shortlisted we will invite you to an interview.', '2026-12-20'),
  msg('19e1000000000002', 'Your application to Acme', 'You are invited to complete an online assessment by 3 January.', '2026-12-21'),
  msg('19e1000000000003', 'Your application to Acme', 'Unfortunately we cannot reply to everyone. We received your application.', '2026-12-22'),
  msg('19e1000000000004', 'Your application to Acme', 'You are invited to complete a test.', '2026-12-01')];
const ctx = {SpreadsheetApp: {getActiveSpreadsheet: () => ss, newConditionalFormatRule: rule}, Logger: {log: () => {}}, console,
  GmailApp: {search: () => [{getMessages: () => mails, getId: () => 'thread'}], getMessageById: id => mails.find(m => m.getId() === id)},
  Utilities: {formatDate: (d, tz, f) => d.toISOString().slice(0, f.length > 10 ? 16 : 10).replace('T', ' ')}};
vm.createContext(ctx); vm.runInContext(src, ctx);
let fails = 0; const check = (ok, name) => { console.log((ok ? 'ok   ' : 'FAIL ') + name); if (!ok) fails++; };
const rows = () => Object.fromEntries(tabs.Updates.g.slice(1).filter(r => r[9]).map(r => [r[9].slice(-1), r]));
const toRead = () => tabs['Emails to read'].g.slice(1).filter(r => r[0]);
check(ctx.readUpdates() === 4, 'four emails collected');
check(Object.values(rows()).every(r => r[2] === 'Not checked yet' && r[3] === ''), 'nothing has a status or an action before it is read');
check(toRead().length === 4 && toRead().every(r => r[4].length > 20), 'their text waits in Emails to read');
const add = (...r) => { const g = tabs['Email checks'].g; g[tabs['Email checks'].getLastRow()] = r; };
add('19e1000000000001', 'Acme', 'SWE', 'Received', '', '', 'They have it.', '2026-12-29');
add('19e1000000000002', 'Acme', 'SWE', 'Online test', 'yes', '2099-01-03', 'Test invitation.', '2026-12-29');
add('19e1000000000004', 'Acme', 'SWE', 'Online test', 'yes', '2026-12-08', 'Test invitation.', '2026-12-29');
check(ctx.readUpdates() === 0, 'nothing is collected twice');
let r = rows();
check(r[1][2] === 'Received' && r[1][3] === '', 'a received note is only received');
check(r[2][2] === 'Online test' && r[2][3] === 'yes' && r[2][10] === '2099-01-03', 'a real test asks for action, with its deadline');
check(r[4][2] === 'Online test' && r[4][3] === '', 'a test past its deadline no longer asks');
check(r[3][2] === 'Not checked yet' && toRead().length === 1, 'an unread email stays unread');
add('19e1000000000002', 'Acme', 'SWE', 'Test done', '', '', 'Taken.', '2026-12-30');
add('19e1000000000003', 'Acme', 'SWE', 'Interview maybe', 'yes', '', '', '2026-12-30');
ctx.readUpdates(); r = rows();
check(r[2][2] === 'Test done' && r[2][3] === '', 'a later line corrects an earlier one');
check(r[3][2] === 'Not checked yet' && r[3][3] === '', 'a status that is not on the list is ignored');
mails.push(msg('19e1000000000005', 'Reminder: Acme graduate opportunity', 'You have not yet submitted your OnDemand interview for the graduate role.', '2026-12-28'),
  msg('19e1000000000006', 'Winter sale', 'Our biggest sale of the year.', '2026-12-28'));
check(ctx.readUpdates() === 1 && rows()[5], 'a reminder with no status word in it is still collected, a newsletter is not');
process.exit(fails ? 1 : 0);
