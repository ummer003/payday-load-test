import { check } from 'k6';
import { Trend, Rate } from 'k6/metrics';
import { timed } from '../lib/measure.js';

// Timecard page of one worker: go to a week with NO entries, click "Copy Previous Timecard" (copies the week before),
// time it, then DELETE the copied days again so the week is empty for the next pass (self-cleaning, nothing left behind).
// Steps follow pw/pages/timecard_week.py (copy_previous, delete_day, action tooltips). Target weeks: setup/l03_timecard_targets.py
export const copyTime = new Trend('timecard_copy_ms', true);
export const copyOk = new Rate('timecard_copy_ok');
export const cleanOk = new Rate('timecard_cleanup_ok');

const COPY_BTN = '//button[contains(normalize-space(.), "Copy Previous Timecard")]';
const DAYS = ['SUN', 'MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];

async function count(page, selector) {
  try { return await page.locator(selector).count(); } catch (e) { return 0; }
}

async function waitVisible(page, selector, ms) {
  try { await page.locator(selector).first().waitFor({ state: 'visible', timeout: ms }); return true; } catch (e) { return false; }
}

// "27 Dec - 02 Jan 2027" text next to Select Date
async function weekLabel(page) {
  const all = await page.locator('(//*[not(*) and contains(normalize-space(.), " - ") and string-length(normalize-space(.)) < 30 and contains(normalize-space(.), "20")])[1]').textContent();
  return (all || '').trim();
}
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

// the page opens on the current week; click Next Week / Previous Week until the label starts with the target day ("27 Dec").
// Direction: the label ends with the last day and the year ("06 Dec - 12 Dec 2026"); the week starts 6 days earlier.
function labelStartMs(label) {
  const m = /(\d{1,2})\s+([A-Za-z]{3})\w*\s+(\d{4})\s*$/.exec(label);
  const mi = m ? MONTHS.indexOf(m[2][0].toUpperCase() + m[2].slice(1, 3).toLowerCase()) : -1;
  if (!m || mi < 0) return null;
  return Date.UTC(Number(m[3]), mi, Number(m[1])) - 6 * 86400000;
}

export async function goToWeek(page, weekStart) {
  const d = new Date(weekStart + 'T00:00:00Z');
  const want = `${String(d.getUTCDate()).padStart(2, '0')} ${MONTHS[d.getUTCMonth()]}`;
  const wantShort = want.replace(/^0/, '');
  for (let i = 0; i < 20; i++) {
    const label = await weekLabel(page);
    if (label.startsWith(want) || label.startsWith(wantShort + ' ')) return true;
    const cur = labelStartMs(label);
    const back = cur !== null && cur > d.getTime(); // the page is AHEAD of the target week: step back
    const btn = page.locator(back ? '[title="Previous Week"]' : '[title="Next Week"]').first();
    if ((await btn.count()) === 0) {
      const titles = await page.evaluate(() => Array.from(document.querySelectorAll('button[title]')).map((b) => b.title).slice(0, 15));
      console.warn(`goToWeek: no "${back ? 'Previous' : 'Next'} Week" button (label "${label}"); button titles on the page: ${JSON.stringify(titles)}`);
      return false;
    }
    const before = label;
    await btn.click();
    for (let t = 0; t < 40; t++) { // wait until the label changed and the grid is back
      await page.waitForTimeout(250);
      if ((await weekLabel(page)) !== before) break;
    }
    await waitVisible(page, 'text=Total Working Hours', 15000);
  }
  return false;
}

// hover every action icon of a day row and return the one whose tooltip says `tip` (icons have no text)
async function findAction(page, rowXp, tip) {
  const icons = page.locator(`xpath=${rowXp}/td[last()]//button`);
  const n = await icons.count();
  if (__ENV.DEBUG_SHOTS) console.log(`row ${rowXp.slice(-30)}: ${n} icons`);
  for (let i = 0; i < n; i++) {
    const b = page.locator(`xpath=(${rowXp}/td[last()]//button)[${i + 1}]`);
    try {
      await b.hover({ timeout: 5000 });
      await page.waitForTimeout(400);
      const texts = await page.evaluate(() => Array.from(document.querySelectorAll('[role="tooltip"]')).map((e) => e.textContent || ''));
      if (__ENV.DEBUG_SHOTS) console.log(`icon ${i + 1}/${n} of ${rowXp.slice(-40)}: tooltips=${JSON.stringify(texts)}`);
      if (texts.some((t) => t.includes(tip))) return b;
    } catch (e) { if (__ENV.DEBUG_SHOTS) console.log(`icon ${i + 1}: ${String(e).slice(0, 150)}`); /* row redrawn: try the next icon */ }
  }
  return null;
}

// number of days with times filled in on the open week (same count timecard-entry uses before it enters anything)
export async function filledDays(page) {
  return page.evaluate(() => Array.from(document.querySelectorAll('table tbody input[placeholder="HH:MM AM/PM"]')).filter((i) => i.value && i.value.trim() !== '').length);
}

export async function deleteCopiedDays(page) {
  let deleted = 0;
  for (const day of DAYS) {
    const rowXp = `(//table)[1]//tbody//tr[contains(translate(normalize-space(.), "abcdefghijklmnopqrstuvwxyz", "ABCDEFGHIJKLMNOPQRSTUVWXYZ"), "${day}")][1]`;
    const rowCount = await count(page, `xpath=${rowXp}`);
    if (__ENV.DEBUG_SHOTS) console.log(`${day}: ${rowCount} row(s)`);
    if (rowCount === 0) continue;
    const btn = await findAction(page, rowXp, 'Delete Saved row');
    if (!btn) continue; // this day has no saved entry
    await btn.click();
    const confirm = '//*[@role="dialog"]//button[starts-with(normalize-space(.),"Delete") or starts-with(normalize-space(.),"Confirm") or starts-with(normalize-space(.),"Yes")]';
    if (!(await waitVisible(page, confirm, 10000))) { console.warn(`timecard cleanup ${day}: no confirm button`); continue; }
    await page.locator(confirm).last().click();
    if (await waitVisible(page, 'text=Timecard entries deleted successfully', 15000)) deleted++;
    await page.waitForTimeout(1500);
  }
  return deleted;
}

// A pass that could not even try the copy is a FAILED pass. (k6 judges a rate threshold over zero samples as passed, so a flow that
// returned early without a sample showed green although nothing was tested: found in the code review of 20 Dec 2026.)
function notTried() {
  copyOk.add(false);
  check(false, { 'previous week copied': (v) => v });
  return false;
}

export async function timecardCopyFlow(page, env, item) {
  const url = `${env.baseUrl}${item.path}`;
  // the Copy dialog (7 day rows) is taller than the default 1280x720 window, its Copy button was off screen and could not be clicked
  // (19 Dec 2026). A taller window like a real screen; only this flow, other flows keep the default.
  await page.setViewportSize({ width: 1440, height: 1000 });
  // the worker page opens on the Overview tab; the weekly timecard is under "All Timecards"
  const opened = await timed(page, 'timecard_page', async () => {
    await page.goto(url);
    await page.locator('//*[self::button or @role="tab"][normalize-space(.)="All Timecards" or normalize-space(.)="Timecards"]').first().click();
  }, 'text=Total Working Hours');
  if (!opened) {
    if (__ENV.OUT_DIR) {
      try { await page.screenshot({ path: `${__ENV.OUT_DIR}/timecard-page-failed-${Date.now()}.png`, fullPage: true }); } catch (e) { /* ignore */ }
    }
    return notTried();
  }
  await page.waitForTimeout(3000); // the grid redraws once after opening (automation: wait_grid_still)

  if (!(await goToWeek(page, item.week_start))) { console.warn(`timecard ${item.worker}: could not reach week ${item.week_start}`); return notTried(); }
  await waitVisible(page, COPY_BTN, 10000); // the button shows a moment after the week has loaded
  if ((await count(page, COPY_BTN)) === 0 && __ENV.CLEANUP_FIRST) {
    // a stopped earlier pass left copied days in this (load-test only) week: clear them, then stop
    console.warn(`timecard ${item.worker} ${item.week_start}: CLEANUP_FIRST - deleting leftover days`);
    try { await page.screenshot({ path: `${__ENV.OUT_DIR}/timecard-leftover-${Date.now()}.png`, fullPage: true }); } catch (e) { /* ignore */ }
    const left = await deleteCopiedDays(page);
    console.warn(`timecard ${item.worker} ${item.week_start}: deleted ${left} leftover days`);
    return false;
  }
  if ((await count(page, COPY_BTN)) === 0) {
    console.warn(`timecard ${item.worker} ${item.week_start}: no Copy Previous button (week already has entries?) - not copying; label "${await weekLabel(page)}"`);
    if (__ENV.OUT_DIR) {
      try { await page.screenshot({ path: `${__ENV.OUT_DIR}/timecard-no-copy-button-${Date.now()}.png`, fullPage: true }); } catch (e) { /* ignore */ }
    }
    return notTried();
  }

  // the cleanup below deletes EVERY day of the week, so the target week must be empty before we copy (the Copy button is shown
  // either way; 19 Dec 2026 an earlier version cleaned a week that held seeded days and deleted them)
  const before = await filledDays(page);
  if (before > 0) {
    console.warn(`timecard copy ${item.worker} ${item.week_start}: week already has ${before} filled day(s) - not copying, nothing deleted`);
    return notTried();
  }

  const start = Date.now();
  let ok = false;
  try {
    await page.locator(COPY_BTN).first().click();
    const copyBtn = '//*[@role="dialog"]//button[normalize-space(.)="Copy"]';
    await page.locator(copyBtn).first().waitFor({ state: 'visible', timeout: 15000 });
    await page.locator(copyBtn).first().click();
    // done when the Copy Previous button is gone (the week now has entries)
    for (let t = 0; t < 120; t++) {
      if ((await count(page, COPY_BTN)) === 0 && (await count(page, '//*[@role="dialog"]')) === 0) { ok = true; break; }
      await page.waitForTimeout(500);
    }
  } catch (e) {
    console.warn(`timecard copy ${item.worker} ${item.week_start}: ${e}`);
    try {
      const dis = await page.locator(COPY_BTN).first().isDisabled();
      console.warn(`timecard copy ${item.worker} ${item.week_start}: Copy Previous button disabled = ${dis}; week label "${await weekLabel(page)}"`);
      if (__ENV.OUT_DIR) await page.screenshot({ path: `${__ENV.OUT_DIR}/timecard-copy-failed-${Date.now()}.png`, fullPage: true });
    } catch (e2) { /* diagnostics only */ }
  }
  copyTime.add(Date.now() - start, { worker: item.worker, ok: String(ok) });
  copyOk.add(ok);
  check(ok, { 'previous week copied': (v) => v });

  // cleanup: always try, also after a failed copy (the week may be half filled)
  await page.reload();
  await waitVisible(page, 'text=Total Working Hours', 30000);
  await page.waitForTimeout(3000);
  await goToWeek(page, item.week_start);
  if (__ENV.OUT_DIR && __ENV.DEBUG_SHOTS) {
    try { await page.screenshot({ path: `${__ENV.OUT_DIR}/timecard-before-cleanup-${Date.now()}.png`, fullPage: true }); } catch (e) { /* ignore */ }
  }
  const deleted = await deleteCopiedDays(page);
  await page.reload();
  await waitVisible(page, 'text=Total Working Hours', 30000);
  await page.waitForTimeout(2000);
  await goToWeek(page, item.week_start);
  const clean = (await filledDays(page)) === 0;
  cleanOk.add(clean);
  check(clean, { 'week empty again after cleanup': (v) => v });
  if (!clean) console.warn(`timecard ${item.worker} ${item.week_start}: week NOT empty after cleanup (deleted ${deleted} days) - delete the rest by hand`);
  return ok && clean;
}
