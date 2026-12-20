// Pass/fail limits. Set 19 Dec 2026 (user OK) from the 1-user baseline x3: limit = slowest of the 3 passes x 3, floor 2 s,
// judged on p(95) (LOAD-TEST-PLAN-v2 section 7). Source: data/baseline.local.json, built from results/baseline-merged-20261219.txt
// (LOCAL_03 data, main PC in dev mode, 1 user, robot PC over LAN). The 10-user step uses the same limits.
// Exceptions agreed with the user: the GL-journal report (98 s in 1 of 3 baseline passes, an app finding) is left out of the baseline, its limit
// comes from its other 2 passes; reports have NO ok-rate limit yet (they stay Queued 5-10 % of the time: app finding, decision open).
// Placeholders that are still 5 s have no baseline (admin-browse pages and lock-invoice are measured separately).
// page_load_ms = time from navigation until the page's main content is visible. page_ok = page opened without login redirect / 403 / error text.
export const THRESHOLDS = {
  page_ok: ['rate>0.99'],                       // errors under 1 % (agreed)
  'page_load_ms{page:login}': ['p(95)<35800'],   // baseline slowest 11.92 s
  'page_load_ms{page:projects}': ['p(95)<6100'],   // baseline slowest 2.02 s
  'page_load_ms{page:proj_home}': ['p(95)<5800'],   // baseline slowest 1.93 s
  'page_load_ms{page:proj_employees}': ['p(95)<6700'],   // baseline slowest 2.21 s
  'page_load_ms{page:proj_payroll}': ['p(95)<7200'],   // baseline slowest 2.40 s
  'page_load_ms{page:proj_payments}': ['p(95)<5700'],   // baseline slowest 1.88 s
  'page_load_ms{page:proj_budget}': ['p(95)<5100'],   // baseline slowest 1.67 s
  'page_load_ms{page:proj_paymaster}': ['p(95)<5100'],   // baseline slowest 1.68 s
  'page_load_ms{page:payroll_run}': ['p(95)<7300'],   // baseline slowest 2.43 s
  'page_load_ms{page:clients}': ['p(95)<7700'],   // baseline slowest 2.54 s
  'page_load_ms{page:employees}': ['p(95)<5100'],   // baseline slowest 1.67 s
  'page_load_ms{page:banking}': ['p(95)<7900'],   // baseline slowest 2.61 s
  'page_load_ms{page:reports_page}': ['p(95)<11100'],   // baseline slowest 3.68 s
  'page_load_ms{page:timecard_page}': ['p(95)<11000'],   // baseline slowest 3.66 s
  // no baseline yet (admin-browse flow): placeholder
  'page_load_ms{page:dashboard}': ['p(95)<5000'],
  'page_load_ms{page:timecards}': ['p(95)<5000'],
  'page_load_ms{page:payroll}': ['p(95)<5000'],
  'page_load_ms{page:reports}': ['p(95)<5000'],
  payroll_calc_ok: ['rate>0.99'],
  payroll_calc_ms: ['p(95)<18800'],   // baseline slowest 6.26 s (placeholder was 180000)
  timecard_copy_ok: ['rate>0.99'],
  timecard_copy_ms: ['p(95)<7100'],   // baseline slowest 2.34 s
  timecard_entry_ok: ['rate>0.99'],
  'timecard_entry_ms{day:MON}': ['p(95)<104600'],   // baseline slowest 34.86 s (first day is always slow: app finding)
  'timecard_entry_ms{day:TUE}': ['p(95)<14700'],   // baseline slowest 4.89 s (first day is always slow: app finding)
  'report_ms{report:check-register}': ['p(95)<11400'],   // baseline slowest 3.79 s
  'report_ms{report:gl-journal}': ['p(95)<11300'],   // the 98 s pass is left out (app finding); its other 2 passes were about 3.77 s
  'report_ms{report:invoice-register}': ['p(95)<11300'],   // baseline slowest 3.77 s
  'report_ms{report:margin}': ['p(95)<11500'],   // baseline slowest 3.81 s
  'report_ms{report:outstanding-checks}': ['p(95)<20500'],   // baseline slowest 6.81 s
  'search_ms{page:clients}': ['p(95)<2000'],   // baseline slowest 0.27 s (2 s floor)
  'search_ms{page:employees}': ['p(95)<2000'],   // baseline slowest 0.27 s (2 s floor)
  'search_ms{page:projects}': ['p(95)<2000'],   // baseline slowest 0.27 s (2 s floor)
  'banking_tab_ms{tab:bank-files}': ['p(95)<7400'],   // baseline slowest 2.44 s
  'banking_tab_ms{tab:checks}': ['p(95)<3700'],   // baseline slowest 1.22 s
  'banking_tab_ms{tab:direct-deposits}': ['p(95)<8300'],   // baseline slowest 2.74 s
  'banking_tab_ms{tab:held-payments}': ['p(95)<7300'],   // baseline slowest 2.40 s
  'banking_tab_ms{tab:manage-approvals}': ['p(95)<7300'],   // baseline slowest 2.42 s
  'banking_tab_ms{tab:reconcile}': ['p(95)<3700'],   // baseline slowest 1.22 s
  'banking_tab_ms{tab:reversals}': ['p(95)<7300'],   // baseline slowest 2.42 s
  'lockinv_step_ms{step:calculate}': ['p(95)<27000'],   // baseline slowest 8.99 s (2 passes only)
  'lockinv_step_ms{step:create_run}': ['p(95)<57500'],   // baseline slowest 19.14 s (2 passes only)
  'lockinv_step_ms{step:invoice}': ['p(95)<3700'],   // baseline slowest 1.22 s (2 passes only)
  'lockinv_step_ms{step:lock}': ['p(95)<10000'],   // baseline slowest 3.33 s (2 passes only)
  'lockinv_step_ms{step:open_payroll}': ['p(95)<16700'],   // baseline slowest 5.57 s (2 passes only)
  'lockinv_step_ms{step:open_run}': ['p(95)<2000'],   // baseline slowest 0.20 s (2 passes only)
  'lockinv_step_ms{step:void}': ['p(95)<10400'],   // baseline slowest 3.44 s (2 passes only)
};
