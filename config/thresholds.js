// Pass/fail limits. PLACEHOLDERS: replace with the targets agreed with dev.
// page_load_ms = time from navigation until the page's main content is visible.
// page_ok      = page opened without login redirect / 403 / error text.
export const THRESHOLDS = {
  page_ok: ['rate>0.99'],                       // TODO dev: allowed failure rate
  'page_load_ms{page:login}': ['p(95)<5000'],   // TODO dev
  'page_load_ms{page:dashboard}': ['p(95)<5000'],
  'page_load_ms{page:clients}': ['p(95)<5000'],
  'page_load_ms{page:projects}': ['p(95)<5000'],
  'page_load_ms{page:employees}': ['p(95)<5000'],
  'page_load_ms{page:timecards}': ['p(95)<5000'],
  'page_load_ms{page:payroll}': ['p(95)<5000'],
  'page_load_ms{page:reports}': ['p(95)<5000'],
  'page_load_ms{page:payroll_run}': ['p(95)<5000'],
  payroll_calc_ok: ['rate>0.99'],               // TODO dev
  payroll_calc_ms: ['p(95)<180000'],            // TODO dev: target for a run of N paychecks (placeholder 3 min)
};
