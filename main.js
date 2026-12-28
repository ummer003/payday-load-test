// PayDay load test (k6 browser mode = real Chrome, screen only).
// Run through run.ps1, e.g.  .\run.ps1 -Profile check  /  .\run.ps1 -Profile check -Flow payroll-calc  /  .\run.ps1 -Profile load -Flow mixed -Vus 20
import { browser } from 'k6/browser';
import exec from 'k6/execution';
import { SharedArray } from 'k6/data';
import { getEnv } from './config/environments.js';
import { buildScenarios } from './config/profiles.js';
import { planFor } from './config/mix.js';
import { THRESHOLDS } from './config/thresholds.js';
import { login } from './lib/auth.js';
import { readOnlyFlow } from './flows/read-only.js';
import { adminBrowseFlow } from './flows/admin-browse.js';
import { payrollCalcFlow } from './flows/payroll-calc.js';
import { timecardCopyFlow } from './flows/timecard-copy.js';
import { searchFlow } from './flows/search.js';
import { reportsFlow } from './flows/reports.js';
import { bankingFlow } from './flows/banking.js';
import { lockInvoiceFlow } from './flows/lock-invoice.js';
import { bankingBuildFlow } from './flows/banking-build.js';
import { timecardEntryFlow } from './flows/timecard-entry.js';
import { bigRunFlow } from './flows/big-run.js';
import { rStepFlow } from './flows/r-step.js';

const ENV = getEnv();
const FLOW = __ENV.FLOW || 'read-only';
const FLOWS = ['read-only', 'admin-browse', 'payroll-calc', 'timecard-copy', 'search', 'reports', 'banking', 'lock-invoice', 'banking-build', 'timecard-entry', 'big-run', 'r-step', 'login-only'];
const MIXED = FLOW === 'mixed'; // every flow at once, users split by config/mix.js
if (!MIXED && !FLOWS.includes(FLOW)) throw new Error(`Unknown FLOW "${FLOW}". Use one of: ${FLOWS.join(', ')}, mixed`);
const PLAN = MIXED ? planFor(__ENV.PROFILE, parseInt(__ENV.VUS || '', 10) || 0) : null;
const uses = (...flows) => MIXED ? flows.some((f) => PLAN.some((p) => p.flow === f)) : flows.includes(FLOW);

// data/users.local.json (not in git): { "users": [ { "email": "...", "password": "..." } ] }
// One login per virtual user is best; if there are fewer logins than users they are shared.
// -e USERS_FILE=<name> picks another file in data/ (e.g. users-same.local.json).
const USERS = new SharedArray('users', () => JSON.parse(open(`./data/${__ENV.USERS_FILE || 'users.local.json'}`)).users);

// Flows that only an ADMIN login (PAYDAY_ADMIN) can open: Clients / Employees / Payroll / Reports are /403 for the PAYMASTER
// load users (19 Dec 2026). Their users are NOT taken from USERS_FILE: they are the first ADMIN_COUNT entries of
// data/users.local.json (admin@payday.com, ummer@yopmail.com), read in place (no password is copied to another file).
// One admin login per user of these flows (never two users on one account: 5 logins a minute per account).
const ADMIN_FLOWS = ['reports', 'admin-browse', 'banking-build'];
const ADMIN_COUNT = 2;
const ADMINS = new SharedArray('admins', () => {
  if (!uses(...ADMIN_FLOWS)) return [];
  return JSON.parse(open('./data/users.local.json')).users.slice(0, ADMIN_COUNT);
});

// data/runs.local.json (made by setup/l03_payroll_runs.py): one unlocked payroll run per virtual user
// (read-only users open the project of "their" run, so they need the file too)
const RUNS = new SharedArray('runs', () => {
  if (!uses('payroll-calc', 'read-only')) return [];
  const d = JSON.parse(open('./data/runs.local.json'));
  if (d.target !== ENV.key) throw new Error(`data/runs.local.json is for "${d.target}", not "${ENV.key}"`);
  return d.runs;
});

// data/timecards.local.json (made by setup/l03_timecard_targets.py): one worker's timecard page + empty target weeks per virtual user
const TIMECARDS = new SharedArray('timecards', () => {
  if (!uses('timecard-copy', 'timecard-entry')) return [];
  const d = JSON.parse(open('./data/timecards.local.json'));
  if (d.target !== ENV.key) throw new Error(`data/timecards.local.json is for "${d.target}", not "${ENV.key}"`);
  return d.items;
});

// data/lockruns.local.json: one project + pay period (with timecards) per virtual user for the lock-invoice flow
const LOCKRUNS = new SharedArray('lockruns', () => {
  if (!uses('lock-invoice')) return [];
  const d = JSON.parse(open('./data/lockruns.local.json'));
  if (d.target !== ENV.key) throw new Error(`data/lockruns.local.json is for "${d.target}", not "${ENV.key}"`);
  return d.items;
});

// data/bankruns.local.json (made by seed/seed_bank.py): locked runs with direct-deposit workers for the banking-build flow.
// A pass issues the payments of its run for good: -e BANK_RUN=<n> (0 = first) picks the run, so no run is used twice.
const BANKRUNS = new SharedArray('bankruns', () => {
  if (!uses('banking-build')) return [];
  const d = JSON.parse(open('./data/bankruns.local.json'));
  if (d.target !== ENV.key) throw new Error(`data/bankruns.local.json is for "${d.target}", not "${ENV.key}"`);
  return d.runs;
});
// second login that approves the file (the app refuses the person who built it)
const APPROVER = new SharedArray('approver', () => {
  if (!uses('banking-build')) return [];
  return JSON.parse(open('./data/approver.local.json')).users;
});

// data/bigprojects.local.json (made by seed/seed_big.py): the big projects and their run paths for the big-run flow.
// -e BIG_WORKERS=<n> keeps only the projects with n workers (e.g. 175); user k of the flow takes project k (wraps around).
const BIGRUNS = new SharedArray('bigruns', () => {
  if (!uses('big-run')) return [];
  const d = JSON.parse(open('./data/bigprojects.local.json'));
  if (d.target !== ENV.key) throw new Error(`data/bigprojects.local.json is for "${d.target}", not "${ENV.key}"`);
  const want = parseInt(__ENV.BIG_WORKERS || '', 10);
  const runs = want > 0 ? d.runs.filter((r) => r.workers === want && !(r.index > 0)) : d.runs; // index > 0 of a B size = the banking project (see seed_bank.py), not for the calculation test
  if (runs.length === 0) throw new Error(`big-run: no project with ${want} workers in data/bigprojects.local.json (seed it with seed/seed_big.py)`);
  return runs;
});

// R-steps: the runs of the many-project pool (seed/plan.bigsteps.example.json: projects of R_WORKERS = 25 workers, LT-Big-0025, -1, -2 ...),
// the first R_RUNS of them (18 = R1, 24 = R2, 32 = R3). The users of the flow share them (user k takes runs k, k+users, ...).
const RRUNS = new SharedArray('rruns', () => {
  if (!uses('r-step')) return [];
  const d = JSON.parse(open('./data/bigprojects.local.json'));
  if (d.target !== ENV.key) throw new Error(`data/bigprojects.local.json is for "${d.target}", not "${ENV.key}"`);
  const want = parseInt(__ENV.R_WORKERS || '25', 10) || 25;
  const runs = d.runs.filter((r) => r.workers === want).sort((a, b) => (a.index || 0) - (b.index || 0));
  const n = parseInt(__ENV.R_RUNS || '', 10) || runs.length;
  if (runs.length === 0 || runs.length < n) throw new Error(`r-step: ${n || 'some'} runs wanted but data/bigprojects.local.json has ${runs.length} projects with ${want} workers (seed/plan.bigsteps.example.json)`);
  return runs.slice(0, n);
});

export const options = {
  scenarios: buildScenarios(__ENV.PROFILE, PLAN),
  thresholds: THRESHOLDS,
};

// One pass of a flow. `local` = this user's number WITHIN the flow (picks its run / worker / period).
async function onePass(page, flow, local, vu) {
  if (flow === 'payroll-calc') {
    if (local >= RUNS.length) console.warn(`${flow} user ${local + 1}: only ${RUNS.length} runs, sharing run ${(local % RUNS.length) + 1}`);
    await payrollCalcFlow(page, ENV, RUNS[local % RUNS.length]);
  } else if (flow === 'timecard-copy') {
    if (local >= TIMECARDS.length) console.warn(`${flow} user ${local + 1}: only ${TIMECARDS.length} workers, sharing worker ${(local % TIMECARDS.length) + 1} (two users on one week will clash)`);
    await timecardCopyFlow(page, ENV, TIMECARDS[local % TIMECARDS.length]);
  } else if (flow === 'timecard-entry') {
    // in a mixed run the copy users take the first workers, the entry users the next ones (a worker's page must not be
    // used by two users at once: one saw the other's days in a dry run, 11 Dec)
    const first = MIXED ? (PLAN.find((p) => p.flow === 'timecard-copy') || { count: 0 }).count : 0;
    const idx = first + local + (parseInt(__ENV.TC_SHIFT || '0', 10) || 0); // TC_SHIFT: debug, pick another worker
    if (idx >= TIMECARDS.length) console.warn(`${flow} user ${local + 1}: only ${TIMECARDS.length} workers, sharing worker ${(idx % TIMECARDS.length) + 1} (two users on one worker will clash)`);
    await timecardEntryFlow(page, ENV, TIMECARDS[idx % TIMECARDS.length]);
  } else if (flow === 'lock-invoice') {
    if (local >= LOCKRUNS.length) console.warn(`${flow} user ${local + 1}: only ${LOCKRUNS.length} periods, sharing period ${(local % LOCKRUNS.length) + 1} (two users on one period will clash)`);
    await lockInvoiceFlow(page, ENV, LOCKRUNS[local % LOCKRUNS.length]);
  } else if (flow === 'banking-build') {
    const idx = parseInt(__ENV.BANK_RUN || '', 10);
    const i = Number.isNaN(idx) ? local : idx;
    if (i >= BANKRUNS.length) throw new Error(`banking-build: run ${i + 1} wanted but data/bankruns.local.json has ${BANKRUNS.length}`);
    await bankingBuildFlow(page, ENV, BANKRUNS[i], APPROVER[0], ADMINS[0]);
  } else if (flow === 'big-run') {
    if (local >= BIGRUNS.length) console.warn(`${flow} user ${local + 1}: only ${BIGRUNS.length} big projects, sharing project ${(local % BIGRUNS.length) + 1} (two users on one run will clash)`);
    await bigRunFlow(page, ENV, BIGRUNS[local % BIGRUNS.length]);
  } else if (flow === 'r-step') {
    const users = Math.max(1, parseInt(__ENV.VUS || '1', 10) || 1);
    const mine = [];
    for (let i = local; i < RRUNS.length; i += users) mine.push(RRUNS[i]);
    await rStepFlow(page, ENV, mine, RRUNS.length);
  } else if (flow === 'read-only') {
    // each user opens the project of the run with its own number (data/runs.local.json = one LT-Proj per user)
    if (vu >= RUNS.length) console.warn(`${flow} user ${vu + 1}: only ${RUNS.length} projects, sharing project ${(vu % RUNS.length) + 1}`);
    await readOnlyFlow(page, ENV, RUNS[vu % RUNS.length]);
  } else if (flow === 'admin-browse') {
    await adminBrowseFlow(page, ENV);
  } else if (flow === 'search') {
    await searchFlow(page, ENV);
  } else if (flow === 'reports') {
    await reportsFlow(page, ENV);
  } else if (flow === 'banking') {
    await bankingFlow(page, ENV);
  }
}

// Each virtual user logs in ONCE and then repeats its flow in a loop until the test time is over (like a real person who
// stays signed in). The server allows only 5 login requests per minute per account (backend auth/router.py:27), so
// logging in again on every pass would hit the limit. k6 opens a fresh browser for every iteration, so the whole
// session (login + loop) lives inside ONE iteration. Profile "check" and flow "login-only" do a single pass.
// `vu` = this user's number in the whole test (picks the login: one account per user), `local` = number within its flow.
// seconds a user rests between two passes (real staff do not start the next job at once); -e PASS_PAUSE_S=0 = none.
const PASS_PAUSE_S = parseInt(__ENV.PASS_PAUSE_S || '30', 10);

async function userSession(flow, vu, local) {
  let user;
  if (ADMIN_FLOWS.includes(flow)) {
    // admin-only flows: the n-th user of this flow gets the n-th admin login
    user = ADMINS[local % ADMINS.length];
    if (local >= ADMINS.length) {
      console.warn(`${flow} user ${local + 1}: only ${ADMINS.length} admin logins - sharing "${user.email}" (more than 5 logins a minute on one account are blocked)`);
    }
  } else {
    user = USERS[(vu + (parseInt(__ENV.USER_OFFSET || '0', 10) || 0)) % USERS.length]; // USER_OFFSET: a 2nd k6 process at the same time takes other logins
    if (vu >= USERS.length) {
      console.warn(`VU ${vu + 1}: only ${USERS.length} logins in the users file - sharing "${user.email}" (more than 5 logins a minute on one account are blocked)`);
    }
  }
  const single = __ENV.PROFILE === 'check' || flow === 'login-only';
  const context = await browser.newContext();
  const page = await context.newPage();
  try {
    if (!(await login(page, ENV, user))) return; // no point going on if login failed
    do {
      try {
        await onePass(page, flow, local, vu);
      } catch (e) {
        console.warn(`VU ${vu + 1} (${flow}): ${e}`);
        break; // a broken tab: stop this user (a new iteration logs in again)
      }
      if (!single && PASS_PAUSE_S > 0) await page.waitForTimeout((PASS_PAUSE_S * 0.5 + Math.random() * PASS_PAUSE_S) * 1000); // a real person pauses between jobs
    } while (!single && exec.scenario.progress < 0.98);
    // 23 Dec 2026: the loop stops at 98 % of the scenario time. Returning here made k6 start a NEW iteration (= a new login) every
    // ~12 s until the scenario really ended; in the 1 h trial that gave 429 "Too many requests" at the end, and an 8 h soak would
    // have had ~10 minutes of it. Stay signed in and idle until the scenario is over.
    if (!single) { while (exec.scenario.progress < 0.999) await page.waitForTimeout(2000); }
  } finally {
    try { await page.close(); await context.close(); } catch (e) { /* ignore */ }
  }
}

// single flow (-Flow <name>)
export default async function () {
  const vu = exec.vu.idInTest - 1;
  await userSession(FLOW, vu, vu);
}

// mixed run (-Flow mixed): one scenario per user (config/profiles.js); the scenario's env says which flow, which login
// (USER_VU) and which run / worker / period (USER_LOCAL, the number within the flow) this user has.
export async function mixed() {
  const flow = __ENV.USER_FLOW;
  const vu = parseInt(__ENV.USER_VU, 10);
  const local = parseInt(__ENV.USER_LOCAL, 10);
  if (__ENV.DEBUG_SHOTS) console.log(`mixed: user ${vu + 1} runs ${flow} (number ${local + 1} in this flow)`);
  await userSession(flow, vu, local);
}
