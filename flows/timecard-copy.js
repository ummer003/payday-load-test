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

// the page opens on the current week; click Next Week until the label starts with the target day ("27 Dec")
export async function goToWeek(page, weekStart) {
  const d = new Date(weekStart + 'T00:00:00Z');
  const want = `${String(d.getUTCDate()).padStart(2, '0')} ${MONTHS[d.getUTCMonth()]}`;
  const wantShort = want.replace(/^0/, '');
  for (let i = 0; i < 12; i++) {
    const label = await weekLabel(page);
    if (label.startsWith(want) || label.startsWith(wantShort + ' ')) return true;
    const before = label;
    await page.locator('[title="Next Week"]').first().click();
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

export async function timecardCopyFlow(page, env, item) {
  const url = `${env.baseUrl}${item.path}`;
  // the worker page opens on the Overview tab; the weekly timecard is under "All Timecards"
  const opened = await timed(page, 'timecard_page', async () => {
    await page.goto(url);
    await page.locator('//*[self::button or @role="tab"][normalize-space(.)="All Timecards" or normalize-space(.)="Timecards"]').first().click();
  }, 'text=Total Working Hours');
  if (!opened) {
    if (__ENV.OUT_DIR) {
      try { await page.screenshot({ path: `${__ENV.OUT_DIR}/timecard-page-failed-${Date.now()}.png`, fullPage: true }); } catch (e) { /* ignore */ }
    }
    return false;
  }
  await page.waitForTimeout(3000); // the grid redraws once after opening (automation: wait_grid_still)

  if (!(await goToWeek(page, item.week_start))) { console.warn(`timecard ${item.worker}: could not reach week ${item.week_start}`); return false; }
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
    return false;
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
  }
  copyTime.add(Date.now() - start, { worker: item.worker });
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
  const clean = (await count(page, COPY_BTN)) > 0;
  cleanOk.add(clean);
  check(clean, { 'week empty again after cleanup': (v) => v });
  if (!clean) console.warn(`timecard ${item.worker} ${item.week_start}: week NOT empty after cleanup (deleted ${deleted} days) - delete the rest by hand`);
  return ok && clean;
}
