// Test types. Pick one with -e PROFILE=<name>; nothing runs without it.
// User counts / durations are PLACEHOLDERS until dev gives expected numbers.
// -e VUS=<n> overrides the main user count of a profile (in a mixed run: the TOTAL, split by config/mix.js).

const browserOpts = { browser: { type: 'chromium' } };

function vusEnv() {
  const n = parseInt(__ENV.VUS || '', 10);
  return n > 0 ? n : 0;
}

// each profile takes n = number of users (for a single flow: -Vus or the default; for a mixed run: that flow's share)
const PROFILES = {
  // n users, 1 pass each: proves the scripts work. Not a load test.
  check: (n) => ({ executor: 'per-vu-iterations', vus: n || 1, iterations: 1, maxDuration: '10m' }),

  // a few users for a short time
  smoke: (n) => ({ executor: 'constant-vus', vus: n || 2, duration: '2m' }),

  // expected normal load
  load: (n) => ({
    executor: 'ramping-vus', startVUs: 0, gracefulRampDown: '1m',
    stages: [{ duration: '5m', target: n || 10 }, { duration: '20m', target: n || 10 }, { duration: '2m', target: 0 }],
  }),

  // keep adding users until it breaks
  stress: (n) => {
    const top = n || 30;
    return {
      executor: 'ramping-vus', startVUs: 0, gracefulRampDown: '1m',
      stages: [
        { duration: '5m', target: Math.ceil(top / 4) },
        { duration: '5m', target: Math.ceil(top / 2) },
        { duration: '5m', target: Math.ceil((top * 3) / 4) },
        { duration: '5m', target: top },
        { duration: '3m', target: 0 },
      ],
    };
  },

  // sudden jump (e.g. everyone running payroll on payday morning)
  spike: (n) => ({
    executor: 'ramping-vus', startVUs: 1, gracefulRampDown: '1m',
    stages: [{ duration: '1m', target: 1 }, { duration: '30s', target: n || 20 }, { duration: '3m', target: n || 20 }, { duration: '1m', target: 1 }],
  }),

  // normal load for a long time (memory leaks, slow-down)
  soak: (n) => ({ executor: 'constant-vus', vus: n || 10, duration: __ENV.DURATION || '2h' }),
};

// ---- mixed run: ONE SCENARIO PER USER ----
// k6 numbers its virtual users in an unpredictable order, so a flow cannot work out "I am payroll user 3" from the number.
// Each user therefore gets its own 1-user scenario that carries its flow, its number in the whole test and its number in the
// flow (as scenario env USER_FLOW / USER_VU / USER_LOCAL). The ramp-up of the profile is made with start times:
// users do not all start at once (every user is a real Chrome window; 7 at once overloaded this PC, 11 Dec).
const STAGGER = parseInt(__ENV.STAGGER || '10', 10); // seconds between two user starts (at least)

function seconds(text, fallback) { // "90s" "30m" "2h" "4h"
  const m = /^(\d+)\s*([smh])$/.exec(text || '');
  return m ? parseInt(m[1], 10) * { s: 1, m: 60, h: 3600 }[m[2]] : fallback;
}

// {start, length} in seconds for user i of n (0-based); mirrors the stages of the single-flow profiles above
const WINDOWS = {
  check: (i) => ({ start: i * STAGGER, length: 0 }),                                   // length 0 = a single pass
  smoke: (i) => ({ start: i * STAGGER, length: 120 }),
  load: (i, n) => { const s = Math.max(i * STAGGER, Math.round((300 * i) / n)); return { start: s, length: 1500 - s }; },
  stress: (i, n) => { const s = Math.max(i * STAGGER, Math.floor((4 * i) / n) * 300); return { start: s, length: 1200 - s }; },
  spike: (i, n) => (i === 0 ? { start: 0, length: 330 } : { start: 60 + Math.round((30 * i) / n), length: 270 - Math.round((30 * i) / n) }),
  soak: (i) => ({ start: i * STAGGER, length: seconds(__ENV.DURATION, 7200) - i * STAGGER }),
};

export function buildScenarios(name, plan) {
  if (!name) throw new Error(`Set a profile: -e PROFILE=<${Object.keys(PROFILES).join('|')}>`);
  const make = PROFILES[name];
  if (!make) throw new Error(`Unknown PROFILE "${name}". Use one of: ${Object.keys(PROFILES).join(', ')}`);
  if (!plan) return { [name]: { ...make(vusEnv()), options: browserOpts } };
  // plan = [{flow, count, offset}] from config/mix.js: expand to one scenario per user
  const users = [];
  for (const p of plan) for (let k = 0; k < p.count; k++) users.push({ flow: p.flow, local: k, vu: p.offset + k });
  const out = {};
  for (const u of users) {
    const w = WINDOWS[name](u.vu, users.length);
    const scenario = w.length === 0
      ? { executor: 'per-vu-iterations', vus: 1, iterations: 1, maxDuration: '10m' }
      : { executor: 'constant-vus', vus: 1, duration: `${Math.max(w.length, 30)}s` };
    out[`u${String(u.vu + 1).padStart(2, '0')}_${u.flow}`] = {
      ...scenario, startTime: `${w.start}s`, exec: 'mixed', options: browserOpts,
      env: { USER_FLOW: u.flow, USER_VU: String(u.vu), USER_LOCAL: String(u.local) },
    };
  }
  return out;
}
