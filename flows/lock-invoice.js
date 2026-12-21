import { check } from 'k6';
import { Trend, Rate } from 'k6/metrics';
import { timed, think } from '../lib/measure.js';

// One full cycle on a project's pay period, with a FRESH run every pass (steps follow pw/flows/payroll.py):
//   find the project's Draft run for the period (or create one) > Calculate > Lock Run > Generate Invoice (draft) > Void Run
// The void is what makes the next pass possible (a locked run can't be unlocked or deleted, but the same period can then
// get a new run). Every pass therefore leaves ONE Voided run + ONE draft invoice behind; they can't be deleted.
// The period needs timecards (data/lockruns.local.json lists project + period per virtual user).
export const stepTime = new Trend('lockinv_step_ms', true);
export const stepOk = new Rate('lockinv_step_ok');
export const cycleOk = new Rate('lockinv_cycle_ok');
// A caller can pass its own metric set (big-run.js does, so big-project timings are not judged by the small-project limits).
const DEFAULT_METRICS = { stepTime, stepOk, cycleOk };
let M = DEFAULT_METRICS;

const DIALOG = '//*[@role="dialog"]';
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const CALC_LIMIT_MS = 7 * 60 * 1000;
const RELOAD_EVERY_MS = 30 * 1000;
const BUSY = ['Re-Calculating', 'Queued', 'Calculating'];

async function count(page, xp) {
  try { return await page.locator(xp).count(); } catch (e) { return 0; }
}
async function waitVisible(page, xp, ms) {
  try { await page.locator(xp).first().waitFor({ state: 'visible', timeout: ms }); return true; } catch (e) { return false; }
}
async function busy(page) {
  for (const w of BUSY) if ((await count(page, `//*[contains(normalize-space(text()), "${w}")]`)) > 0) return true;
  return false;
}

// "December 27, 2026" as the Payroll list shows a period
function periodText(iso) {
  const [y, m, d] = iso.split('-').map((x) => parseInt(x, 10));
  return `${MONTHS[m - 1]} ${d}, ${y}`;
}

async function step(name, fn) {
  const start = Date.now();
  let ok = false;
  try { ok = !!(await fn()); } catch (e) { console.warn(`lock-invoice ${name}: ${e}`); }
  M.stepTime.add(Date.now() - start, { step: name, ok: String(ok) });
  M.stepOk.add(ok, { step: name });
  check(ok, { [`lock-invoice ${name}`]: (v) => v });
  return ok;
}

// ---- date picker (read-only field > calendar dialog: year list > month arrows > day > Done) ----
async function readHeader(page) {
  return page.evaluate(() => {
    const dlgs = document.querySelectorAll('[role="dialog"]');
    const cal = dlgs[dlgs.length - 1];
    const b = cal.querySelector('button');
    return b ? b.textContent.trim() : '';
  });
}
async function calClick(page, kind, arg) {
  return page.evaluate((k, a) => {
    const dlgs = document.querySelectorAll('[role="dialog"]');
    const cal = dlgs[dlgs.length - 1];
    const btns = Array.from(cal.querySelectorAll('button'));
    let b = null;
    if (k === 'header') b = btns[0];
    else if (k === 'text') b = btns.find((x) => x.textContent.trim() === a);
    else if (k === 'label') b = btns.find((x) => (x.getAttribute('aria-label') || '') === a);
    else if (k === 'day') { const first = btns.findIndex((x) => x.textContent.trim() === '1'); b = first >= 0 ? btns[first + a - 1] : null; }
    if (!b) return false;
    b.click();
    return true;
  }, kind, arg);
}
async function pickDate(page, label, iso) {
  const [y, m, d] = iso.split('-').map((x) => parseInt(x, 10));
  const field = `(${DIALOG}//label[starts-with(normalize-space(.), "${label}")]/following::input[1])[1]`;
  await page.locator(field).click();
  await page.waitForTimeout(600);
  let header = await readHeader(page);
  if (!header.endsWith(String(y))) {
    await calClick(page, 'header');
    await page.waitForTimeout(400);
    await calClick(page, 'text', String(y));
    await page.waitForTimeout(400);
  }
  for (let i = 0; i < 24; i++) {
    header = await readHeader(page);
    const [mn, yr] = header.split(' ');
    const shown = parseInt(yr, 10) * 12 + MONTHS.indexOf(mn);
    const want = y * 12 + (m - 1);
    if (shown === want) break;
    await calClick(page, 'label', shown < want ? 'Next month' : 'Previous month');
    await page.waitForTimeout(250);
  }
  if (!(await calClick(page, 'day', d))) throw new Error(`calendar: no day ${d} for ${label}`);
  await page.waitForTimeout(300);
  await page.evaluate(() => {
    const dlgs = document.querySelectorAll('[role="dialog"]');
    const done = Array.from(dlgs[dlgs.length - 1].querySelectorAll('button')).find((b) => b.textContent.trim() === 'Done');
    if (done) done.click();
  });
  await page.waitForTimeout(300);
}

// ---- list helpers ----
async function openPayroll(page, env, project) {
  await page.goto(`${env.baseUrl}/payroll`);
  await page.locator('//main//table//tbody//tr').first().waitFor({ state: 'visible', timeout: 30000 });
  const box = page.locator('input[placeholder*="earch" i]').first();
  await box.fill(project);
  await page.waitForTimeout(2500);
}
function rowXp(project, period, status) {
  return `//main//table//tbody//tr[contains(normalize-space(.), "${project}") and contains(normalize-space(.), "${period}")${status ? ` and contains(normalize-space(.), "${status}")` : ''}]`;
}

async function createRun(page, item) {
  await page.locator('//button[contains(normalize-space(.), "Create Payroll Run")]').first().click();
  await page.locator(`${DIALOG}//button[@role="combobox"]`).first().waitFor({ state: 'visible', timeout: 15000 });
  await page.waitForTimeout(1500); // the project list loads after the dialog opens (field is disabled until then)
  await page.locator(`${DIALOG}//button[@role="combobox"]`).first().click();
  const search = page.locator('input[placeholder*="earch" i]');
  if ((await search.count()) > 1) await search.last().fill(item.project);
  await page.waitForTimeout(1200);
  await page.locator(`//*[@role="option"][contains(normalize-space(.), "${item.project}")]`).first().click();
  await page.waitForTimeout(400);
  await pickDate(page, 'Pay Period Start', item.start);
  await pickDate(page, 'Pay Period End', item.end);
  await pickDate(page, 'Pay Date', item.pay);
  await page.locator(`${DIALOG}//button[normalize-space(.)="Create Payroll Run"]`).last().click();
  // done when the dialog has closed and the run is in the list
  for (let i = 0; i < 60; i++) {
    if ((await count(page, DIALOG)) === 0) return true;
    await page.waitForTimeout(500);
  }
  return false;
}

async function openRun(page, project, period) {
  const view = `${rowXp(project, period, 'Draft')}//button[@aria-label="View" or @title="View"]`;
  if ((await count(page, view)) > 0) await page.locator(view).first().click();
  else await page.locator(rowXp(project, period, 'Draft')).first().click();
  return waitVisible(page, '//*[contains(normalize-space(text()), "Pay Period")]', 30000);
}

async function calculate(page) {
  await page.locator('//button[contains(normalize-space(.), "Calculate")]').first().click();
  const start = Date.now();
  let lastReload = Date.now();
  const seenUntil = Date.now() + 15000;
  while (Date.now() < seenUntil) { if (await busy(page)) break; await page.waitForTimeout(250); }
  while (Date.now() - start < CALC_LIMIT_MS) {
    if (!(await busy(page)) && (await count(page, '//button[contains(normalize-space(.), "Lock Run")]')) > 0) return true;
    if (Date.now() - lastReload > RELOAD_EVERY_MS) { await page.reload(); lastReload = Date.now(); }
    await page.waitForTimeout(1000);
  }
  return false;
}

async function lockRun(page) {
  await page.locator('//button[normalize-space(.)="Lock Run"]').first().click();
  await page.locator(`${DIALOG}//button[normalize-space(.)="Lock Run"]`).last().waitFor({ state: 'visible', timeout: 15000 });
  await page.locator(`${DIALOG}//button[normalize-space(.)="Lock Run"]`).last().click();
  return waitVisible(page, '//button[contains(normalize-space(.), "Generate Invoice")]', 120000);
}

async function generateInvoice(page) {
  await page.locator('//button[contains(normalize-space(.), "Generate Invoice")]').first().click();
  await page.waitForTimeout(1000);
  const confirm = `${DIALOG}//button[starts-with(normalize-space(.), "Generate") or starts-with(normalize-space(.), "Confirm") or starts-with(normalize-space(.), "Yes")]`;
  if ((await count(page, confirm)) > 0) await page.locator(confirm).last().click();
  return waitVisible(page, '//*[contains(normalize-space(.), "Invoice Generated Successfully")]', 120000);
}

async function voidRun(page) {
  await page.locator('//button[normalize-space(.)="Void Run"]').first().click();
  const reason = `(${DIALOG}//label[starts-with(normalize-space(.), "Reason for Voiding")]/following::*[self::input or self::textarea][1])[1]`;
  await page.locator(reason).waitFor({ state: 'visible', timeout: 15000 });
  await page.locator(reason).fill('Load test pass: voiding so the period can get a fresh run');
  await page.locator(`${DIALOG}//button[normalize-space(.)="Void Payroll Run"]`).last().click();
  for (let i = 0; i < 120; i++) {
    await page.waitForTimeout(1000);
    if ((await count(page, DIALOG)) === 0 && (await count(page, '//main//*[normalize-space(text())="Voided"]')) > 0) return true;
  }
  return false;
}

export async function lockInvoiceFlow(page, env, item, metrics) {
  M = metrics || DEFAULT_METRICS;
  const period = periodText(item.start);
  let ok = await step('open_payroll', async () => { await openPayroll(page, env, item.project); return true; });
  if (!ok) { M.cycleOk.add(false); return false; }

  // a Draft run for the period left by the last pass (or by setup) is used; otherwise a new one is created
  if ((await count(page, rowXp(item.project, period, 'Draft'))) === 0) {
    ok = await step('create_run', () => createRun(page, item));
    if (!ok) { M.cycleOk.add(false); return false; }
    await openPayroll(page, env, item.project);
  }
  const steps = [
    ['open_run', () => openRun(page, item.project, period)],
    ['calculate', () => calculate(page)],
    ['lock', () => lockRun(page)],
    ['invoice', () => generateInvoice(page)],
    ['void', () => voidRun(page)],
  ];
  for (const [name, fn] of steps) {
    ok = await step(name, fn);
    if (!ok) {
      if (__ENV.OUT_DIR) {
        try { await page.screenshot({ path: `${__ENV.OUT_DIR}/lockinv-${name}-failed-${Date.now()}.png`, fullPage: true }); } catch (e) { /* ignore */ }
      }
      M.cycleOk.add(false);
      return false;
    }
    await think(page, 500, 1500);
  }
  M.cycleOk.add(true);
  return true;
}
