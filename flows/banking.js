import { check } from 'k6';
import { Trend, Rate } from 'k6/metrics';
import { timed, think } from '../lib/measure.js';

// Banking screens, READ-ONLY: Today, Direct deposits > Bank files / Held payments / Reversals, Checks, Reconcile,
// Manage > Approvals. Nothing is built, approved or settled.
// NOT included yet: "Build file". On LOCAL_03 it is greyed out ("0 entries ready"): a file can only be built from
// payments that were released by a LOCKED run + "Issue payments" + "Settle now" for a funded client with a sender profile
// (steps in pw/tests/recheck_old/test_zz_l03_bank_phaseC_1208.py). That chain uses up locked runs, so it waits for the
// Lock Run + Invoice decision (see README).
export const bankTabTime = new Trend('banking_tab_ms', true);
export const bankTabOk = new Rate('banking_tab_ok');

// [name to log, [tab labels to click in order]]
const STEPS = [
  ['direct-deposits', ['Direct deposits']],
  ['bank-files', ['Direct deposits', 'Bank files']],
  ['held-payments', ['Direct deposits', 'Held payments']],
  ['reversals', ['Direct deposits', 'Reversals']],
  ['checks', ['Checks']],
  ['reconcile', ['Reconcile']],
  ['manage-approvals', ['Manage', 'Approvals']],
];

// tab labels can carry a count badge, e.g. "Direct deposits1" or "Reversals (1)"
function tabXp(label) {
  return `//main//*[self::button or self::a or @role="tab"][starts-with(normalize-space(.), "${label}")]`;
}

async function count(page, xp) {
  try { return await page.locator(xp).count(); } catch (e) { return 0; }
}

async function openTab(page, name, labels) {
  const start = Date.now();
  let ok = false;
  try {
    for (const label of labels) {
      const xp = tabXp(label);
      await page.locator(xp).first().waitFor({ state: 'visible', timeout: 15000 });
      await page.locator(xp).first().click();
      await page.waitForTimeout(1000);
    }
    // the screen has loaded when "Loading" is gone and the page shows text other than the tab bar
    for (let t = 0; t < 60; t++) {
      const loading = await count(page, '//main//*[contains(normalize-space(text()), "Loading")]');
      const err = await count(page, '//*[contains(normalize-space(.), "Something went wrong") or contains(normalize-space(.), "Unexpected Application Error")]');
      if (err) break;
      if (!loading) { ok = true; break; }
      await page.waitForTimeout(500);
    }
  } catch (e) {
    console.warn(`banking ${name}: ${e}`);
  }
  if (__ENV.DEBUG_SHOTS) console.log(`banking ${name}: ${Date.now() - start} ms, ok=${ok}`);
  bankTabTime.add(Date.now() - start, { tab: name, ok: String(ok) });
  bankTabOk.add(ok, { tab: name });
  check(ok, { [`banking ${name} opened`]: (v) => v });
  return ok;
}

export async function bankingFlow(page, env) {
  const opened = await timed(page, 'banking', () => page.goto(`${env.baseUrl}/banking`), '//main//*[contains(normalize-space(.), "Ready to build")]');
  if (!opened) {
    for (const [name] of STEPS) bankTabOk.add(false, { tab: name }); // no tab could be tried: each counts as failed
    check(false, { 'banking page opened': (v) => v });
    return false;
  }
  await think(page);
  for (const [name, labels] of STEPS) {
    // back to the Banking start page so each step begins from the same place
    await page.goto(`${env.baseUrl}/banking`);
    await page.locator(tabXp('Direct deposits')).first().waitFor({ state: 'visible', timeout: 20000 }).catch(() => {});
    await openTab(page, name, labels);
    await think(page, 500, 1500);
  }
  return true;
}
