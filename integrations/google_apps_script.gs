// Standalone Google Apps Script. Keep this project and its spreadsheet private.
// Script property DEXCOM_SYNC_TOKEN must be set before setup. No keys in Git.
const API_URL = 'https://bloodsuger.vercel.app/api/v1/readings';
const MAX_AGE_MS = 15 * 60 * 1000; // Technical freshness only.
const HEADERS = ['Measured UTC', 'Glucose (mg/dL)', 'Trend', 'Imported UTC'];

function setupDexcomSync() {
  const props = PropertiesService.getScriptProperties();
  if ((props.getProperty('DEXCOM_SYNC_TOKEN') || '').length < 32) {
    throw new Error('Set DEXCOM_SYNC_TOKEN in project Script Properties first.');
  }
  let book;
  const id = props.getProperty('SPREADSHEET_ID');
  if (id) {
    book = SpreadsheetApp.openById(id);
  } else {
    book = SpreadsheetApp.create('Dexcom Live Data');
    props.setProperty('SPREADSHEET_ID', book.getId());
    book.getSheets()[0].setName('Readings');
  }
  book.setSpreadsheetTimeZone('Etc/UTC');
  const history = book.getSheetByName('Readings') || book.insertSheet('Readings');
  if (!history.getLastRow()) history.appendRow(HEADERS);
  history.setFrozenRows(1);
  history.getRange('A:A').setNumberFormat('@');
  history.getRange('C:D').setNumberFormat('@');
  history.setColumnWidths(1, 4, 180);
  const latest = book.getSheetByName('Latest') || book.insertSheet('Latest', 0);
  latest.getRange('A1:B1').setValues([['Field', 'Value']]);
  latest.setFrozenRows(1);
  latest.getRange('B:B').setNumberFormat('@');
  latest.setColumnWidths(1, 2, 240);
  // Only after initial successful sync, install a single trigger.
  syncDexcom();
  ScriptApp.getProjectTriggers()
    .filter(t => t.getHandlerFunction() === 'syncDexcom')
    .forEach(t => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger('syncDexcom').timeBased().everyMinutes(5).create();
  console.log('Private spreadsheet: ' + book.getUrl());
}

function syncDexcom() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(1000)) return;
  let latestSheet;
  try {
    const props = PropertiesService.getScriptProperties();
    const token = props.getProperty('DEXCOM_SYNC_TOKEN');
    if (!token || token.length < 32) throw new Error('Missing or invalid sync token');
    const book = SpreadsheetApp.openById(props.getProperty('SPREADSHEET_ID'));
    latestSheet = book.getSheetByName('Latest');
    const history = book.getSheetByName('Readings');
    const res = UrlFetchApp.fetch(API_URL, {
      method: 'get',
      headers: { Authorization: 'Bearer ' + token },
      followRedirects: false,
      muteHttpExceptions: true
    });
    if (res.getResponseCode() !== 200) throw new Error('Source request failed');
    const payload = JSON.parse(res.getContentText());
    if (!Array.isArray(payload.readings)) throw new Error('Invalid response');
    const now = Date.now();
    const imported = new Date(now).toISOString();
    // The server returns a rolling 24h window. Compare against up to 600
    // recent saved rows, including retries and late arrivals.
    const count = history.getLastRow() - 1;
    const scan = Math.min(count, 600);
    const existing = new Set(scan > 0
      ? history.getRange(count + 2 - scan, 1, scan, 1).getValues()
        .map(r => String(r[0]))
      : []);
    const valid = payload.readings.map(r => {
      const stamp = Date.parse(r.measured_at);
      if (!Number.isFinite(stamp) || stamp > now ||
          !Number.isInteger(r.glucose_mg_dl) || r.glucose_mg_dl <= 0 ||
          typeof r.trend !== 'string' || !/^[a-zA-Z0-9 _-]{1,80}$/.test(r.trend)) {
        throw new Error('Invalid reading');
      }
      return { stamp, utc: new Date(stamp).toISOString(), glucose: r.glucose_mg_dl, trend: r.trend };
    }).sort((a,b) => a.stamp-b.stamp);
    const rows = [];
    for (const r of valid) {
      if (!existing.has(r.utc)) {
        rows.push([r.utc, r.glucose, r.trend, imported]);
        existing.add(r.utc);
      }
    }
    if (rows.length) {
      const first = history.getLastRow()+1;
      const required = first + rows.length - 1;
      if (required > history.getMaxRows()) {
        history.insertRowsAfter(history.getMaxRows(), required - history.getMaxRows());
      }
      history.getRange(first, 1, rows.length, 4).setValues(rows);
    }
    const current = valid.length ? valid[valid.length-1] : null;
    const age = current ? now-current.stamp : null;
    const fresh = current && age >= 0 && age <= MAX_AGE_MS && payload.fresh === true;
    latestSheet.getRange('A2:B8').setValues([
      ['Sync UTC', imported],
      ['Data status', fresh ? 'RECENT' : (current ? 'STALE' : 'NO DATA')],
      ['Measured UTC', current ? current.utc : ''],
      ['Glucose (mg/dL)', current ? current.glucose : ''],
      ['Trend', current ? current.trend : ''],
      ['Age (seconds) at sync', current ? Math.round(age/1000) : ''],
      ['Note', 'Check measurement time when reading. Not a medical alert.']
    ]);
  } catch (e) {
    if (latestSheet) latestSheet.getRange('A2:B8').setValues([
      ['Sync UTC', new Date().toISOString()],
      ['Data status', 'ERROR'],
      ['Measured UTC', ''], ['Glucose (mg/dL)', ''], ['Trend', ''],
      ['Age (seconds) at sync', ''], ['Note', 'Check Dexcom directly.']
    ]);
    throw new Error('Dexcom sync failed; check configuration and source availability.');
  } finally {
    lock.releaseLock();
  }
}
