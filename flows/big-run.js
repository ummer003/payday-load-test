import { check } from 'k6';
import { Trend, Rate } from 'k6/metrics';
import { timed } from '../lib/measure.js';
import { lockInvoiceFlow } from './lock-invoice.js';

// B-steps: ONE big project (175 / 250 / 300 workers, one payroll run, data/bigprojects.local.json).
// Default pass (safe, repeatable, nothing is locked):
//   open the run page > Calculate (first calculation of a new run, or Re-Calculate) timed until the run shows Calculated
//   > reload the calculated run page, timed.
// -e BIG_LOCK=1 (run.ps1 -BigLock): the whole cycle of the lock-invoice flow on the big project instead
//   (find the Draft run for the period or create one > Calculate > Lock > Generate Invoice > Void). Each pass leaves ONE Voided
//   run + ONE draft invoice that cannot be deleted: only on purpose, about 5 passes per step, never in a soak.
// The first calculation of a NEW run is much slower than a re-calculate (91 s vs 9 s seen on a small run): the calculate time
// carries a `kind` tag (first / re) and both are reported on their own. Metrics are big_* / biglock_* so no small-project limit judges them.
// Reports on the big run are not here (no selectors known; the reports flow works per month, not per run).
export const bigStepTime = new Trend('big_step_ms', true);
export const bigStepOk = new Rate('big_step_ok');
export const bigLock = {
  stepTime: new Trend('biglock_step_ms', true),
  stepOk: new Rate('biglock_step_ok'),
  cycleOk: new Rate('biglock_cycle_ok'),
};

const BUSY = ['Re-Calculating', 'Queued', 'Calculating'];
const CALC_LIMIT_MS = (parseInt(__ENV.BIG_CALC_LIMIT_MIN || '15', 10) || 15) * 60 * 1000; // give up after this (default 15 min; 175 workers took 150 s once)
const RELOAD_EVERY_MS = 30 * 1000; // under load the page can stay on "Queued" until reloaded (same as payroll-calc)

async function visible(page, selector) {
  try { return await page.locator(selector).first().isVisible(); } catch (e) { return false; }
}
async function busy(page) {
  for (const word of BUSY) if (await visible(page, `text=${word}`)) return true;
  return false;
}

async function calculate(page, item) {
  const btn = page.locator('//button[contains(normalize-space(.), "Calculate")]').first();
  const label = ((await btn.textContent()) || '').trim();
  const kind = /re-?\s*calculat/i.test(label) ? 're' : 'first'; // the button reads "Calculate" on a new run, "Re-Calculate" after
  const tags = { step: 'calculate', kind, workers: String(item.workers) };
  const start = Date.now();
  let ok = false;
  try {
    await btn.click();
    const seenUntil = Date.now() + 15000;
    let seenBusy = false;
    while (Date.now() < seenUntil) {
      if (await busy(page)) { seenBusy = true; break; }
      await page.waitForTimeout(250);
    }
    if (!seenBusy) {
      // Without Queued / Calculating we cannot tell that a calculation started (an already-Calculated run would look finished at once):
      // not timed, counted as failed.
      console.warn(`big-run ${item.project}: no Queued/Calculating seen within 15 s of the click (button said "${label}"): not timed, counted as failed`);
      bigStepOk.add(false, tags);
      check(false, { [`big run ${item.workers} workers calculated (${kind})`]: (v) => v });
      return false;
    }
    let lastReload = Date.now();
    while (Date.now() - start < CALC_LIMIT_MS) {
      if (!(await busy(page)) && (await visible(page, '//button[contains(normalize-space(.), "Lock Run")]')) && (await visible(page, 'text=Calculated'))) {
        ok = true;
        break;
      }
      if (Date.now() - lastReload > RELOAD_EVERY_MS) { await page.reload(); lastReload = Date.now(); }
      await page.waitForTimeout(1000);
    }
    if (!ok) console.warn(`big-run ${item.project}: not Calculated after ${CALC_LIMIT_MS / 1000} s`);
  } catch (e) {
    console.warn(`big-run ${item.project}: calculate: ${e}`);
  }
  bigStepTime.add(Date.now() - start, { ...tags, ok: String(ok) });
  bigStepOk.add(ok, tags);
  check(ok, { [`big run ${item.workers} workers calculated (${kind})`]: (v) => v });
  return ok;
}

export async function bigRunFlow(page, env, item) {
  if (__ENV.BIG_LOCK === '1') {
    // item = { project, workers, start, end, pay_date, path } from data/bigprojects.local.json
    return lockInvoiceFlow(page, env, { project: item.project, start: item.start, end: item.end, pay: item.pay_date, worker: '' }, bigLock);
  }
  const url = `${env.baseUrl}${item.path}`;
  const w = item.workers;
  const opened = await timed(page, `big_run_${w}`, () => page.goto(url), 'text=Pay Period');
  if (!opened) { bigStepOk.add(false, { step: 'calculate', workers: String(w) }); return false; } // no sample would let a rate threshold pass over nothing
  if (!(await calculate(page, item))) return false;
  return timed(page, `big_run_${w}_calculated`, () => page.reload(), 'text=Pay Period');
}
