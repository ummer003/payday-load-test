import { timed, think } from '../lib/measure.js';

// The Admin-only list screens (the old read-only flow, up to 19 Dec 2026). Needs an ADMIN login (PAYDAY_ADMIN):
// a PAYMASTER gets /403 on Clients, Employees, Payroll and Reports. main.js gives this flow the admin logins
// (first entries of data/users.local.json). No data-changing clicks.
const PAGES = [
  ['dashboard', '/'],
  ['clients', '/clients'],
  ['projects', '/projects'],
  ['employees', '/employees'],
  // ['timecards', '/timecards'],  // left out 11 Dec: the top-level Timecards list gives /403 even for the admin login
  ['payroll', '/payroll'],
  ['reports', '/reports'],
];

export async function adminBrowseFlow(page, env) {
  for (const [name, path] of PAGES) {
    await timed(page, name, () => page.goto(`${env.baseUrl}${path}`));
    await think(page);
  }
}
