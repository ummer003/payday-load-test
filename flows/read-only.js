import { timed, think } from '../lib/measure.js';

// Opens the screens a PAYMASTER login can reach (rewritten 19 Dec 2026): the Projects list, then the user's OWN project
// and its tabs. No data-changing clicks.
// Why: Clients, Employees (top level), Payroll (top level) and Reports are Admin-only (they give /403 for the load users,
// which have the PAYMASTER role). The side menu of a PAYMASTER shows only "Projects"; inside a project the tabs are
// Pay master, Employees, Payroll, Payments, Budget (seen 19 Dec 2026 with qa-loadtest-4 on LT-Proj-0001).
// The Admin-only screens are in flows/admin-browse.js.
// Metric names start with "proj_" so they are not mixed up with the old Admin-screen timings in baseline.local.json.
const TABS = [
  ['proj_employees', 'employees'],
  ['proj_payroll', 'payroll'],
  ['proj_payments', 'payments'],
  ['proj_budget', 'budget'],
  ['proj_paymaster', 'wc-config'],
];

// `run` = a row of data/runs.local.json (one LT-Proj project per user); the project page is the run path up to /payroll
export async function readOnlyFlow(page, env, run) {
  await timed(page, 'projects', () => page.goto(`${env.baseUrl}/projects`));
  await think(page);

  const project = `${env.baseUrl}${run.path.split('/payroll')[0]}`;
  await timed(page, 'proj_home', () => page.goto(project));
  await think(page);

  for (const [name, tab] of TABS) {
    await timed(page, name, () => page.goto(`${project}?tab=${tab}`));
    await think(page);
  }
}

// Not built yet (they change data; need a test-data + cleanup plan first):
// timecard entry/import, payroll calculation, invoice/report build, banking file.
