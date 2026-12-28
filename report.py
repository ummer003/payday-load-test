"""Builds ONE html report from the result folder(s) of a load test. Measure only: it shows the times that were taken, it does not judge.
usage: python report.py <result folder> [<result folder> ...] [--out file.html] [--title "text"]
       python report.py --all [--out file.html]        (every folder under results\\ that has samples.json / series.json.gz)

Read-only on the app and on the result files. Reads samples.json (run.ps1 default) or series.json.gz (soak).
Per run: every step with n, min, median, p95, max, error share. Several runs: one comparison table (1 user vs 5 vs 10 ...).
Soak (run longer than 1 h): median per hour for each step. The old limits of config/thresholds.js are shown only as a REFERENCE column.
The html has no outside links: it opens on any PC. Server numbers (CPU, memory, DB) are typed in by hand in the box at the end."""
import argparse, glob, gzip, html, json, os, re, statistics, sys
from collections import defaultdict
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
TIME = {  # metric -> tag(s) that name the step (None = one number for the whole metric)
    "page_load_ms": "page", "search_ms": ("page", "kind"), "report_ms": "report", "banking_tab_ms": "tab",
    "timecard_copy_ms": None, "timecard_entry_ms": "day", "timecard_save_ms": "day", "payroll_calc_ms": None, "lockinv_step_ms": "step", "bank_step_ms": ("step", "workers"),
    "big_step_ms": ("step", "kind", "workers"), "biglock_step_ms": "step",
    "r_calc_ms": ("runs", "kind"), "r_fire_ms": "runs", "r_batch_ms": "runs",
}
RATE = {"page_ok": "page", "search_ok": "page", "report_ok": "report", "banking_tab_ok": "tab", "timecard_copy_ok": None,
        "timecard_cleanup_ok": None, "timecard_entry_ok": "day", "timecard_entry_cleanup_ok": None, "payroll_calc_ok": None,
        "lockinv_step_ok": "step", "lockinv_cycle_ok": None, "bank_step_ok": ("step", "workers"), "bank_cycle_ok": None, "big_step_ok": ("step", "kind", "workers"),
        "biglock_step_ok": "step", "biglock_cycle_ok": None, "r_calc_ok": "runs", "r_sync_ok": None}
# ok-rate metric that belongs to a time metric (same step name) - to show the error share next to the times
OKOF = {"page_load_ms": "page_ok", "search_ms": "search_ok", "report_ms": "report_ok", "banking_tab_ms": "banking_tab_ok",
        "timecard_copy_ms": "timecard_copy_ok", "timecard_entry_ms": "timecard_entry_ok", "timecard_save_ms": "timecard_entry_ok", "payroll_calc_ms": "payroll_calc_ok",
        "lockinv_step_ms": "lockinv_step_ok", "bank_step_ms": "bank_step_ok", "big_step_ms": "big_step_ok", "biglock_step_ms": "biglock_step_ok", "r_calc_ms": "r_calc_ok"}


def tagval(tags, spec):
    if not spec:
        return ""
    if isinstance(spec, (tuple, list)):
        return "/".join(str(tags.get(x, "")) for x in spec)
    return str(tags.get(spec, ""))


def ts(s):
    head, sep, tail = s.partition(".")
    if not sep:
        return datetime.fromisoformat(s).timestamp()
    frac, i = "", 0
    while i < len(tail) and tail[i].isdigit():
        frac += tail[i]
        i += 1
    return datetime.fromisoformat(f"{head}.{frac[:6].ljust(6, '0')}{tail[i:]}").timestamp()


def pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, int(q * len(v)))]


def reference_limits():
    """{ 'metric|tag': seconds } from config/thresholds.js (p(95)<N lines). Reference only, never used to judge."""
    out = {}
    p = os.path.join(HERE, "config", "thresholds.js")
    if not os.path.exists(p):
        return out
    for line in open(p, encoding="utf-8"):
        m = re.match(r"\s*'?([a-z_]+)(?:\{[a-z]+:([^}]+)\})?'?:\s*\['p\(95\)<(\d+)'\]", line)
        if m:
            out[f"{m.group(1)}|{m.group(2) or ''}"] = int(m.group(3)) / 1000
    return out


def load_run(folder):
    path = next((p for p in (os.path.join(folder, "series.json.gz"), os.path.join(folder, "samples.json")) if os.path.exists(p)), None)
    if not path:
        return None
    opener = gzip.open if path.endswith(".gz") else open
    times, oks = defaultdict(list), defaultdict(list)   # (metric, tag) -> [(t, value)]
    failed = defaultdict(list)                          # time of attempts tagged ok=false (timeout, error): kept OUT of the step times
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
            if m in TIME:
                # a report that waited the full 120 s was never ready: counted as a failure by report_ok, not as a time
                if m == "report_ms" and d["value"] >= 119000:
                    continue
                (failed if tags.get("ok") == "false" else times)[(m, tagval(tags, TIME[m]))].append((ts(d["time"]), d["value"]))
            else:
                oks[(m, tagval(tags, RATE[m]))].append((ts(d["time"]), d["value"]))
    if not times and not oks and not failed:
        return None
    allt = [t for v in list(times.values()) + list(oks.values()) + list(failed.values()) for t, _ in v]
    name = os.path.basename(os.path.normpath(folder))
    m = re.match(r"(\d{8})-(\d{6})-(.+?)-(check|smoke|load|stress|spike|soak)-(.+)$", name)
    info = {"folder": name, "path": folder, "t0": min(allt), "t1": max(allt), "times": times, "oks": oks, "failed": failed,
            "date": "", "flow": "", "profile": "", "target": ""}
    if m:
        info.update(date=f"{m.group(1)[:4]}-{m.group(1)[4:6]}-{m.group(1)[6:]} {m.group(2)[:2]}:{m.group(2)[2:4]}",
                    flow=m.group(3), profile=m.group(4), target=m.group(5))
    # users: from summary.json (vus_max) when present
    try:
        s = json.load(open(os.path.join(folder, "summary.json"), encoding="utf-8"))
        info["users"] = int(s["metrics"]["vus_max"]["value"])
    except Exception:
        info["users"] = None
    return info


def stats(vals):
    v = [x for _, x in vals]
    return {"n": len(v), "min": min(v), "med": statistics.median(v), "p95": pct(v, 0.95), "max": max(v)}


def okshare(run, metric, tag):
    o = run["oks"].get((OKOF.get(metric, ""), tag))
    if not o:
        return None
    return sum(1 for _, x in o if x >= 1) / len(o)


def fmt(ms):
    return f"{ms / 1000:.2f}"


def e(x):
    return html.escape(str(x))


CSS = """body{font:14px/1.45 Segoe UI,Arial,sans-serif;margin:24px;color:#1b2430;max-width:1250px}
h1{margin:0 0 4px}h2{margin-top:34px;border-bottom:2px solid #1f4e79;padding-bottom:4px;color:#1f4e79}h3{margin:22px 0 6px}
table{border-collapse:collapse;margin:8px 0 14px;font-size:13px}th,td{border:1px solid #cfd6df;padding:4px 9px;text-align:right}
th{background:#eaf0f7}td.l,th.l{text-align:left}tr:hover td{background:#f6f9fc}.muted{color:#6b7684}
.bar{display:inline-block;height:10px;background:#2f7fc1;vertical-align:middle;min-width:1px}.slow td{background:#fff6e0}
.note{background:#f3f6fa;border-left:4px solid #1f4e79;padding:8px 12px;margin:10px 0}.err{color:#b00020;font-weight:600}
textarea{width:100%;height:110px;font:13px Consolas,monospace}"""


def run_section(run, ref, n):
    rows = []
    for (m, tag), vals in sorted(run["times"].items(), key=lambda kv: (kv[0][0], kv[0][1])):
        s = stats(vals)
        rows.append((m, tag, s, okshare(run, m, tag)))
    top = max((r[2]["p95"] for r in rows), default=1) or 1
    h = [f"<h3>{n}. {e(run['folder'])}</h3>",
         f"<p class='muted'>{e(run['date'])} | flow <b>{e(run['flow'])}</b> | profile {e(run['profile'])} | env {e(run['target'])}"
         f" | users {run['users'] if run['users'] else '?'} | samples {datetime.fromtimestamp(run['t0']):%H:%M:%S} - "
         f"{datetime.fromtimestamp(run['t1']):%H:%M:%S} ({(run['t1'] - run['t0']) / 60:.0f} min)</p>",
         "<table><tr><th class='l'>Step</th><th>n</th><th>min s</th><th>median s</th><th>p95 s</th><th>max s</th><th>OK share</th><th>failed tries (max s)</th>"
         "<th class='l'>p95 bar</th><th>old limit s (ref)</th></tr>"]
    for m, tag, s, ok in rows:
        r = ref.get(f"{m}|{tag}")
        fl = run["failed"].get((m, tag))
        flc = f"<span class='err'>{len(fl)} ({fmt(max(v for _, v in fl))})</span>" if fl else "-"
        okc = "" if ok is None else (f"<span class='err'>{ok:.0%}</span>" if ok < 0.99 else f"{ok:.0%}")
        h.append(f"<tr><td class='l'>{e(m)}{' | ' + e(tag) if tag else ''}</td><td>{s['n']}</td><td>{fmt(s['min'])}</td>"
                 f"<td>{fmt(s['med'])}</td><td>{fmt(s['p95'])}</td><td>{fmt(s['max'])}</td><td>{okc or '-'}</td><td>{flc}</td>"
                 f"<td class='l'><span class='bar' style='width:{int(200 * s['p95'] / top)}px'></span></td>"
                 f"<td>{'%.1f' % r if r else '-'}</td></tr>")
    h.append("</table>")
    # steps that only ever failed (no good time at all)
    only = [(m, tag, fl) for (m, tag), fl in run["failed"].items() if (m, tag) not in run["times"]]
    for m, tag, fl in sorted(only):
        h.append(f"<p class='err'>{e(m)}{' | ' + e(tag) if tag else ''}: no successful time, {len(fl)} failed attempt(s), longest {fmt(max(v for _, v in fl))} s</p>")
    # failed samples that have no time metric (ok-rates only)
    bad = [(m, tag, sum(1 for _, x in v if x < 1), len(v)) for (m, tag), v in run["oks"].items() if any(x < 1 for _, x in v)]
    if bad:
        h.append("<p class='err'>Failed steps (ok-rate metrics with at least one failure):</p><table><tr><th class='l'>Metric</th><th>failed</th><th>of</th></tr>")
        for m, tag, f, tot in sorted(bad):
            h.append(f"<tr><td class='l'>{e(m)}{' | ' + e(tag) if tag else ''}</td><td>{f}</td><td>{tot}</td></tr>")
        h.append("</table>")
    # soak: hourly medians
    if run["t1"] - run["t0"] > 5400:
        size = 3600
        nb = int((run["t1"] - run["t0"]) // size) + 1
        h.append("<p><b>Median s per hour</b> (long run: does it slow down?)</p><table><tr><th class='l'>Step</th>" +
                 "".join(f"<th>h{i + 1}</th>" for i in range(nb)) + "<th>last vs first</th></tr>")
        for (m, tag), vals in sorted(run["times"].items()):
            b = [[] for _ in range(nb)]
            for t, v in vals:
                b[int((t - run["t0"]) // size)].append(v)
            meds = [statistics.median(x) if len(x) >= 10 else None for x in b]
            ch = f"{meds[-1] / meds[0] - 1:+.0%}" if meds[0] and meds[-1] else "-"
            h.append(f"<tr><td class='l'>{e(m)}{' | ' + e(tag) if tag else ''}</td>" +
                     "".join(f"<td>{fmt(x) if x else '-'}</td>" for x in meds) + f"<td>{ch}</td></tr>")
        h.append("</table><p class='muted'>An hour with fewer than 10 samples shows '-'.</p>")
    return "\n".join(h)


def comparison(runs):
    keys = sorted({k for r in runs for k in r["times"]})
    if len(runs) < 2 or not keys:
        return ""
    h = ["<h2>Comparison of runs (median / p95 in seconds)</h2><table><tr><th class='l'>Step</th>"]
    for i, r in enumerate(runs):
        h.append(f"<th>#{i + 1}<br><span class='muted'>{e(r['flow'])} {r['users'] or '?'}u</span></th>")
    h.append("<th>p95 last vs first</th></tr>")
    for k in keys:
        cells, p = [], []
        for r in runs:
            v = r["times"].get(k)
            if v:
                s = stats(v)
                cells.append(f"<td>{fmt(s['med'])} / {fmt(s['p95'])}</td>")
                p.append(s["p95"])
            else:
                cells.append("<td>-</td>")
        ch = f"{p[-1] / p[0]:.1f}x" if len(p) > 1 and p[0] else "-"
        h.append(f"<tr><td class='l'>{e(k[0])}{' | ' + e(k[1]) if k[1] else ''}</td>{''.join(cells)}<td>{ch}</td></tr>")
    h.append("</table><p class='muted'>Runs with different flows share only the steps they both measured.</p>")
    return "\n".join(h)


def slowest(runs, ref):
    allrows = []
    for i, r in enumerate(runs):
        for (m, tag), vals in r["times"].items():
            s = stats(vals)
            allrows.append((s["p95"], i + 1, m, tag, s))
    allrows.sort(reverse=True)
    h = ["<h2>Slowest steps (top 10 by p95)</h2><table><tr><th>Run</th><th class='l'>Step</th><th>n</th><th>median s</th><th>p95 s</th><th>max s</th></tr>"]
    for p95, i, m, tag, s in allrows[:10]:
        h.append(f"<tr><td>#{i}</td><td class='l'>{e(m)}{' | ' + e(tag) if tag else ''}</td><td>{s['n']}</td><td>{fmt(s['med'])}</td>"
                 f"<td>{fmt(p95)}</td><td>{fmt(s['max'])}</td></tr>")
    h.append("</table>")
    return "\n".join(h)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folders", nargs="*")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--env", default="", help="with --all: only result folders of this target (folder name ends with -<env>, e.g. loadenv)")
    ap.add_argument("--exclude", default="", help="comma-separated folder names (or parts of them) to leave out, e.g. the failed first attempts")
    ap.add_argument("--out", default="")
    ap.add_argument("--title", default="PayDay load test report")
    ap.add_argument("--notes", default="", help="text file whose content pre-fills the 'Notes for dev and ops' box (findings, ops server numbers)")
    a = ap.parse_args()
    notes_text = open(a.notes, encoding='utf-8').read() if a.notes else ''
    folders = list(a.folders)
    if a.all:
        folders += sorted(os.path.dirname(p) for p in glob.glob(os.path.join(HERE, "results", "*", "samples.json")) +
                          glob.glob(os.path.join(HERE, "results", "*", "series.json.gz")))
        if a.env:
            folders = [f for f in folders if os.path.basename(f).endswith("-" + a.env)]
        skip = [x for x in a.exclude.split(",") if x]
        folders = [f for f in folders if not any(x in os.path.basename(f) for x in skip)]
    if not folders:
        sys.exit("give at least one result folder, or --all")
    runs = [r for r in (load_run(f) for f in folders) if r]
    if not runs:
        sys.exit("no samples.json / series.json.gz with measured steps in the given folders (run.ps1 saves them by default)")
    runs.sort(key=lambda r: r["t0"])
    ref = reference_limits()
    out = a.out or (os.path.join(runs[0]["path"], "LOAD-TEST-REPORT.html") if len(runs) == 1 else os.path.join(HERE, "results", "LOAD-TEST-REPORT.html"))
    tot = sum(sum(len(v) for v in r["times"].values()) for r in runs)
    h = [f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{e(a.title)}</title><style>{CSS}</style></head><body>",
         f"<h1>{e(a.title)}</h1><p class='muted'>Built {datetime.now():%Y-%m-%d %H:%M} | {len(runs)} run(s) | {tot} timed samples</p>",
         "<div class='note'><b>Measure only.</b> Every number below is a time that was taken in the run. Nothing is marked pass or fail. "
         "The 'old limit' column is the earlier expected time from config/thresholds.js, shown for reference only. "
         "All times in seconds; p95 = 95 % of the samples were faster than this. Step times use successful attempts only; a failed attempt (timeout, error page) is listed in its own column so it does not inflate the times.</div>",
         "<h2>Runs</h2><table><tr><th>#</th><th class='l'>Folder</th><th>Date</th><th class='l'>Flow</th><th>Profile</th><th>Users</th><th>Length min</th></tr>"]
    for i, r in enumerate(runs):
        h.append(f"<tr><td>{i + 1}</td><td class='l'>{e(r['folder'])}</td><td>{e(r['date'])}</td><td class='l'>{e(r['flow'])}</td>"
                 f"<td>{e(r['profile'])}</td><td>{r['users'] or '?'}</td><td>{(r['t1'] - r['t0']) / 60:.0f}</td></tr>")
    h.append("</table>")
    h.append(slowest(runs, ref))
    h.append(comparison(runs))
    h.append("<h2>Every step, per run</h2>")
    for i, r in enumerate(runs):
        h.append(run_section(r, ref, i + 1))
    h.append("<h2>Notes for dev and ops</h2><div class='note'>Type findings here before sending (this box is not saved by the page; copy the text out). "
             "Server numbers for the same time window (CPU %, memory, DB connections) come from the dev / ops monitor, not from this test.</div>"
             "<textarea rows='30' placeholder='Dev: slow or failing steps ...&#10;Ops: server CPU / memory / DB for each run ...'>" + e(notes_text) + "</textarea>")
    h.append("</body></html>")
    open(out, "w", encoding="utf-8").write("\n".join(h))
    print(f"Report: {out}")


main()
