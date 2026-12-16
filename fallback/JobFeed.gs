/**
 * Job Feed tab: every role worth applying to, refreshed every hour, with filters. Needs no Claude.
 *
 * GitHub Actions builds the feed (fallback/feed.py, hourly) and publishes it on the repo's `job-feed` branch.
 * This script copies it into a "Job Feed" tab and keeps what you add by hand: the Applied tick box and My notes.
 * It also greys out companies already on your Applications tab, so you keep to one application per company.
 *
 * Setup (once, about 3 minutes): see fallback/RUNBOOK.md. In short: open the "Claude Jobs" sheet, Extensions >
 * Apps Script, add a file called JobFeed, paste this in, save, pick setupJobFeed in the toolbar and press Run.
 * It can also live in a brand-new spreadsheet: set TRACKER_ID below to the Claude Jobs sheet's id.
 *
 * Functions you can run from the editor:
 *   setupJobFeed            makes the tab, the slicers (filter buttons) and an hourly refresh. Safe to run again.
 *   refreshJobFeed          pulls the latest feed now.
 *   addJobFeedFilterViews   optional saved views (needs Services > Google Sheets API turned on).
 */
const JF = {
  FEED_URL: 'https://raw.githubusercontent.com/vpt-dev/claude-jobs/job-feed/feed.json',
  TAB: 'Job Feed',
  TRACKER_ID: '',            // '' = this spreadsheet. Otherwise the id of the sheet holding the Applications tab.
  APPLIED_TAB: 'Applications',
  HEADER_ROW: 2,             // row 1 holds the slicers
  HEAD: ['Applied', '★ Pick', 'New', 'Company', 'Role', 'Category', 'Type', 'Country', 'Locations', 'Fit', 'Why',
         'Posted', 'First seen', 'Deadline', 'Big name', 'Pay', 'ATS', 'Login needed', 'Apply link',
         'Applied at company', 'My notes', 'Sources', 'ID'],
  FROM_FEED: {'★ Pick': 'pick', 'New': 'new', 'Company': 'company', 'Role': 'role', 'Category': 'category', 'Type': 'type',
              'Country': 'countries', 'Locations': 'locations', 'Fit': 'fit', 'Why': 'fit_note', 'Posted': 'posted',
              'First seen': 'first_seen', 'Deadline': 'deadline', 'Big name': 'big_name', 'Pay': 'pay', 'ATS': 'ats',
              'Login needed': 'login', 'Apply link': 'link', 'Sources': 'sources', 'ID': 'id'},
  WIDTHS: {'Applied': 70, '★ Pick': 55, 'New': 50, 'Company': 170, 'Role': 300, 'Category': 95, 'Type': 85, 'Country': 70,
           'Locations': 180, 'Fit': 75, 'Why': 220, 'Posted': 90, 'First seen': 90, 'Deadline': 90, 'Big name': 80,
           'Pay': 110, 'ATS': 110, 'Login needed': 70, 'Apply link': 260, 'Applied at company': 90, 'My notes': 200,
           'Sources': 140, 'ID': 100},
  SLICERS: [['★ Pick', ''], ['New', ''], ['Country', ''], ['Category', ''], ['Fit', ''], ['Login needed', ''],
            ['Applied', 'TRUE'], ['Applied at company', 'yes']]   // [column, value hidden by default]
};

function jfCol(name) { return JF.HEAD.indexOf(name) + 1; }
function jfNorm(s) { return String(s || '').toLowerCase().replace(/&/g, 'and').replace(/\b(inc|llc|ltd|limited|plc|corp|corporation|co|group|technologies|technology|se|ag|gmbh|sa|nv|bv)\b/g, '').replace(/[^a-z0-9]/g, ''); }
// Text from a job listing must never be read as a formula.
function jfPlain(v) { return String(v == null ? '' : v).replace(/[\r\n\t]+/g, ' ').replace(/^[=+@\-]+/, '').slice(0, 500); }

function setupJobFeed() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sh = ss.getSheetByName(JF.TAB) || ss.insertSheet(JF.TAB);
  const n = JF.HEAD.length, h = JF.HEADER_ROW;
  if (sh.getMaxColumns() < n + 1) sh.insertColumnsAfter(sh.getMaxColumns(), n + 1 - sh.getMaxColumns());
  sh.getRange(h, 1, 1, n).setValues([JF.HEAD]).setFontWeight('bold').setBackground('#1f2937').setFontColor('#ffffff').setWrap(true);
  sh.setRowHeight(1, 64);
  sh.setFrozenRows(h);
  sh.setFrozenColumns(jfCol('Role'));
  JF.HEAD.forEach(function (name, i) { sh.setColumnWidth(i + 1, JF.WIDTHS[name] || 100); });
  sh.hideColumns(jfCol('ID'));

  // Colours that follow the data, whatever order the rows are in.
  const all = sh.getRange(h + 1, 1, Math.max(sh.getMaxRows() - h, 1), n);
  const L = function (name) { return String.fromCharCode(64 + jfCol(name)); };  // column letter (all columns are within A-Z)
  const r0 = h + 1;
  const rules = [
    SpreadsheetApp.newConditionalFormatRule().whenFormulaSatisfied('=$' + L('Applied') + r0 + '=TRUE')
      .setFontColor('#9ca3af').setStrikethrough(true).setRanges([all]).build(),
    SpreadsheetApp.newConditionalFormatRule().whenFormulaSatisfied('=$' + L('Applied at company') + r0 + '="yes"')
      .setFontColor('#9ca3af').setRanges([all]).build(),
    SpreadsheetApp.newConditionalFormatRule().whenTextEqualTo('NEW').setBackground('#fef08a').setBold(true)
      .setRanges([sh.getRange(r0, jfCol('New'), all.getNumRows(), 1)]).build(),
    SpreadsheetApp.newConditionalFormatRule().whenFormulaSatisfied('=$' + L('★ Pick') + r0 + '="★"').setBold(true)
      .setRanges([sh.getRange(r0, jfCol('Company'), all.getNumRows(), 2)]).build(),
    SpreadsheetApp.newConditionalFormatRule().whenTextEqualTo('Match').setBackground('#bbf7d0')
      .setRanges([sh.getRange(r0, jfCol('Fit'), all.getNumRows(), 1)]).build(),
    SpreadsheetApp.newConditionalFormatRule().whenTextEqualTo('Maybe').setBackground('#fde68a')
      .setRanges([sh.getRange(r0, jfCol('Fit'), all.getNumRows(), 1)]).build(),
    SpreadsheetApp.newConditionalFormatRule().whenTextEqualTo('yes').setFontColor('#b91c1c')
      .setRanges([sh.getRange(r0, jfCol('Login needed'), all.getNumRows(), 1)]).build(),
    SpreadsheetApp.newConditionalFormatRule().whenTextEqualTo('no').setFontColor('#15803d')
      .setRanges([sh.getRange(r0, jfCol('Login needed'), all.getNumRows(), 1)]).build()
  ];
  sh.setConditionalFormatRules(rules);

  refreshJobFeed();

  // Slicers: the filter buttons along the top. Click one, tick what to show.
  jfSlicers(sh, jfDataRange(sh), true);

  ss.setActiveSheet(sh);
  // Inbox.gs (alert emails, company updates, daily digest) sets the hourly refresh up together with its own.
  if (typeof setupInbox === 'function') { setupInbox(); ss.setActiveSheet(sh); return; }
  ScriptApp.getProjectTriggers().forEach(function (t) { if (t.getHandlerFunction() === 'refreshJobFeed') ScriptApp.deleteTrigger(t); });
  ScriptApp.newTrigger('refreshJobFeed').timeBased().everyHours(1).create();
  Logger.log('Job Feed is set up and refreshes every hour.');
}

// Puts the slicers on `range`. Slicers on one sheet must all cover the same rows, so moving them one at a time
// fails ("Two slicers can either have zero or all common rows"): remove them all and add them back, keeping
// whatever each one was filtering unless `fresh` (setup) asks for the defaults.
function jfSlicers(sh, range, fresh) {
  const old = sh.getSlicers(), want = range.getA1Notation();
  if (!fresh && old.length === JF.SLICERS.length && old.every(function (s) { return s.getRange().getA1Notation() === want; })) return;
  const kept = {};
  old.forEach(function (s) { if (!fresh) kept[s.getTitle()] = s.getFilterCriteria(); s.remove(); });
  JF.SLICERS.forEach(function (pair, i) {
    const s = sh.insertSlicer(range, 1, 1, 8 + i * 158, 4);
    s.setTitle(pair[0]);
    const c = pair[0] in kept ? kept[pair[0]] :
      (pair[1] ? SpreadsheetApp.newFilterCriteria().setHiddenValues([pair[1]]).build() : null);
    s.setColumnFilterCriteria(jfCol(pair[0]), c);
  });
}

function jfDataRange(sh) {
  const last = Math.max(sh.getLastRow(), JF.HEADER_ROW + 1);
  return sh.getRange(JF.HEADER_ROW, 1, last - JF.HEADER_ROW + 1, JF.HEAD.length);
}

function jfAppliedCompanies() {
  const out = {};
  try {
    const ss = JF.TRACKER_ID ? SpreadsheetApp.openById(JF.TRACKER_ID) : SpreadsheetApp.getActiveSpreadsheet();
    const sh = ss.getSheetByName(JF.APPLIED_TAB);
    if (!sh || sh.getLastRow() < 2) return out;
    const head = sh.getRange(1, 1, 1, sh.getLastColumn()).getDisplayValues()[0];
    const ci = Math.max(head.indexOf('Company'), 0), si = head.indexOf('Status');
    sh.getRange(2, 1, sh.getLastRow() - 1, sh.getLastColumn()).getDisplayValues().forEach(function (r) {
      const status = si >= 0 ? r[si] : '';
      if (r[ci] && status !== 'Saved' && status !== 'Not interested') out[jfNorm(r[ci])] = true;
    });
  } catch (err) { Logger.log('Could not read the Applications tab: ' + err); }
  return out;
}

function refreshJobFeed() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sh = ss.getSheetByName(JF.TAB);
  if (!sh) throw new Error('Run setupJobFeed first.');
  const res = UrlFetchApp.fetch(JF.FEED_URL + '?t=' + Date.now(), {muteHttpExceptions: true});
  if (res.getResponseCode() !== 200) throw new Error('Feed not reachable (' + res.getResponseCode() + '). The sheet was left as it was.');
  const feed = JSON.parse(res.getContentText());
  if (!feed.data || feed.data.length < 20) throw new Error('Feed looked empty, so the sheet was left as it was.');
  const fi = {}; feed.columns.forEach(function (c, i) { fi[c] = i; });

  const n = JF.HEAD.length, h = JF.HEADER_ROW, last = sh.getLastRow();
  const iId = jfCol('ID') - 1, iApplied = jfCol('Applied') - 1, iNotes = jfCol('My notes') - 1;
  // What you added by hand, by role id.
  const mine = {}, oldRows = last > h ? sh.getRange(h + 1, 1, last - h, n).getValues() : [];
  oldRows.forEach(function (r) { if (r[iId] && (r[iApplied] === true || r[iNotes])) mine[r[iId]] = r; });

  const applied = jfAppliedCompanies();
  if (typeof inUpdateCompanies === 'function') { const u = inUpdateCompanies(); Object.keys(u).forEach(function (k) { applied[k] = true; }); }
  const ticked = {};
  Object.keys(mine).forEach(function (id) { if (mine[id][iApplied] === true) ticked[jfNorm(mine[id][jfCol('Company') - 1])] = true; });

  const seen = {}, table = [];
  feed.data.forEach(function (d) {
    const row = JF.HEAD.map(function (name) { const k = JF.FROM_FEED[name]; return k ? jfPlain(d[fi[k]]) : ''; });
    const id = row[iId], m = mine[id];
    row[iApplied] = m ? m[iApplied] === true : false;
    row[iNotes] = m ? m[iNotes] : '';
    const c = jfNorm(row[jfCol('Company') - 1]);
    row[jfCol('Applied at company') - 1] = (applied[c] || ticked[c]) ? 'yes' : '';
    seen[id] = true;
    table.push(row);
  });
  // Roles from job-alert emails (Inbox.gs) that the feed does not already have. A company with no ★ pick in the
  // feed gets one from its best email role (software first).
  if (typeof inEmailRoles === 'function') {
    const iCo = jfCol('Company') - 1, iRole = jfCol('Role') - 1, iPick = jfCol('★ Pick') - 1, have = {}, picked = {};
    table.forEach(function (r) { have[jfNorm(r[iCo]) + '|' + jfNorm(r[iRole])] = true; if (r[iPick]) picked[jfNorm(r[iCo])] = true; });
    inEmailRoles().sort(function (a, b) { return (a.category === 'Software' ? 0 : 1) - (b.category === 'Software' ? 0 : 1); }).forEach(function (d) {
      const k = jfNorm(d.company) + '|' + jfNorm(d.role);
      if (have[k] || seen[d.id]) return;
      have[k] = true;
      const c = jfNorm(d.company);
      if (!picked[c]) { d.pick = '★'; picked[c] = true; }
      const row = JF.HEAD.map(function (name) { const f = JF.FROM_FEED[name]; return f ? jfPlain(d[f]) : ''; });
      const m = mine[d.id];
      row[iApplied] = m ? m[iApplied] === true : false;
      row[iNotes] = m ? m[iNotes] : '';
      row[jfCol('Applied at company') - 1] = (applied[c] || ticked[c]) ? 'yes' : '';
      seen[d.id] = true;
      table.push(row);
    });
  }
  // Rows you ticked or wrote on stay, even after the role leaves the feed.
  Object.keys(mine).forEach(function (id) {
    if (seen[id]) return;
    const r = mine[id].slice(); r[jfCol('New') - 1] = 'gone'; table.push(r);
  });

  if (last > h) sh.getRange(h + 1, 1, last - h, n).clearContent();
  if (sh.getMaxRows() < h + table.length + 5) sh.insertRowsAfter(sh.getMaxRows(), h + table.length + 5 - sh.getMaxRows());
  const body = sh.getRange(h + 1, 1, table.length, n);
  body.setNumberFormat('@');
  sh.getRange(h + 1, iApplied + 1, table.length, 1).setNumberFormat('General').insertCheckboxes();
  body.setValues(table);
  const extra = last - (h + table.length);
  if (extra > 0) sh.getRange(h + table.length + 1, iApplied + 1, extra, 1).removeCheckboxes();

  const range = jfDataRange(sh);
  jfSlicers(sh, range, false);
  sh.getRange(1, n + 1).setValue('Updated ' + Utilities.formatDate(new Date(), ss.getSpreadsheetTimeZone(), 'd MMM HH:mm') +
    ' · ' + feed.rows + ' roles, ' + feed.picks + ' companies · feed built ' + feed.generated);
  return table.length;
}

/* Optional: saved filter views (Data > Filter views). Needs Services (+) > Google Sheets API in this editor. */
function addJobFeedFilterViews() {
  if (typeof Sheets === 'undefined') throw new Error('In the Apps Script editor, click Services (+), add "Google Sheets API", then run this again.');
  const ss = SpreadsheetApp.getActiveSpreadsheet(), sh = ss.getSheetByName(JF.TAB);
  const id = sh.getSheetId(), rows = Math.max(sh.getMaxRows(), 8000);
  const col = function (name) { return String(jfCol(name) - 1); };
  const hide = function (vals) { return {hiddenValues: vals}; };
  const views = [
    ['1. Apply next (UK & Canada, one per company)', {[col('★ Pick')]: hide(['']), [col('Applied')]: hide(['TRUE']),
      [col('Applied at company')]: hide(['yes']), [col('Country')]: {condition: {type: 'CUSTOM_FORMULA',
        values: [{userEnteredValue: '=REGEXMATCH($' + String.fromCharCode(64 + jfCol('Country')) + (JF.HEADER_ROW + 1) + ', "UK|CA|\\?\\?")'}]}}}],
    ['2. New in the last 2 days', {[col('New')]: hide(['', 'gone']), [col('Applied')]: hide(['TRUE'])}],
    ['3. Quick ones (no login needed)', {[col('Login needed')]: hide(['yes', 'maybe']), [col('Applied')]: hide(['TRUE']),
      [col('Applied at company')]: hide(['yes'])}],
    ['4. US software, one per company', {[col('★ Pick')]: hide(['']), [col('Country')]: {condition: {type: 'TEXT_CONTAINS', values: [{userEnteredValue: 'US'}]}},
      [col('Applied at company')]: hide(['yes'])}],
    ['5. Closing soon', {[col('Deadline')]: {condition: {type: 'NOT_BLANK'}}, [col('Applied')]: hide(['TRUE'])}]
  ];
  const existing = (Sheets.Spreadsheets.get(ss.getId(), {fields: 'sheets(properties.sheetId,filterViews(filterViewId,title))'}).sheets
    .filter(function (s) { return s.properties.sheetId === id; })[0] || {}).filterViews || [];
  const reqs = existing.filter(function (v) { return /^\d\. /.test(v.title); }).map(function (v) { return {deleteFilterView: {filterId: v.filterViewId}}; });
  views.forEach(function (v) {
    const fv = {title: v[0], range: {sheetId: id, startRowIndex: JF.HEADER_ROW - 1, endRowIndex: rows, startColumnIndex: 0, endColumnIndex: JF.HEAD.length},
                criteria: v[1]};
    if (/Closing/.test(v[0])) fv.sortSpecs = [{dimensionIndex: jfCol('Deadline') - 1, sortOrder: 'ASCENDING'}];
    reqs.push({addFilterView: {filter: fv}});
  });
  Sheets.Spreadsheets.batchUpdate({requests: reqs}, ss.getId());
  Logger.log('Added ' + views.length + ' filter views: Data > Filter views.');
}
