import { timed, think } from '../lib/measure.js';

// Opens the main list screens one after another. No data-changing clicks.
const PAGES = [
  ['dashboard', '/'],
  ['clients', '/clients'],
  ['projects', '/projects'],
  ['employees', '/employees'],
  // ['timecards', '/timecards'],  // left out 11 Dec: the top-level Timecards list gives /403 for the admin login (smoke test 7 Dec,
  //                                   load-test check 10 Dec), so it would only add a failure; worker timecard pages are covered by the
  //                                   timecard-copy / timecard-entry flows. Put it back when a login that can open it is in users.local.json.
  ['payroll', '/payroll'],
  ['reports', '/reports'],
];

export async function readOnlyFlow(page, env) {
  for (const [name, path] of PAGES) {
    await timed(page, name, () => page.goto(`${env.baseUrl}${path}`));
    await think(page);
  }
}

// Not built yet (they change data; need a test-data + cleanup plan first):
// timecard entry/import, payroll calculation, invoice/report build, banking file.
