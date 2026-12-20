"""Summary of an r-step run (run.ps1 -Flow r-step -Samples or -Series).
usage: python rstep.py <result folder>

Per step size (runs:<N>): how many runs calculated ok, the time of a run from its click (median, p95, slowest), split first / re,
how long each user needed to click all its runs, and the time of the WHOLE step = earliest batch start (first click) to latest
batch end (last run done). Writes <folder>/rstep.txt. Read-only. The per-run time has the resolution of one polling round."""
import gzip, json, os, statistics, sys
from collections import defaultdict
from datetime import datetime

folder = sys.argv[1]
path = next((p for p in (os.path.join(folder, "series.json.gz"), os.path.join(folder, "samples.json")) if os.path.exists(p)), None)
if not path:
    sys.exit(f"no series.json.gz or samples.json in {folder} (run with -Samples or -Series)")


def ts(s):
    head, sep, tail = s.partition(".")
    if not sep:
        return datetime.fromisoformat(s).timestamp()
    i = 0
    while i < len(tail) and tail[i].isdigit():
        i += 1
    return datetime.fromisoformat(f"{head}.{tail[:i][:6].ljust(6, '0')}{tail[i:]}").timestamp()


calc, ok, fire, batch = defaultdict(lambda: defaultdict(list)), defaultdict(list), defaultdict(list), defaultdict(list)
sync = []
with (gzip.open if path.endswith(".gz") else open)(path, "rt", encoding="utf-8") as f:
    for raw in f:
        try:
            o = json.loads(raw)
        except ValueError:
            continue
        if o.get("type") != "Point":
            continue
        m, d = o["metric"], o["data"]
        tg = d.get("tags", {})
        n = tg.get("runs")
        if m == "r_calc_ms":
            calc[n][tg.get("kind", "?")].append(d["value"] / 1000)
        elif m == "r_calc_ok":
            ok[n].append(d["value"])
        elif m == "r_sync_ok":
            sync.append(d["value"])
        elif m == "r_fire_ms":
            fire[n].append(d["value"] / 1000)
        elif m == "r_batch_ms":
            end = ts(d["time"])
            batch[n].append((end - d["value"] / 1000, end, d["value"] / 1000))


def p95(v):
    v = sorted(v)
    return v[min(len(v) - 1, int(round(0.95 * (len(v) - 1))))]


out = []
for n in sorted(set(calc) | set(ok) | set(batch), key=lambda x: int(x or 0)):
    out.append(f"R-step with {n} runs")
    good = sum(1 for v in ok[n] if v)
    out.append(f"  runs calculated ok: {good} of {len(ok[n])}")
    for kind, v in sorted(calc[n].items()):
        out.append(f"  one run, click until Calculated ({kind}): n={len(v)} median {statistics.median(v):.1f} s, p95 {p95(v):.1f} s, slowest {max(v):.1f} s")
    if fire[n]:
        out.append(f"  a user clicked all its runs in: {', '.join(f'{x:.0f} s' for x in sorted(fire[n]))}")
    if batch[n]:
        start, end = min(b[0] for b in batch[n]), max(b[1] for b in batch[n])
        out.append(f"  users: {len(batch[n])}; per-user time first click to last run done: {', '.join(f'{b[2]:.0f} s' for b in sorted(batch[n], key=lambda b: b[2]))}")
        out.append(f"  WHOLE STEP, first click to last run done: {end - start:.0f} s ({(end - start) / 60:.1f} min)")
    out.append("")
if sync and not all(sync):
    out.insert(0, f"WARNING: {sum(1 for v in sync if not v)} of {len(sync)} users were NOT logged in at the sync time: their clicks are not aligned, the step time is not 'all at once'. Raise -RSync and run again.\n")
text = "\n".join(out) or "no r-step samples found"
print(text)
open(os.path.join(folder, "rstep.txt"), "w", encoding="utf-8").write(text + "\n")
