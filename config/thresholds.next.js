// Pass/fail limits for a run (k6 "thresholds"), built from the 1-USER BASELINE in data/baseline.local.json
// (made by baseline.ps1 + baseline.py: every flow run alone, several times, on a quiet system).
//   limit of a time metric = slowest 1-user time x THRESHOLD_FACTOR, but never below THRESHOLD_FLOOR_MS
//   (rounded up to 0.1 s). The factor is the one number to change: 3 = "up to 3x slower than a single user is still OK".
// Without a baseline file the old placeholder limits below are used.
//   -e THRESHOLD_FACTOR=2   stricter      -e THRESHOLD_FLOOR_MS=3000   no limit below 3 s
const FACTOR = parseFloat(__ENV.THRESHOLD_FACTOR || '3');
const FLOOR_MS = parseInt(__ENV.THRESHOLD_FLOOR_MS || '2000', 10);

// which tag names the part of a metric (page_load_ms{page:clients})
const TAG = {
  page_load_ms: 'page', search_ms: 'page', report_ms: 'report', banking_tab_ms: 'tab', timecard_entry_ms: 'day', lockinv_step_ms: 'step',
  page_ok: 'page', search_ok: 'page', report_ok: 'report', banking_tab_ok: 'tab', timecard_entry_ok: 'day', lockinv_step_ok: 'step',
};

// placeholders, used only when there is no baseline file
const FALLBACK = {
  page_ok: ['rate>0.99'],
  'page_load_ms{page:login}': ['p(95)<5000'],
  'page_load_ms{page:dashboard}': ['p(95)<5000'],
  'page_load_ms{page:clients}': ['p(95)<5000'],
  'page_load_ms{page:projects}': ['p(95)<5000'],
  'page_load_ms{page:employees}': ['p(95)<5000'],
  'page_load_ms{page:payroll}': ['p(95)<5000'],
  'page_load_ms{page:reports}': ['p(95)<5000'],
  'page_load_ms{page:payroll_run}': ['p(95)<5000'],
  payroll_calc_ok: ['rate>0.99'],
  payroll_calc_ms: ['p(95)<180000'],
};

function fromBaseline(base) {
  const out = {};
  const name = (metric, tag) => (tag ? `${metric}{${TAG[metric]}:${tag}}` : metric);
  for (const [key, v] of Object.entries(base.times || {})) {
    const [metric, tag] = key.split('|');
    const limit = Math.max(FLOOR_MS, Math.ceil((v.max_ms * FACTOR) / 100) * 100);
    out[name(metric, tag)] = [`p(95)<${limit}`];
  }
  for (const [key, v] of Object.entries(base.rates || {})) {
    const [metric, tag] = key.split('|');
    // only parts that were always OK in the baseline get a limit (a part that already failed alone is a finding, not a limit)
    if (v.ok_share >= 1) out[name(metric, tag)] = ['rate>0.95'];
  }
  return out;
}

let thresholds = FALLBACK;
try {
  const base = JSON.parse(open('../data/baseline.local.json'));
  if (base.target && __ENV.TARGET && base.target !== __ENV.TARGET) {
    console.warn(`data/baseline.local.json is for "${base.target}", not "${__ENV.TARGET}" - using the placeholder limits`);
  } else if (Object.keys(base.times || {}).length) {
    thresholds = fromBaseline(base);
  }
} catch (e) { /* no baseline yet */ }

export const THRESHOLDS = thresholds;
