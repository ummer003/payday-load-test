"""Splits the samples of a long run into time buckets (default 60 min) so the first hour can be compared with the last.
usage: python hourly.py <result folder> [--bucket-min 60]

Reads <folder>/series.json.gz (run.ps1 -Series) or <folder>/samples.json (run.ps1 -Samples). Read-only on the app and on
the samples; writes <folder>/hourly.txt. For every metric (+ tag) it shows n, median and p95 per bucket, and for the ok-rates
the share OK per bucket. Rule from LOAD-TEST-PLAN-v2 section 7 (soak): the last bucket within 20 % of the first.
A bucket with fewer than MIN_N samples is marked '*' and is not judged (too few to compare)."""
import argparse, gzip, json, os, statistics, sys
from collections import defaultdict
from datetime import datetime

TIME = {  # metric -> tag that names the part (None = one number for the whole metric)
    "page_load_ms": "page", "search_ms": "page", "report_ms": "report", "banking_tab_ms": "tab",
    "timecard_copy_ms": None, "timecard_entry_ms": "day", "payroll_calc_ms": None, "lockinv_step_ms": "step",
    "big_step_ms": ("step", "kind", "workers"), "biglock_step_ms": "step",
    "r_calc_ms": ("runs", "kind"), "r_fire_ms": "runs", "r_batch_ms": "runs",
}
RATE = {"page_ok": "page", "search_ok": "page", "report_ok": "report", "banking_tab_ok": "tab", "timecard_copy_ok": None,
        "timecard_cleanup_ok": None, "timecard_entry_ok": "day", "timecard_entry_cleanup_ok": None, "payroll_calc_ok": None,
        "lockinv_step_ok": "step", "lockinv_cycle_ok": None, "big_step_ok": ("step", "kind", "workers"),
        "biglock_step_ok": "step", "biglock_cycle_ok": None, "r_calc_ok": "runs", "r_sync_ok": None}
LIMIT = 0.20   # last bucket may be at most 20 % slower than the first (plan section 7)
MIN_N = 10     # fewer samples in a bucket = not judged


def tagval(tags, spec):
    """spec = one tag name, or a tuple of tag names (joined with /), or None (one number for the whole metric)"""
    if not spec:
        return None
    if isinstance(spec, (tuple, list)):
        return "/".join(str(tags.get(x, "")) for x in spec)
    return tags.get(spec)

ap = argparse.ArgumentParser()
ap.add_argument("folder")
ap.add_argument("--bucket-min", type=int, default=60)
ap.add_argument("--min-n", type=int, default=MIN_N, help="samples a bucket needs to be judged (lower it only to test the script)")
a = ap.parse_args()
MIN_N = a.min_n

path = next((p for p in (os.path.join(a.folder, "series.json.gz"), os.path.join(a.folder, "samples.json")) if os.path.exists(p)), None)
if not path:
    sys.exit(f"no series.json.gz or samples.json in {a.folder} (run with -Series or -Samples)")
opener = gzip.open if path.endswith(".gz") else open


def ts(s):
    # k6 writes e.g. 2026-12-19T15:57:12.123456789+05:30 ; nanoseconds are cut to microseconds for fromisoformat
    head, sep, tail = s.partition(".")
    if not sep:
        return datetime.fromisoformat(s).timestamp()
    frac = ""
    i = 0
    while i < len(tail) and tail[i].isdigit():
        frac += tail[i]
        i += 1
    return datetime.fromisoformat(f"{head}.{frac[:6].ljust(6, '0')}{tail[i:]}").timestamp()


rows = []  # (time, metric, tag, value)
with opener(path, "rt", encoding="utf-8") as f:
    for raw in f:
        try:
            o = json.loads(raw)
        except ValueError:
            continue
        if o.get("type") != "Point":
            continue
        m = o["metric"]
        if m not in TIME and m not in RATE:
            continue
        d = o["data"]
        tags = d.get("tags", {})
        tagname = TIME.get(m) if m in TIME else RATE[m]
        # a report that hit the 120 s wait limit is a failure (report_ok shows it), not a speed
        if m == "report_ms" and d["value"] >= 119000:
            continue
        rows.append((ts(d["time"]), m, tagval(tags, tagname), d["value"]))

if not rows:
    sys.exit("no measured samples found in " + path)
t0 = min(r[0] for r in rows)
t1 = max(r[0] for r in rows)
size = a.bucket_min * 60
nb = int((t1 - t0) // size) + 1
data = defaultdict(lambda: [[] for _ in range(nb)])
for t, m, tag, v in rows:
    data[(m, tag)][int((t - t0) // size)].append(v)


def p95(v):
    v = sorted(v)
    return v[min(len(v) - 1, int(0.95 * len(v)))]


out = []
out.append(f"Hourly split of {path}")
out.append(f"first sample {datetime.fromtimestamp(t0):%Y-%m-%d %H:%M:%S}, last {datetime.fromtimestamp(t1):%H:%M:%S}, "
           f"{nb} bucket(s) of {a.bucket_min} min; last bucket is {((t1 - t0) - (nb - 1) * size) / 60:.0f} min long")
out.append(f"'*' = fewer than {MIN_N} samples, not judged. Rule: last bucket median within {int(LIMIT * 100)} % of first.")
out.append("")
bad = []
judged = 0
for (m, tag), buckets in sorted(data.items(), key=lambda kv: (kv[0][0], str(kv[0][1]))):
    name = f"{m}|{tag or ''}"
    if m in TIME:
        cells = []
        for b in buckets:
            cells.append("   -   " if not b else f"{statistics.median(b) / 1000:5.1f}/{p95(b) / 1000:4.1f}{'*' if len(b) < MIN_N else ' '}")
        first, last = buckets[0], buckets[-1]
        verdict = ""
        if nb > 1 and len(first) >= MIN_N and len(last) >= MIN_N:
            ch = statistics.median(last) / statistics.median(first) - 1
            judged += 1
            verdict = f"{ch:+.0%} {'OVER' if ch > LIMIT else 'ok'}"
            if ch > LIMIT:
                bad.append(f"{name} median {ch:+.0%}")
        out.append(f"{name:42s} n={sum(len(b) for b in buckets):5d}  " + "  ".join(cells) + f"   {verdict}")
    else:
        cells = [("  -  " if not b else f"{sum(b) / len(b):4.0%}{'*' if len(b) < MIN_N else ' '}") for b in buckets]
        out.append(f"{name:42s} n={sum(len(b) for b in buckets):5d}  ok-share per bucket: " + "  ".join(cells))
out.insert(4, "Times: median/p95 in seconds per bucket, then change of the last bucket vs the first.")
out.append("")
out.append("Verdict: " + ("last bucket slower than 20 % for: " + "; ".join(bad) if bad else
                          f"no metric over the 20 % rule ({judged} judged)" if judged else
                          "NOT JUDGED - " + ("only one bucket" if nb < 2 else f"no metric has {MIN_N}+ samples in both the first and last bucket")))
out.append(f"Judged metrics: {judged}")
text = "\n".join(out)
print(text)
open(os.path.join(a.folder, "hourly.txt"), "w", encoding="utf-8").write(text + "\n")
