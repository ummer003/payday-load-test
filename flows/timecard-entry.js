import { check } from 'k6';
import { Trend, Rate } from 'k6/metrics';
import { timed, think } from '../lib/measure.js';
import { goToWeek, deleteCopiedDays } from './timecard-copy.js';

// Timecard HAND ENTRY: on a worker's timecard page, in a week with NO entries, type in two working days (time in / time out
// picked from the time list under each field, then the save icon), time each day until "Timecard entries saved
// successfully", then DELETE the saved days again (self-cleaning, nothing left behind).
// Steps follow pw/pages/timecard.py (enter_time, save) and timecard_week.py (delete_day).
// Entry weeks come from data/timecards.local.json (`entry_week_start`), a different week from the copy flow's.
export const entryTime = new Trend('timecard_entry_ms', true);
// the SAVE alone: from the click on the save icon until the saved message / non-zero hours is seen (22 Dec 2026: the whole-entry time above also
// holds the time-field picking, which retries up to 3 x 8 s when the first click does not open the list = robot delay, not app time)
export const saveTime = new Trend('timecard_save_ms', true);
export const entryOk = new Rate('timecard_entry_ok');
export const entryCleanOk = new Rate('timecard_entry_cleanup_ok');

const DAYS = [['MON', '09:00 AM', '05:30 PM'], ['TUE', '09:00 AM', '05:30 PM']];

async function count(page, xp) {
  try { return await page.locator(xp).count(); } catch (e) { return 0; }
}
async function waitVisible(page, xp, ms) {
  try { await page.locator(xp).first().waitFor({ state: 'visible', timeout: ms }); return true; } catch (e) { return false; }
}

function rowXp(day) {
  return `(//table)[1]//tbody//tr[contains(translate(normalize-space(.), "abcdefghijklmnopqrstuvwxyz", "ABCDEFGHIJKLMNOPQRSTUVWXYZ"), "${day}")][1]`;
}

// pick `text` (e.g. "09:00 AM") from the list that opens under the n-th time field of the row (1 = time in, 2 = time out)
async function pickTime(page, day, n, text) {
  const field = `xpath=(${rowXp(day)}//input[@placeholder="HH:MM AM/PM"])[${n}]`;
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      await page.locator(field).click();
      const item = page.locator(`xpath=//ul//li[normalize-space(.)="${text}"]`).first();
      await item.waitFor({ state: 'visible', timeout: 8000 });
      await item.click();
      await page.waitForTimeout(300);
      const value = (await page.locator(field).inputValue()) || '';
      if (value.indexOf(text) === 0) return true;
    } catch (e) {
      if (attempt === 2) console.warn(`timecard entry ${day} field ${n} "${text}": ${String(e).slice(0, 200)}`);
      await page.keyboard.press('Escape');
    }
  }
  if (__ENV.OUT_DIR) {
    try { await page.screenshot({ path: `${__ENV.OUT_DIR}/timecard-entry-${day}-${n}-failed-${Date.now()}.png`, fullPage: true }); } catch (e) { /* ignore */ }
  }
  return false;
}

async function enterDay(page, day, timeIn, timeOut) {
  const start = Date.now();
  let doneAt = 0;
  let ok = false;
  try {
    const T = (m) => { if (__ENV.DEBUG_SHOTS) console.log(`entry ${day} +${Date.now() - start} ms: ${m}`); };
    ok = (await pickTime(page, day, 1, timeIn));
    T('time in picked');
    ok = ok && (await pickTime(page, day, 2, timeOut));
    T('time out picked');
    if (ok) {
      // the save icon is the 2nd icon of the row's action cell
      T('before save click');
      const tSave = Date.now();
      await page.locator(`xpath=(${rowXp(day)}/td[last()]//button)[2]`).click();
      T('save clicked');
      // Saved = the "Timecard entries saved successfully" message was seen, OR the row's TOTAL HOURS box turned non-zero.
      // (The message shows for only a few seconds; the polling can miss it on a busy PC - 11 Dec: the screenshot showed the
      // day saved with 8.5 h while the message had not been caught.) Up to 60 s: a busy server can be slow to save.
      const t0 = Date.now();
      while (Date.now() - t0 < 60000) {
        const state = await page.evaluate((d) => {
          const msg = document.body.innerText.indexOf('Timecard entries saved successfully') >= 0;
          const row = Array.from(document.querySelectorAll('table tbody tr')).find((r) => r.innerText.toUpperCase().indexOf(d) >= 0);
          const cells = row ? row.querySelectorAll('td') : [];
          const box = cells.length > 2 ? cells[cells.length - 2].querySelector('input') : null;
          return { msg, hours: box ? parseFloat(box.value) || 0 : 0 };
        }, day);
        if (state.msg || state.hours > 0) { ok = true; saveTime.add(Date.now() - tSave, { day }); T(`saved seen (message ${state.msg}, hours ${state.hours})`); break; }
        await page.waitForTimeout(500);
      }
      if (!ok) {
        let shown = '';
        try { shown = ((await page.locator('//main').first().textContent()) || '').replace(/\s+/g, ' ').slice(0, 300); } catch (e) { /* ignore */ }
        console.warn(`timecard entry ${day}: no "saved" message in 20 s; page says: ${shown}`);
        if (__ENV.OUT_DIR) {
          try { await page.screenshot({ path: `${__ENV.OUT_DIR}/timecard-entry-${day}-not-saved-${Date.now()}.png`, fullPage: true }); } catch (e) { /* ignore */ }
        }
      }
      // after the save the week reloads; typing into another day before that is done clears it - wait for it like a user.
      // The clock stops BEFORE this fixed 3 s wait (21 Dec 2026): it is our pause, not the app's time. Older runs/baseline include it.
      doneAt = Date.now();
      await page.waitForTimeout(3000);
    }
  } catch (e) {
    console.warn(`timecard entry ${day}: ${e}`);
  }
  entryTime.add((doneAt || Date.now()) - start, { day, ok: String(ok) });
  entryOk.add(ok, { day });
  check(ok, { [`timecard ${day} saved`]: (v) => v });
  return ok;
}

// A pass that could not even try to enter time is a FAILED pass. (k6 judges a rate threshold over zero samples as passed.)
function notTried() {
  entryOk.add(false, { day: 'not_tried' });
  check(false, { 'timecard entered': (v) => v });
  return false;
}

export async function timecardEntryFlow(page, env, item) {
  const week = item.entry_week_start;
  if (!week) { console.warn(`timecard entry: no entry_week_start for ${item.worker}`); return notTried(); }
  const opened = await timed(page, 'timecard_page', async () => {
    await page.goto(`${env.baseUrl}${item.path}`);
    await page.locator('//*[self::button or @role="tab"][normalize-space(.)="All Timecards" or normalize-space(.)="Timecards"]').first().click();
  }, 'text=Total Working Hours');
  if (!opened) return notTried();
  await page.waitForTimeout(3000);
  if (!(await goToWeek(page, week))) { console.warn(`timecard entry ${item.worker}: could not reach week ${week}`); return notTried(); }

  if (__ENV.DEBUG_SHOTS) console.log('filled inputs: ' + JSON.stringify(await page.evaluate(() => Array.from(document.querySelectorAll('table tbody input[placeholder="HH:MM AM/PM"]')).filter((i) => i.value && i.value.trim() !== '').map((i) => [Array.from(document.querySelectorAll('table')).indexOf(i.closest('table')), (i.closest('tr') || {}).innerText ? i.closest('tr').innerText.replace(/\s+/g, ' ').slice(0, 40) : '', i.value]))));
  if (__ENV.OUT_DIR && __ENV.DEBUG_SHOTS) { try { await page.screenshot({ path: `${__ENV.OUT_DIR}/timecard-entry-before-${Date.now()}.png`, fullPage: true }); } catch (e) { /* ignore */ } }
  // the week must be empty before we start, otherwise we would delete somebody's days
  const before = await page.evaluate(() => Array.from(document.querySelectorAll('table tbody input[placeholder="HH:MM AM/PM"]')).filter((i) => i.value && i.value.trim() !== '').length);
  if (before > 0 && __ENV.CLEANUP_FIRST) {
    // a stopped earlier pass left days in this (load-test only) week: delete them, then stop
    let total = 0;
    for (let i = 0; i < 4; i++) { const n = await deleteCopiedDays(page); total += n; if (n === 0) break; }
    console.warn(`timecard entry ${item.worker} ${week}: CLEANUP_FIRST deleted ${total} leftover day(s)`);
    return false;
  }
  if (before > 0) {
    // SELF-HEAL (23 Dec 2026): the entry weeks are load-test only. Leftover days come from an earlier pass whose cleanup did not finish
    // (that pass already recorded its own failure). Delete them and go on, so one leftover does not fail every later pass of a long soak.
    // If the week is still not empty after the delete, give up for this pass (failed sample, as before).
    let total = 0;
    for (let i = 0; i < 4; i++) { const n = await deleteCopiedDays(page); total += n; if (n === 0) break; }
    await page.reload(); await page.waitForTimeout(3000);
    if (!(await goToWeek(page, week))) { console.warn(`timecard entry ${item.worker}: could not reach week ${week} after self-heal`); return notTried(); }
    const left = await page.evaluate(() => Array.from(document.querySelectorAll('table tbody input[placeholder="HH:MM AM/PM"]')).filter((i) => i.value && i.value.trim() !== '').length);
    console.warn(`timecard entry ${item.worker} ${week}: SELF-HEAL found ${before} leftover day(s), deleted ${total}, ${left} left`);
    if (left > 0) return notTried();
  }

  let allOk = true;
  for (const [day, tin, tout] of DAYS) {
    allOk = (await enterDay(page, day, tin, tout)) && allOk;
    await think(page, 500, 1500);
  }

  // cleanup in rounds: reload, delete every saved day; clean when a round (after a fresh reload) finds nothing to delete.
  // A save that was slow (busy server) may land after the first round, so the check is repeated up to 3 times.
  let deleted = 0;
  let clean = false;
  for (let round = 0; round < 3 && !clean; round++) {
    await page.reload();
    await waitVisible(page, 'text=Total Working Hours', 30000);
    await page.waitForTimeout(round === 0 ? 3000 : 8000);
    await goToWeek(page, week);
    let thisRound = 0;
    for (let i = 0; i < 4; i++) { // the grid redraws after each delete: look again until no saved day is left
      const n = await deleteCopiedDays(page);
      thisRound += n;
      if (n === 0) break;
    }
    deleted += thisRound;
    clean = thisRound === 0;
  }
  entryCleanOk.add(clean);
  check(clean, { 'week empty again after cleanup': (v) => v });
  if (!clean) console.warn(`timecard entry ${item.worker} ${week}: days still saved after 3 cleanup rounds (deleted ${deleted}) - check by hand`);
  return allOk && clean;
}
