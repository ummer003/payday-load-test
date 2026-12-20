"""Turns the samples of a baseline run (baseline.ps1) into data/baseline.local.json.
usage: python baseline.py <list file with 'flow|result folder' lines> <target>

For every metric + tag the file holds how many samples there were, the median and the slowest (max) time in ms, and for the
ok-rates the share of OK samples. config/thresholds.js turns these into limits (slowest x factor)."""
import json, os, statistics, sys
from collections import defaultdict

list_file, target = sys.argv[1], sys.argv[2]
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
times, rates, passes = defaultdict(list), defaultdict(list), defaultdict(int)


def tagval(tags, spec):
    """spec = one tag name, or a tuple of tag names (joined with /), or None (one number for the whole metric)"""
    if not spec:
        return None
    if isinstance(spec, (tuple, list)):
        return "/".join(str(tags.get(x, "")) for x in spec)
    return tags.get(spec)

for line in open(list_file, encoding="utf-8"):
    if "|" not in line:
        continue
    flow, folder = line.strip().split("|", 1)
    passes[flow] += 1
    path = os.path.join(folder, "samples.json")
    if not os.path.exists(path):
        print("no samples in", folder)
        continue
    with open(path, encoding="utf-8") as f:
        for raw in f:
            try:
                o = json.loads(raw)
            except ValueError:
                continue
            if o.get("type") != "Point":
                continue
            m, d = o["metric"], o["data"]
            tags = d.get("tags", {})
            if m in TIME:
                tag = TIME[m]
                # a report that hit the 120 s wait limit (still Queued) is a failure (report_ok shows it), not a speed:
                # it must not set the "slowest 1-user time" that the limits are built from
                if m == "report_ms" and d["value"] >= 119000:
                    continue
                times[(m, tagval(tags, tag))].append(d["value"])
            elif m in RATE:
                tag = RATE[m]
                rates[(m, tagval(tags, tag))].append(d["value"])

out = {"target": target, "passes": dict(passes), "times": {}, "rates": {}}
for (m, tag), vals in sorted(times.items(), key=lambda kv: (kv[0][0], str(kv[0][1]))):
    out["times"][f"{m}|{tag or ''}"] = {"n": len(vals), "median_ms": round(statistics.median(vals)), "max_ms": round(max(vals))}
for (m, tag), vals in sorted(rates.items(), key=lambda kv: (kv[0][0], str(kv[0][1]))):
    out["rates"][f"{m}|{tag or ''}"] = {"n": len(vals), "ok_share": round(sum(vals) / len(vals), 3)}
dest = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "baseline.local.json")
json.dump(out, open(dest, "w"), indent=1)
print("written", dest)
for k, v in out["times"].items():
    print(f"  {k:45s} n={v['n']:3d} median {v['median_ms']:>7} ms  max {v['max_ms']:>7} ms")
for k, v in out["rates"].items():
    if v["ok_share"] < 1:
        print(f"  NOT ALL OK: {k} {v['ok_share']:.0%} of {v['n']}")
