import { check } from 'k6';
import { Trend, Rate } from 'k6/metrics';
import { browser } from 'k6/browser';
import { login } from '../lib/auth.js';
import { think } from '../lib/measure.js';
import { runOne, ensureOpenReportsPage } from './reports.js';

// Banking "Build file" chain, one pass on ONE locked run (data/bankruns.local.json, made by seed/seed_bank.py), screens only:
//   run > Payments > Select account > Issue payments   (admin)                  step "issue"
//   Banking > Direct deposits > Held payments > Run screen now  (admin)          step "screen"
//   Banking > Held payments > Release                  (the SECOND login: new bank accounts are held by the fraud screen)   step "release"
//   Banking > Today > Build file                       (the SECOND login)        step "build"   (builds EVERY ready entry of the bank)
//   file page > Approve                                (back to the FIRST login: not the builder)   step "approve"
//   file page > Download, then Mark transmitted        (admin)                   steps "download", "transmit"
//   Banking > Today > Settle now                       (admin)                   step "settle"  (settles everything due)
// A pass uses up one locked run for good (its payments are issued): -BankRun <n> picks run n (0 = first) so a run is not used twice.
// Not in any mix. Written 21 Dec 2026 from what the screens showed headless; steps may need tuning on the first passes (set
// -e BANK_DEBUG=1 to log the buttons and the text on the screen after every step).
export const bankStep = new Trend('bank_step_ms', true);
export const bankStepOk = new Rate('bank_step_ok');
export const bankCycleOk = new Rate('bank_cycle_ok');

const DEBUG = !!__ENV.BANK_DEBUG;
let SIZE = 1; // workers of the run in this pass (1 for the small projects, 10 / 175 ... for a big project)

async function count(page, xp) {
  try { return await page.locator(xp).count(); } catch (e) { return 0; }
}
async function waitVisible(page, xp, ms) {
  try { await page.locator(xp).first().waitFor({ state: 'visible', timeout: ms }); return true; } catch (e) { return false; }
}
const btn = (t) => `//button[normalize-space(.)="${t}"]`;
const btnHas = (t) => `//button[contains(normalize-space(.), "${t}")]`;

async function enabled(page, xp) {
  try { return await page.locator(xp).first().isEnabled(); } catch (e) { return false; }
}
// wait until the button is there AND enabled
async function waitEnabled(page, xp, ms, reloadEveryMs = 0) {
  const until = Date.now() + ms;
  let last = Date.now();
  while (Date.now() < until) {
    if ((await count(page, xp)) > 0 && (await enabled(page, xp))) return true;
    if (reloadEveryMs && Date.now() - last > reloadEveryMs) { await page.reload(); last = Date.now(); }
    await page.waitForTimeout(500);
  }
  return false;
}
async function bodyText(page, n = 400) {
  try { return ((await page.locator('body').textContent()) || '').replace(/\s+/g, ' ').slice(0, n); } catch (e) { return ''; }
}
async function diag(page, label) {
  try {
    const r = await page.evaluate(() => {
      const t = (e) => (e.innerText || e.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 40);
      const vis = (e) => { const b = e.getBoundingClientRect(); return b.width > 0 && b.height > 0; };
      return {
        url: location.pathname,
        buttons: Array.from(document.querySelectorAll('button')).filter(vis).map((e) => t(e) + (e.disabled ? '(disabled)' : '')).filter(Boolean).slice(0, 25),
        toast: Array.from(document.querySelectorAll('[role=status],[role=alert],[data-sonner-toast],.Toastify__toast')).map(t).slice(0, 3),
      };
    });
    console.warn(`banking-build ${label}: ${JSON.stringify(r)} | text: ${await bodyText(page, 300)}`);
  } catch (e) { /* ignore */ }
}

async function step(page, name, fn) {
  const start = Date.now();
  let ok = false;
  try { ok = !!(await fn()); } catch (e) { console.warn(`banking-build ${name}: ${e}`); }
  bankStep.add(Date.now() - start, { step: name, ok: String(ok), workers: String(SIZE) });
  bankStepOk.add(ok, { step: name, workers: String(SIZE) });
  check(ok, { [`banking-build ${name}`]: (v) => v });
  if (!ok || DEBUG) await diag(page, `${name} ${ok ? 'done' : 'FAILED'}`);
  return ok;
}

// k6 allows ONE browser context at a time, so the second person signs in on the same page: forget the first session, then log in.
async function switchUser(page, env, user) {
  try { await page.context().clearCookies(); } catch (e) { /* ignore */ }
  try { await page.goto(`${env.baseUrl}/login`); await page.evaluate(() => { localStorage.clear(); sessionStorage.clear(); }); } catch (e) { /* ignore */ }
  return login(page, env, user);
}

export async function bankingBuildFlow(page, env, item, approver, adminUser) {
  let fileUrl = '';
  SIZE = item.workers || 1;

  // ---- 1. issue payments on the locked run (-e BANK_SKIP_ISSUE=1: the payments of this run were issued by an earlier pass; for testing the later steps)
  let ok = __ENV.BANK_SKIP_ISSUE ? true : await step(page, 'issue', async () => {
    await page.goto(`${env.baseUrl}${item.path}`);
    if (!(await waitVisible(page, '//h1[contains(normalize-space(.), "Payroll Run")] | //h2[contains(normalize-space(.), "Payroll Run")]', 30000))) return false;
    await page.locator(btn('Payments')).first().click();
    if (!(await waitVisible(page, btnHas('Select account'), 20000))) return false;
    await page.locator(btnHas('Select account')).first().click();
    const opt = '//*[contains(normalize-space(text()), "LT load test funding")]';
    if (!(await waitVisible(page, opt, 15000))) return false;
    await page.locator(opt).first().click();
    if (!(await waitEnabled(page, btn('Issue payments'), 15000))) return false;
    await page.locator(btn('Issue payments')).first().click();
    if (DEBUG) {
      await page.waitForTimeout(2500);
      console.log('after Issue click: ' + JSON.stringify(await page.evaluate(() => ({ dialogs: Array.from(document.querySelectorAll('[role="dialog"],[role="alertdialog"]')).map((d) => d.innerText.slice(0, 300)), toasts: Array.from(document.querySelectorAll('[role="status"],[role="alert"],.Toastify')).map((d) => d.innerText.slice(0, 200)) }))));
      if (__ENV.OUT_DIR) { try { await page.screenshot({ path: `${__ENV.OUT_DIR}/bank-after-issue-click.png`, fullPage: true }); } catch (e) { /* ignore */ } }
    }
    // a confirmation dialog (Cancel / Issue) opens
    const conf = '//*[@role="dialog" or @role="alertdialog"]//button[normalize-space(.)="Issue"]';
    if (await waitVisible(page, conf, 10000)) await page.locator(conf).first().click();
    if (DEBUG) {
      await page.waitForTimeout(4000);
      console.log('after confirm: ' + JSON.stringify(await page.evaluate(() => ({ dialogs: Array.from(document.querySelectorAll('[role="dialog"],[role="alertdialog"]')).map((d) => d.innerText.slice(0, 300)), body: document.body.innerText.replace(/\s+/g, ' ').slice(0, 1800) }))));
      if (__ENV.OUT_DIR) { try { await page.screenshot({ path: `${__ENV.OUT_DIR}/bank-after-confirm.png`, fullPage: true }); } catch (e) { /* ignore */ } }
    }
    // done when the button is disabled again / gone, or the screen says the payments are issued
    const until = Date.now() + 90000;
    while (Date.now() < until) {
      const t = await bodyText(page, 4000);
      if (/\bissued\b/i.test(t) && !(await enabled(page, btn('Issue payments')))) return true;
      if ((await count(page, btn('Issue payments'))) === 0) return true;
      await page.waitForTimeout(500);
    }
    return false;
  });
  if (!ok) { bankCycleOk.add(false); return false; }
  await think(page);

  // ---- 2. screen the new payments (they are screened in the background; the button makes it happen now)
  await step(page, 'screen', async () => {
    await page.goto(`${env.baseUrl}/banking`);
    if (!(await waitVisible(page, btn('Direct deposits'), 30000))) return false;
    await page.locator(btn('Direct deposits')).first().click();
    if (!(await waitVisible(page, btnHas('Held payments'), 15000))) return false;
    await page.locator(btnHas('Held payments')).first().click();
    if (!(await waitVisible(page, btn('Run screen now'), 15000))) return false;
    await page.locator(btn('Run screen now')).first().click();
    await page.waitForTimeout(3000);
    return true;
  });

  // the second person (Paymaster Admin) releases the held payment and builds the file; the first person then approves
  if (!(await switchUser(page, env, approver))) { bankCycleOk.add(false); return false; }
  {
    const p2 = page;
    // ---- 3. release the held payment (new bank account: the fraud screen holds it). Another person than the one who set up the account.
    const token = item.token || String(item.worker).replace(/^LT\s+/, ''); // "LT B011-01" -> "B011-01" (the screen shows "B011-01,LT"); a big project has its own token ("0010 W")
    ok = await step(p2, 'release', async () => {
      await p2.goto(`${env.baseUrl}/banking`);
      if (!(await waitVisible(p2, btn('Direct deposits'), 30000))) return false;
      await p2.locator(btn('Direct deposits')).first().click();
      if (!(await waitVisible(p2, btnHas('Held payments'), 15000))) return false;
      await p2.locator(btnHas('Held payments')).first().click();
      if (!(await waitVisible(p2, btn('Release'), 20000))) { // no held payment at all: the fraud screen let it through (the rules differ per environment)
        console.warn('banking-build release: no held payment found, nothing to release (not an error: the screen did not hold it)');
        return true;
      }
      const clickOne = () => p2.evaluate((tok) => {
        const btns = Array.from(document.querySelectorAll('button')).filter((b) => (b.textContent || '').trim() === 'Release');
        for (const b of btns) {
          let e = b.parentElement;
          while (e && e !== document.body) {
            const n = Array.from(e.querySelectorAll('button')).filter((x) => (x.textContent || '').trim() === 'Release').length;
            if (n > 1) break; // the container now holds other rows too
            if ((e.textContent || '').includes(tok)) { b.click(); return true; }
            e = e.parentElement;
          }
        }
        return false;
      }, token);
      // one payment (small project) or every held payment of the big project, one by one
      let released = 0;
      const wanted = item.workers || 1;
      for (let guard = 0; guard < wanted + 5 && released < wanted; guard++) {
        if (!(await clickOne())) break;
        await p2.waitForTimeout(1500);
        const dlg = '//*[@role="dialog" or @role="alertdialog"]';
        if ((await count(p2, dlg)) === 0) return false;
        const field = `${dlg}//textarea | ${dlg}//input[not(@type="hidden") and not(@type="checkbox")]`;
        if ((await count(p2, field)) > 0) await p2.locator(field).first().fill('Load test: new test bank account, checked');
        let done = false;
        for (const t of ['Release payment', 'Release', 'Confirm', 'Submit']) {
          const x = `${dlg}//button[normalize-space(.)="${t}"]`;
          if ((await count(p2, x)) > 0 && (await enabled(p2, x))) { await p2.locator(x).first().click(); done = true; break; }
        }
        if (!done) return false;
        const until = Date.now() + 30000;
        while (Date.now() < until && (await count(p2, dlg)) > 0) await p2.waitForTimeout(300);
        released++;
        await p2.waitForTimeout(800);
      }
      return released > 0 && released >= wanted;
    });
    if (!ok) { bankCycleOk.add(false); return false; }

    // ---- 4. build the file from every ready entry
    ok = await step(page, 'build', async () => {
      await page.goto(`${env.baseUrl}/banking`);
      if (!(await waitEnabled(page, btn('Build file'), 90000, 15000))) return false;
      await page.locator(btn('Build file')).first().click();
      const until = Date.now() + 90000;
      while (Date.now() < until) {
        if (/\/banking\/files\//.test(page.url())) { fileUrl = page.url(); return true; }
        await page.waitForTimeout(500);
      }
      return false;
    });
    if (!ok) { bankCycleOk.add(false); return false; }
    await think(page);

    // ---- 5. approve: a SECOND person (the app refuses the builder): back to the first login
    if (!(await switchUser(page, env, adminUser))) { bankCycleOk.add(false); return false; }
    ok = await step(p2, 'approve', async () => {
      await p2.goto(fileUrl);
      if (!(await waitEnabled(p2, btn('Approve'), 30000))) return false;
      await p2.locator(btn('Approve')).first().click();
      await p2.waitForTimeout(1500);
      for (const t of ['Confirm', 'Approve file', 'Yes']) { // a confirmation dialog may ask once more
        const x = `//*[@role="dialog" or @role="alertdialog"]//button[normalize-space(.)="${t}"]`;
        if ((await count(p2, x)) > 0) { await p2.locator(x).first().click(); break; }
      }
      const until = Date.now() + 60000;
      while (Date.now() < until) {
        if ((await count(p2, btn('Approve'))) === 0 || !(await enabled(p2, btn('Approve')))) return true;
        await p2.waitForTimeout(500);
      }
      return false;
    });
    if (!ok) { bankCycleOk.add(false); return false; }
  }

  // ---- 6. download the approved file
  ok = await step(page, 'download', async () => {
    await page.goto(fileUrl);
    if (!(await waitEnabled(page, btnHas('Download'), 30000, 10000))) return false;
    await page.locator(btnHas('Download')).first().click();
    await page.waitForTimeout(2000);
    for (const t of ['Download', 'Confirm']) { // a reason / confirm dialog (repeat download) may appear
      const x = `//*[@role="dialog" or @role="alertdialog"]//button[normalize-space(.)="${t}"]`;
      if ((await count(page, x)) > 0) { await page.locator(x).first().click(); break; }
    }
    await page.waitForTimeout(2000);
    return true;
  });

  // ---- 7. mark the file transmitted (the person says it was uploaded to the bank portal; can be recorded once). Settle needs this.
  ok = await step(page, 'transmit', async () => {
    await page.goto(fileUrl);
    if (!(await waitEnabled(page, btn('Mark transmitted'), 30000))) return false;
    await page.locator(btn('Mark transmitted')).first().click();
    const conf = '//*[@role="dialog" or @role="alertdialog"]//button[normalize-space(.)="Mark transmitted"]';
    if (!(await waitVisible(page, conf, 15000))) return false;
    await page.locator(conf).first().click();
    const until = Date.now() + 60000;
    while (Date.now() < until) {
      if ((await count(page, '//*[@role="dialog" or @role="alertdialog"]')) === 0 && !(await enabled(page, btn('Mark transmitted')))) return true;
      await page.waitForTimeout(500);
    }
    return false;
  });

  // ---- 8. settle now (everything that is due, all clients)
  ok = await step(page, 'settle', async () => {
    await page.goto(`${env.baseUrl}/banking`);
    if (!(await waitEnabled(page, btn('Settle now'), 30000))) return false;
    await page.locator(btn('Settle now')).first().click();
    await page.waitForTimeout(1500);
    for (const t of ['Settle now', 'Confirm', 'Settle']) {
      const x = `//*[@role="dialog" or @role="alertdialog"]//button[normalize-space(.)="${t}"]`;
      if ((await count(page, x)) > 0) { await page.locator(x).first().click(); break; }
    }
    const until = Date.now() + 90000;
    while (Date.now() < until) {
      if (/settled/i.test(await bodyText(page, 4000))) return true;
      await page.waitForTimeout(500);
    }
    return false;
  });
  bankCycleOk.add(ok);

  // ---- 9. big project only: the journal and the check / direct-deposit register after the run is posted (reports flow code, own tags "-big")
  if (ok && (item.workers || 1) > 1) {
    for (const [name, kind, key] of [['General-ledger payroll journal', 'range', 'gl-journal-big'], ['Check and direct-deposit register', 'range', 'check-register-big']]) {
      try {
        await ensureOpenReportsPage(page, env);
        await runOne(page, name, kind, key);
      } catch (e) { console.warn(`banking-build report ${key}: ${e}`); }
    }
  }
  return ok;
}
