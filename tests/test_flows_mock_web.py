"""Runs the r-step and big-run flows in headless Chrome (k6 browser) against a MOCK web page. The real app is not involved.

  python tests/test_flows_mock_web.py [--keep] [calc_seconds]     # exit 0 = passed, 1 = failed, 0 + "SKIPPED" if k6 is not installed

The mock page imitates what the flows need: a login form, a payroll-run screen ("Pay Period", Calculate / Re-Calculate, Queued,
Calculating, Calculated, Lock Run) and a calculation queue that handles ONE run at a time (like the dev setup's solo worker).
It copies main.js, flows/, lib/, config/ to a temp folder and points that copy's environment at the mock: no project file is changed.
Rerun after every change to main.js, flows/, lib/, run.ps1 flow lists. It checks the flow LOGIC (login, sync, fire, collect, tags,
metrics, rstep.py); it cannot show that the real screens have the same buttons and texts.
Note: the mock page does not refresh itself, so big-run's calculate time here is its 30 s reload, not the 2 s the mock takes."""
import json, os, re, shutil, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from queue import Queue

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
args = [a for a in sys.argv[1:] if not a.startswith("--")]
CALC_S = float(args[0]) if args else 2.0
if not shutil.which("k6"):
    print("SKIPPED: k6 is not installed (winget install k6 --source winget)")
    sys.exit(0)

state, q, lock = {"dead": "CALCULATED"}, Queue(), threading.Lock()
login_delay = [0.0]  # seconds the mock login page takes (set per test)


def worker():  # ONE calculation at a time
    while True:
        rid = q.get()
        with lock:
            state[rid] = "CALCULATING"
        time.sleep(CALC_S)
        with lock:
            state[rid] = "CALCULATED"


threading.Thread(target=worker, daemon=True).start()
LOGIN = """<html><body><main><h1>Sign in</h1><form onsubmit="location='/projects';return false"><input type="email" name="email">
<input type="password" placeholder="Enter your password"><button type="submit">Sign in</button></form></main></body></html>"""


def run_page(rid):
    st = state.get(rid, "DRAFT")
    if rid == "dead":  # a run whose Re-Calculate click does nothing: no Queued / Calculating ever appears
        return "<html><body><main><h1>Payroll Run</h1><p>Pay Period Dec 6 - Dec 12</p><span>Calculated</span><button>Re-Calculate</button><button>Lock Run</button></main></body></html>"
    body = {"DRAFT": '<button id="c">Calculate</button>', "QUEUED": "<span>Queued</span>", "CALCULATING": "<span>Calculating</span>",
            "CALCULATED": '<span>Calculated</span><button id="c">Re-Calculate</button><button>Lock Run</button>'}[st]
    return f"""<html><body><main><h1>Payroll Run</h1><p>Pay Period Dec 6 - Dec 12</p>{body}</main><script>
var c=document.getElementById('c'); if(c) c.onclick=async function(){{ await fetch('/calc/{rid}',{{method:'POST'}});
document.querySelector('main').insertAdjacentHTML('beforeend','<span>Queued</span>'); c.disabled=true; }};</script></body></html>"""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, html, code=200):
        b = html.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path.startswith("/login"):
            time.sleep(login_delay[0])
            return self.send(LOGIN)
        if "/runs/missing" in self.path:
            return self.send("nope", 404)
        m = re.match(r"^/projects/[^/]+/payroll/runs/([^/?]+)", self.path)
        if m:
            return self.send(run_page(m.group(1)))
        if self.path.startswith("/projects"):
            return self.send("<html><body><main><h1>Projects</h1></main></body></html>")
        self.send("nope", 404)

    def do_POST(self):
        m = re.match(r"^/calc/(.+)$", self.path)
        if m:
            with lock:
                state[m.group(1)] = "QUEUED"
            q.put(m.group(1))
            return self.send("{}")
        self.send("nope", 404)


srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"
TMP = tempfile.mkdtemp(prefix="lt-webtest-")
P = os.path.join(TMP, "proj")
os.makedirs(P + "/data")
for d in ("flows", "lib", "config"):
    shutil.copytree(f"{ROOT}/{d}", f"{P}/{d}")
shutil.copy(f"{ROOT}/main.js", P)
open(P + "/config/environments.js", "w").write(
    f"export const ENVIRONMENTS = {{ local03: {{ name: 'MOCK', baseUrl: '{base}', allowed: true }} }};\n"
    "export function getEnv() { const e = ENVIRONMENTS[__ENV.TARGET || 'local03']; return { key: 'local03', ...e }; }\n")
json.dump({"users": [{"email": f"u{i}@x.com", "password": "pw"} for i in range(3)]}, open(P + "/data/users-10.local.json", "w"))
runs = [{"project": f"LT-Big-0025{'' if i == 0 else '-' + str(i)}", "workers": 25, "index": i, "start": "2026-12-06", "end": "2026-12-12",
         "pay_date": "2026-12-30", "path": f"/projects/p{i}/payroll/runs/r{i}"} for i in range(6)]
runs.append({"project": "LT-Dead-0026", "workers": 26, "index": 0, "start": "2026-12-06", "end": "2026-12-12", "pay_date": "2026-12-30", "path": "/projects/pd/payroll/runs/dead"})
runs.append({"project": "LT-Missing-0177", "workers": 177, "start": "2026-12-06", "end": "2026-12-12", "pay_date": "2026-12-30", "path": "/projects/px/payroll/runs/missing"})
runs.append({"project": "LT-Big-0175", "workers": 175, "start": "2026-12-06", "end": "2026-12-12", "pay_date": "2026-12-30", "path": "/projects/pb/payroll/runs/rb"})
json.dump({"target": "local03", "runs": runs}, open(P + "/data/bigprojects.local.json", "w"))
# data for the "pages that do not open" section (every path leads to a page that is missing or has nothing to work with)
json.dump({"users": [{"email": f"admin{i}@x.com", "password": "pw"} for i in range(2)]}, open(P + "/data/users.local.json", "w"))
json.dump({"target": "local03", "items": [{"project": "LT-Proj-0001", "worker": "LT W001-01", "entry_week_start": "2027-01-03", "week_start": "2026-12-13",
                                          "week_label": "13 Dec - 19 Dec 2026", "path": "/projects/px/engagements/e1"}]}, open(P + "/data/timecards.local.json", "w"))
json.dump({"target": "local03", "runs": [{"project": "LT-Proj-0001", "start": "2026-12-06", "end": "2026-12-12", "pay_date": "2026-12-30",
                                         "path": "/projects/px/payroll/runs/missing"}]}, open(P + "/data/runs.local.json", "w"))
FAILS, PASSES = [], 0


def ok(name, cond, detail=""):
    global PASSES
    if cond:
        PASSES += 1
        print(f"  PASS  {name}")
    else:
        FAILS.append(name)
        print(f"  FAIL  {name}" + (f": {detail}" if detail else ""))


def k6(name, *envs):
    out = os.path.join(TMP, "out-" + name)
    os.makedirs(out)
    cmd = ["k6", "run", "-e", "PROFILE=check", "-e", "TARGET=local03", "-e", "USERS_FILE=users-10.local.json", "-e", "OUT_DIR=" + out.replace("\\", "/"),
           "--no-thresholds", "--out", f"json={out}/samples.json"]
    for e in envs:
        cmd += ["-e", e]
    r = subprocess.run(cmd + ["main.js"], cwd=P, capture_output=True, text=True, env=dict(os.environ, K6_BROWSER_HEADLESS="true"), timeout=300)
    return r, out, r.stdout + r.stderr


def k6_start(name, *envs):
    """same as k6() but does not wait: returns (process, out folder)"""
    out = os.path.join(TMP, "out-" + name)
    os.makedirs(out)
    cmd = ["k6", "run", "-e", "PROFILE=check", "-e", "TARGET=local03", "-e", "USERS_FILE=users-10.local.json", "-e", "OUT_DIR=" + out.replace("\\", "/"),
           "--no-thresholds", "--out", f"json={out}/samples.json"]
    for e in envs:
        cmd += ["-e", e]
    return subprocess.Popen(cmd + ["main.js"], cwd=P, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            env=dict(os.environ, K6_BROWSER_HEADLESS="true")), out


def points(out, metric):
    return [json.loads(l)["data"] for l in open(out + "/samples.json") if f'"{metric}"' in l and '"Point"' in l]


print("== pages that do not open / nothing to work with: every flow must leave FAILED samples, never nothing")
# k6 judges a rate threshold over zero samples as passed, so a flow that returns early without a sample shows green
CASES = [("payroll-calc", "payroll_calc_ok"), ("timecard-copy", "timecard_copy_ok"), ("timecard-entry", "timecard_entry_ok"),
         ("reports", "report_ok"), ("banking", "banking_tab_ok"), ("search", "search_ok")]
procs = [(flow, metric) + k6_start("silent-" + flow, "FLOW=" + flow) for flow, metric in CASES]
for flow, metric, proc, out in procs:
    proc.communicate(timeout=300)
    vals = [p["value"] for p in points(out, metric)]
    ok(f"{flow}: {metric} has failed samples and no success", len(vals) >= 1 and all(v == 0 for v in vals), f"{vals}")
if os.environ.get("ONLY") == "silent":
    print(f"\n{PASSES} passed, {len(FAILS)} failed" + (": " + "; ".join(FAILS) if FAILS else ""))
    shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(1 if FAILS else 0)

print("== r-step: 2 users, 6 runs, one calculation at a time")
r, out, text = k6("rstep", "FLOW=r-step", "VUS=2", "R_RUNS=6", "R_SYNC_S=25")
ok("k6 exit 0, no warnings", r.returncode == 0 and "level=warn" not in text, text[-600:])
okv = [p["value"] for p in points(out, "r_calc_ok")]
ok("all 6 runs calculated ok", len(okv) == 6 and all(v == 1 for v in okv), str(okv))
calc = points(out, "r_calc_ms")
ok("6 per-run times, all tagged first, runs:6", len(calc) == 6 and all(p["tags"].get("kind") == "first" and p["tags"].get("runs") == "6" for p in calc))
ok("the queue shows: slowest run took about 6 x calc time", max(p["value"] for p in calc) / 1000 >= CALC_S * 5, f"{max(p['value'] for p in calc) / 1000:.1f} s")
s = subprocess.run([sys.executable, "-I", ROOT + "/rstep.py", out], capture_output=True, text=True).stdout
m = re.search(r"WHOLE STEP, first click to last run done: (\d+) s", s)
ok("rstep.py: 6 of 6, whole step close to 6 x calc time", "6 of 6" in s and bool(m) and CALC_S * 5 <= int(m.group(1)) <= CALC_S * 6 + 20, s)

print("== big-run: two passes on the same run")
r1, o1, t1 = k6("big1", "FLOW=big-run", "BIG_WORKERS=175")
r2, o2, t2 = k6("big2", "FLOW=big-run", "BIG_WORKERS=175")
k1 = [p["tags"].get("kind") for p in points(o1, "big_step_ms")]
k2 = [p["tags"].get("kind") for p in points(o2, "big_step_ms")]
ok("pass 1 is tagged first, pass 2 re", r1.returncode == 0 and r2.returncode == 0 and k1 == ["first"] and k2 == ["re"], f"{k1} {k2} {t1[-200:]}")
ok("big_step_ok recorded true", all(p["value"] == 1 for p in points(o1, "big_step_ok")) and points(o1, "big_step_ok") != [])

print("== a run that cannot be confirmed or opened must count as FAILED, not vanish")
r4, o4, t4 = k6("dead", "FLOW=r-step", "VUS=1", "R_WORKERS=26", "R_SYNC_S=15")
okd = [p["value"] for p in points(o4, "r_calc_ok")]
ok("r-step: click without Queued/Calculating: one failed r_calc_ok, nothing timed",
   okd == [0] and points(o4, "r_calc_ms") == [] and "not timed, counted as failed" in t4, f"{okd} {t4[-300:]}")
r5, o5, t5 = k6("missing", "FLOW=big-run", "BIG_WORKERS=177")
okm = [p["value"] for p in points(o5, "big_step_ok")]
ok("big-run: page does not open: a failed big_step_ok sample exists (no empty rate)", okm == [0], f"{okm} {t5[-300:]}")
login_delay[0] = 9.0  # this user logs in about 9 s after the 1 s sync moment
r6, o6, t6 = k6("late", "FLOW=r-step", "VUS=1", "R_RUNS=1", "R_SYNC_S=1")
login_delay[0] = 0.0
sy = [p["value"] for p in points(o6, "r_sync_ok")]
s6 = subprocess.run([sys.executable, "-I", ROOT + "/rstep.py", o6], capture_output=True, text=True).stdout
ok("r-step: a user logged in after the sync moment: r_sync_ok false, rstep.py warns", sy == [0] and "WARNING" in s6 and "NOT logged in" in s6, f"{sy} {s6[:200]}")
fire, batch = points(out, "r_fire_ms"), points(out, "r_batch_ms")
ok("r-step: fire time (first to last click) is shorter than the batch time", all(f["value"] < b["value"] for f in fire for b in batch) and fire != [])

print("== data without a project of the wanted size must stop the run")
r3, o3, t3 = k6("nosize", "FLOW=r-step", "VUS=1", "R_WORKERS=99")
ok("r-step refuses when no project has that size", r3.returncode != 0 and "r-step:" in t3 and "99 workers" in t3, t3[-300:])

print(f"\n{PASSES} passed, {len(FAILS)} failed" + (": " + "; ".join(FAILS) if FAILS else ""))
if "--keep" not in sys.argv:
    shutil.rmtree(TMP, ignore_errors=True)
else:
    print("kept", TMP)
sys.exit(1 if FAILS else 0)
