import { check } from 'k6';
import { Trend, Rate } from 'k6/metrics';
import { timed } from '../lib/measure.js';

// Re-Calculate one UNLOCKED payroll run and time it until the run shows Calculated again.
// Steps follow pw/flows/payroll.py (calculate + wait_calculated). Never locks / invoices.
export const calcTime = new Trend('payroll_calc_ms', true);
export const calcOk = new Rate('payroll_calc_ok');

const BUSY = ['Re-Calculating', 'Queued', 'Calculating'];
const CALC_LIMIT_MS = 5 * 60 * 1000;   // give up after 5 min
const RELOAD_EVERY_MS = 30 * 1000;     // under load the page can stay on "Queued" until reloaded (automation, 25 Oct)

async function visible(page, selector) {
  try { return await page.locator(selector).first().isVisible(); } catch (e) { return false; }
}

async function busy(page) {
  for (const word of BUSY) if (await visible(page, `text=${word}`)) return true;
  return false;
}

export async function payrollCalcFlow(page, env, run) {
  const url = `${env.baseUrl}${run.path}`;
  const opened = await timed(page, 'payroll_run', () => page.goto(url), 'text=Pay Period');
  if (!opened) { calcOk.add(false); return false; } // no sample would let the rate threshold pass over nothing

  const start = Date.now();
  let ok = false;
  try {
    // k6 has no :has-text(); XPath finds "Calculate" / "Re-Calculate"
    await page.locator('//button[contains(normalize-space(.), "Calculate")]').first().click();
    // wait (max 15 s) until the page shows it is working, so the old "Calculated" is not read as done
    const seenUntil = Date.now() + 15000;
    let seenBusy = false;
    while (Date.now() < seenUntil) {
      if (await busy(page)) { seenBusy = true; break; }
      await page.waitForTimeout(250);
    }
    if (!seenBusy) console.warn(`payroll_calc ${run.project} ${run.start}: no Queued/Calculating seen after click`);

    let lastReload = Date.now();
    while (Date.now() - start < CALC_LIMIT_MS) {
      if (!(await busy(page)) && (await visible(page, '//button[contains(normalize-space(.), "Lock Run")]')) && (await visible(page, 'text=Calculated'))) {
        ok = true;
        break;
      }
      if (Date.now() - lastReload > RELOAD_EVERY_MS) {
        await page.reload();
        lastReload = Date.now();
      }
      await page.waitForTimeout(1000);
    }
    if (!ok) console.warn(`payroll_calc ${run.project} ${run.start}: not Calculated after ${CALC_LIMIT_MS / 1000} s`);
  } catch (e) {
    console.warn(`payroll_calc ${run.project} ${run.start}: ${e}`);
  }
  calcTime.add(Date.now() - start, { project: run.project, ok: String(ok) });
  calcOk.add(ok);
  check(ok, { 'payroll run re-calculated': (v) => v });
  return ok;
}
