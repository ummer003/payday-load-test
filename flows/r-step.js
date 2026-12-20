import { check } from 'k6';
import { Trend, Rate } from 'k6/metrics';
import { timed } from '../lib/measure.js';

// R-steps: the client's 400+ paychecks are spread over DIFFERENT projects, and a payroll run belongs to one project, so an R-step is
// N runs (N small projects, 25 workers each: seed/plan.bigsteps.example.json) calculated around the same time.
// A few users (browsers) share the N runs (user k takes runs k, k+users, ...). Every user, at the same wall-clock moment
// (R_SYNC_S seconds after the test started, so the logins are done):
//   FIRE: open each of its runs and click Calculate, one after the other, without waiting for the result.
//   COLLECT: go round its runs until each shows Calculated (or R_CALC_LIMIT_MIN is over), and time every run from its click.
// Metrics (all tagged runs:<N>, the size of the step): r_calc_ms{runs,kind} one run, click until Calculated (resolution = one round
// of polling, a few seconds), r_calc_ok, r_fire_ms (first to last click of a user), r_batch_ms (first click to last run done, per
// user). The time of the whole step = earliest batch start to latest batch end: python rstep.py <result folder>.
// kind = first | re, from the button text before the click (a new run's first calculation is much slower than a re-calculate).
// Needs ONE pass per user (-Profile check): the clicks are aligned only on the first pass. Repeat the command for more passes.
// Nothing is locked or invoiced. On the dev setup the payroll worker takes one task at a time, so the runs queue behind each other:
// that queue is what this step shows.
export const rCalc = new Trend('r_calc_ms', true);
export const rCalcOk = new Rate('r_calc_ok');
export const rFire = new Trend('r_fire_ms', true);
export const rBatch = new Trend('r_batch_ms', true);

const T0 = Date.now(); // every virtual user runs this at about the same moment (start of the test)
const SYNC_MS = (parseInt(__ENV.R_SYNC_S || '60', 10) || 60) * 1000;
const LIMIT_MS = (parseInt(__ENV.R_CALC_LIMIT_MIN || '20', 10) || 20) * 60 * 1000;
const BUSY = ['Re-Calculating', 'Queued', 'Calculating'];

async function visible(page, selector) {
  try { return await page.locator(selector).first().isVisible(); } catch (e) { return false; }
}
async function busy(page) {
  for (const word of BUSY) if (await visible(page, `text=${word}`)) return true;
  return false;
}

export async function rStepFlow(page, env, mine, total) {
  if (mine.length === 0) { console.warn('r-step: this user has no run (more users than runs)'); return true; }
  const wait = T0 + SYNC_MS - Date.now();
  if (wait > 0) await page.waitForTimeout(wait);
  else console.warn(`r-step: logged in ${Math.round(-wait / 1000)} s after the sync time (-RSync ${SYNC_MS / 1000}): this user starts late, raise -RSync`);

  // ---- FIRE
  const first = Date.now();
  const pending = [];
  let allOk = true;
  for (const item of mine) {
    const tags = { runs: String(total) };
    const opened = await timed(page, 'r_run_page', () => page.goto(`${env.baseUrl}${item.path}`), 'text=Pay Period');
    if (!opened) { rCalcOk.add(false, tags); allOk = false; continue; }
    let kind = 'first';
    let clicked = false;
    let t = Date.now();
    try {
      const btn = page.locator('//button[contains(normalize-space(.), "Calculate")]').first();
      const label = ((await btn.textContent()) || '').trim();
      kind = /re-?\s*calculat/i.test(label) ? 're' : 'first';
      t = Date.now();
      await btn.click();
      clicked = true;
      const seenUntil = Date.now() + 15000;
      let seen = false;
      while (Date.now() < seenUntil) { if (await busy(page)) { seen = true; break; } await page.waitForTimeout(250); }
      if (!seen) console.warn(`r-step ${item.project}: no Queued/Calculating seen after the click (button said "${label}")`);
    } catch (e) {
      console.warn(`r-step ${item.project}: ${e}`);
    }
    if (clicked) pending.push({ item, t, kind });
    else { rCalcOk.add(false, tags); allOk = false; }
  }
  rFire.add(Date.now() - first, { runs: String(total) });

  // ---- COLLECT
  while (pending.length > 0 && Date.now() - first < LIMIT_MS) {
    for (const p of pending.slice()) {
      let done = false;
      try {
        await page.goto(`${env.baseUrl}${p.item.path}`);
        await page.locator('text=Pay Period').first().waitFor({ state: 'visible', timeout: 30000 });
        done = !(await busy(page)) && (await visible(page, '//button[contains(normalize-space(.), "Lock Run")]')) && (await visible(page, 'text=Calculated'));
      } catch (e) { /* page not ready: try again next round */ }
      if (done) {
        const tags = { runs: String(total), kind: p.kind };
        rCalc.add(Date.now() - p.t, tags);
        rCalcOk.add(true, { runs: String(total) });
        pending.splice(pending.indexOf(p), 1);
      }
    }
    if (pending.length > 0) await page.waitForTimeout(1500);
  }
  for (const p of pending) {
    console.warn(`r-step ${p.item.project}: not Calculated after ${LIMIT_MS / 60000} min`);
    rCalc.add(Date.now() - p.t, { runs: String(total), kind: p.kind });
    rCalcOk.add(false, { runs: String(total) });
    allOk = false;
  }
  rBatch.add(Date.now() - first, { runs: String(total) });
  check(allOk, { 'all runs of this user calculated': (v) => v });
  return allOk;
}
