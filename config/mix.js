// Who does what in a MIXED run (-Flow mixed). Shares = the client's busiest-time numbers (answered 14 Dec 2026).
// Change the numbers below; nothing else needs to change. A share is a weight, not a user count:
// with -Vus 20 these shares give exactly 20 users, with -Vus 40 they are doubled (largest-remainder rounding).
// Weight 0 = flow left out of the mix.
// Mix per step (plan v2, 18 Dec 2026). Pick with -e MIX=5 or MIX=10; without it: 10 or more users -> the 10 mix, else the 5 mix.
// 5 users  = what the client does today (3 calculating / entering, 2 reports / viewing).
// 10 users = the client's request to test with more users (headroom): same shape, doubled, a bit more timecard entry.
const OFF = [
  ['timecard-copy', 0],        // off in the mixes (flow still works alone)
  ['search', 0],               // off (read-only covers viewing)
  ['admin-browse', 0],         // off: Admin-only list screens; the 2 admin logins are used by the reports users (flow works alone)
  ['banking', 0],              // off: the client makes ONE direct-deposit file a day, test it alone
  ['banking-build', 0],        // issue payments + build + approve + download + settle on a locked run (uses the run up; test alone)
  ['lock-invoice', 0],         // lock + invoice + void (each pass leaves a Voided run; test alone, not in the soak)
];
export const MIXES = {
  5: [['payroll-calc', 2], ['timecard-entry', 1], ['reports', 1], ['read-only', 1], ...OFF],
  10: [['payroll-calc', 3], ['timecard-entry', 3], ['reports', 2], ['read-only', 2], ...OFF],
};
export const MIX = MIXES[5]; // kept for older imports

export const DEFAULT_TOTAL = 5; // users when -Vus is not given

function mixFor(total) {
  const key = parseInt(__ENV.MIX || '', 10);
  if (key) {
    if (!MIXES[key]) throw new Error(`Unknown MIX ${key}. Use one of: ${Object.keys(MIXES).join(', ')}`);
    return MIXES[key];
  }
  return total >= 10 ? MIXES[10] : MIXES[5];
}

// largest-remainder split of `total` users over the weights
export function planFor(profile, vusEnv) {
  const active = mixFor(vusEnv > 0 ? vusEnv : DEFAULT_TOTAL).filter(([, w]) => w > 0);
  const wsum = active.reduce((s, [, w]) => s + w, 0);
  let counts;
  if (profile === 'check') {
    counts = active.map(() => 1); // dry run: every flow once, 1 user each
  } else {
    const total = vusEnv > 0 ? vusEnv : DEFAULT_TOTAL;
    const exact = active.map(([, w]) => (total * w) / wsum);
    counts = exact.map((x) => Math.floor(x));
    let left = total - counts.reduce((s, c) => s + c, 0);
    const order = exact.map((x, i) => [x - Math.floor(x), i]).sort((a, b) => b[0] - a[0]);
    for (let k = 0; left > 0; k = (k + 1) % order.length, left--) counts[order[k][1]]++;
  }
  let offset = 0;
  const plan = [];
  active.forEach(([flow], i) => {
    if (counts[i] > 0) {
      // offset = number of users before this flow: user numbers (= which login) follow the order of MIX
      plan.push({ flow, count: counts[i], offset });
      offset += counts[i];
    }
  });
  return plan;
}
