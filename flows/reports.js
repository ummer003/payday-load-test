import { check } from 'k6';
import { Trend, Rate } from 'k6/metrics';
import { timed, think } from '../lib/measure.js';

// Reports page: open a report from the catalogue, fill its dates, click "Run Report" and time it until the dialog
// says "Report is ready". Steps follow pw/tools/guide_check/item17/test_g7_reports.py.
// Every run is stored in the "Recent Runs" panel and expires by itself after 30 days (no cleanup step needed);
// the number of runs a test creates is passes x reports below. Output format is left on its default (PDF).
export const reportTime = new Trend('report_ms', true);
export const reportOk = new Rate('report_ok');

// [catalogue name, kind of date fields]: 'range' = "... From" + "... To", 'asof' = one "As Of" field
const REPORTS = [
  ["Employer tax + workers' comp margin", 'range', 'margin'],
  ['General-ledger payroll journal', 'range', 'gl-journal'],
  ['Invoice register (issued)', 'range', 'invoice-register'],
  ['Check and direct-deposit register', 'range', 'check-register'],
  ['Outstanding checks (as of)', 'asof', 'outstanding-checks'],
];
// the third value is a short tag for the metrics (report_ms{report:margin}) - thresholds cannot use names with spaces / quotes
const DIALOG = '//*[@role="dialog"]';
const RUN_LIMIT_MS = __ENV.REPORT_LIMIT_S ? parseInt(__ENV.REPORT_LIMIT_S, 10) * 1000 : 2 * 60 * 1000;

async function count(page, xp) {
  try { return await page.locator(xp).count(); } catch (e) { return 0; }
}

async function waitVisible(page, xp, ms) {
  try { await page.locator(xp).first().waitFor({ state: 'visible', timeout: ms }); return true; } catch (e) { return false; }
}

// the date field of a label: the first input after the label text (the field is read-only, a calendar opens)
async function pickDay(page, label, day) {
  const field = `(${DIALOG}//label[starts-with(normalize-space(.), "${label}")]/following::input[1])[1]`;
  await page.locator(field).click();
  await page.waitForTimeout(700);
  // the calendar is the last dialog; day 1 is the first cell showing "1" (earlier cells are the previous month's tail)
  const ok = await page.evaluate((d) => {
    const dlgs = document.querySelectorAll('[role="dialog"]');
    const cal = dlgs[dlgs.length - 1];
    const btns = Array.from(cal.querySelectorAll('button'));
    const first = btns.findIndex((b) => b.textContent.trim() === '1');
    if (first < 0) return false;
    btns[first + d - 1].click();
    return true;
  }, day);
  await page.waitForTimeout(400);
  // some pickers need Done
  await page.evaluate(() => {
    const dlgs = document.querySelectorAll('[role="dialog"]');
    const done = Array.from(dlgs[dlgs.length - 1].querySelectorAll('button')).find((b) => b.textContent.trim() === 'Done');
    if (done) done.click();
  });
  await page.waitForTimeout(400);
  return ok;
}

export async function runOne(page, name, kind, key) {
  const card = `(//main//*[starts-with(normalize-space(text()), "${name}")])[1]`; // some titles carry a suffix, e.g. "... (payment instruments)"
  if (!(await waitVisible(page, card, 15000))) { console.warn(`report "${name}": not found in the catalogue`); reportOk.add(false, { report: key }); return false; }
  await page.locator(card).click();
  if (!(await waitVisible(page, `${DIALOG}//button[normalize-space(.)="Run Report"]`, 15000))) {
    console.warn(`report "${name}": no Run Report button`); reportOk.add(false, { report: key }); return false;
  }
  let datesOk = true;
  if (kind === 'range') {
    const a = (await pickDay(page, 'Date From', 1).catch(() => false)) || (await pickDay(page, 'Pay Date From', 1).catch(() => false));
    const b = (await pickDay(page, 'Date To', 10).catch(() => false)) || (await pickDay(page, 'Pay Date To', 10).catch(() => false));
    datesOk = a && b;
  } else {
    datesOk = await pickDay(page, 'As Of', 10).catch(() => false);
  }
  if (!datesOk) console.warn(`report "${name}": could not set the dates`);

  const start = Date.now();
  let ok = false;
  try {
    await page.locator(`${DIALOG}//button[normalize-space(.)="Run Report"]`).last().click();
    while (Date.now() - start < RUN_LIMIT_MS) {
      if ((await count(page, '//*[contains(normalize-space(.), "Report is ready")]')) > 0) { ok = true; break; }
      await page.waitForTimeout(500);
    }
    if (!ok) {
      let shown = '';
      try { shown = ((await page.locator(DIALOG).last().textContent()) || '').replace(/\s+/g, ' ').slice(0, 400); } catch (e) { /* ignore */ }
      console.warn(`report "${name}": not ready after ${RUN_LIMIT_MS / 1000} s; dialog says: ${shown}`);
      if (__ENV.OUT_DIR) {
        try { await page.screenshot({ path: `${__ENV.OUT_DIR}/report-not-ready-${Date.now()}.png`, fullPage: true }); } catch (e) { /* ignore */ }
      }
    }
  } catch (e) {
    console.warn(`report "${name}": ${e}`);
  }
  reportTime.add(Date.now() - start, { report: key, ok: String(ok && datesOk) });
  reportOk.add(ok && datesOk, { report: key });
  check(ok && datesOk, { [`report "${name}" ready`]: (v) => v });

  // close the dialog: "Close" after a finished run, "Cancel" otherwise, and "Close (runs in background)" while the report is
  // still Queued/Running (seen in the 19 Dec soak: the old exact-text match missed it, the dialog stayed open, the next click
  // was blocked and the whole user session ended). The report itself is already counted above (ready or not).
  const closeBtn = `${DIALOG}//button[starts-with(normalize-space(.), "Close") or normalize-space(.)="Cancel"]`;
  try {
    if (await count(page, closeBtn)) await page.locator(closeBtn).last().click({ timeout: 5000 });
  } catch (e) { /* handled by ensureClosed below */ }
  await page.waitForTimeout(800);
  return ok;
}

export async function ensureOpenReportsPage(page, env) {
  await page.goto(`${env.baseUrl}/reports`);
  await waitVisible(page, 'text=Reports Catalogue', 30000);
  await page.waitForTimeout(2000);
}

// make sure no dialog is left over before the next report: try Escape, then reload the Reports page.
async function ensureClosed(page, env) {
  if (!(await count(page, DIALOG))) return;
  try { await page.keyboard.press('Escape'); } catch (e) { /* ignore */ }
  await page.waitForTimeout(800);
  if (!(await count(page, DIALOG))) return;
  console.warn('reports: a dialog was still open after Close; reloading the Reports page');
  try {
    await page.goto(`${env.baseUrl}/reports`);
    await waitVisible(page, 'text=Reports Catalogue', 30000);
    await page.waitForTimeout(2000);
  } catch (e) { console.warn(`reports: reload failed: ${e}`); }
}

export async function reportsFlow(page, env) {
  const opened = await timed(page, 'reports_page', () => page.goto(`${env.baseUrl}/reports`), 'text=Reports Catalogue');
  if (!opened) {
    // none of the reports could be tried: each counts as failed (otherwise the report ok-rate would judge nothing)
    for (const [, , key] of REPORTS) reportOk.add(false, { report: key });
    check(false, { 'reports page opened': (v) => v });
    return false;
  }
  await page.waitForTimeout(2000);
  for (const [name, kind, key] of REPORTS) {
    // a report that cannot be run (not found, click blocked) counts as FAILED (report_ok) but never ends the user's session
    try {
      await runOne(page, name, kind, key);
    } catch (e) {
      console.warn(`report "${name}": ${e}`);
      reportOk.add(false, { report: key });
      check(false, { [`report "${name}" ready`]: (v) => v });
    }
    await ensureClosed(page, env);
    await think(page);
  }
  return true;
}
