#!/usr/bin/env python3
"""Linux version of precheck.ps1 (the Windows file is unchanged). READ-ONLY: one HTTP GET to the app start page,
reads data/ and config/, lists processes. Usage:
  python3 precheck-linux.py [-Target local03] [-Flow mixed] [-Vus 5] [-UsersFile users.local.json]
Result lines: OK / WARN / FAIL. Exit code 1 if any FAIL."""
import argparse, json, os, re, shutil, subprocess, sys, urllib.request, datetime

ap = argparse.ArgumentParser()
for n, d in (("Target", "local03"), ("Flow", "mixed"), ("UsersFile", "users.local.json")):
    ap.add_argument("-" + n, "--" + n.lower(), dest=n, default=d)
ap.add_argument("-Vus", "--vus", dest="Vus", type=int, default=5)
a = ap.parse_args()
here = os.path.dirname(os.path.abspath(__file__))
fail = warn = 0

def say(level, text):
    global fail, warn
    fail += level == "FAIL"; warn += level == "WARN"
    col = {"OK": "32", "WARN": "33", "FAIL": "31"}[level]
    print(f"\033[{col}m{level:<5} {text}\033[0m")

def read_json(name):
    p = os.path.join(here, "data", name)
    if not os.path.exists(p): return None
    try: return json.load(open(p, encoding="utf-8"))
    except Exception as e: say("FAIL", f"data/{name} is not valid JSON: {e}"); return None

print(f"Pre-check  target={a.Target}  flow={a.Flow}  users={a.Vus}  {datetime.datetime.now():%Y-%m-%d %H:%M}")

# 1. tools
k6 = shutil.which("k6") or os.path.expanduser("~/.local/bin/k6")
if os.path.exists(k6): say("OK", "k6 found: " + subprocess.run([k6, "version"], capture_output=True, text=True).stdout.strip())
else: say("FAIL", "k6 not found")
chrome = os.environ.get("K6_BROWSER_EXECUTABLE_PATH") or shutil.which("google-chrome") or shutil.which("google-chrome-stable")
say("OK", f"Chrome found: {chrome}") if chrome else say("FAIL", "Chrome not found (set K6_BROWSER_EXECUTABLE_PATH)")

# 2. environment approved + app answering
txt = open(os.path.join(here, "config", "environments.js"), encoding="utf-8").read()
m = re.search(a.Target + r"\s*:\s*\{[^}]*baseUrl:\s*'([^']*)'[^}]*allowed:\s*(true|false)", txt)
if not m: say("FAIL", f"target '{a.Target}' not found in config/environments.js")
else:
    url, allowed = m.group(1), m.group(2)
    if allowed != "true" or not url: say("FAIL", f"target '{a.Target}' is not approved for load tests (allowed: false or no URL)")
    else:
        try:
            r = urllib.request.urlopen(url, timeout=15)
            say("OK", f"{a.Target} app answers: {url} -> HTTP {r.status} in this check")
        except Exception as e: say("FAIL", f"{a.Target} app does not answer at {url} : {e}")

# 3. logins
u = read_json(a.UsersFile)
if not u: say("FAIL", f"data/{a.UsersFile} missing")
else:
    users = u.get("users", [])
    empty = [x for x in users if not x.get("email") or not x.get("password")]
    if empty: say("FAIL", f"{len(empty)} login(s) in {a.UsersFile} have an empty email or password")
    emails = [x.get("email", "").lower() for x in users]
    dups = sorted({e for e in emails if emails.count(e) > 1})
    if dups: say("WARN", f"same email twice in {a.UsersFile} : {', '.join(dups)}")
    if len(users) >= a.Vus: say("OK", f"{len(users)} logins for {a.Vus} users (one login each)")
    else: say("WARN", f"only {len(users)} logins for {a.Vus} users: some users share an account (5 sign-ins a minute per account)")

# 4. what the mix needs (k6 inspect, nothing is run)
need = {}
if os.path.exists(k6):
    raw = subprocess.run([k6, "inspect", "-e", "PROFILE=load", "-e", f"TARGET={a.Target}", "-e", f"FLOW={a.Flow}",
                          "-e", f"VUS={a.Vus}", os.path.join(here, "main.js")], capture_output=True, text=True)
    try:
        j = json.loads(raw.stdout)
        say("OK", "main.js, config/mix.js and config/profiles.js load without error")
        if a.Flow == "mixed":
            for s in j.get("scenarios", {}).values():
                f = (s.get("env") or {}).get("USER_FLOW")
                if f: need[f] = need.get(f, 0) + 1
        else: need[a.Flow] = a.Vus
        say("OK", "plan: " + ", ".join(f"{k} x{v}" for k, v in sorted(need.items())))
    except Exception:
        say("FAIL", "k6 could not read the test scripts: " + " | ".join((raw.stdout + raw.stderr).splitlines()[:3]))
cnt = lambda names: sum(need.get(f, 0) for f in names)

# 5. data each flow needs
wk = cnt(["timecard-copy", "timecard-entry"])
if wk:
    tc = read_json("timecards.local.json")
    if not tc: say("FAIL", "data/timecards.local.json missing (workers for the timecard flows)")
    else:
        n = len(tc.get("items", []))
        if tc.get("target") and tc["target"] != a.Target: say("FAIL", f"timecards.local.json was made for '{tc['target']}', not '{a.Target}'")
        elif n >= wk: say("OK", f"timecard workers: {n} listed for {wk} timecard users")
        else: say("WARN", f"timecard workers: {n} listed for {wk} timecard users (some share a worker and clash)")
pr = cnt(["payroll-calc"])
if pr:
    pc = read_json("runs.local.json")
    if not pc: say("FAIL", "data/runs.local.json missing (payroll runs for payroll-calc)")
    else:
        n = len(pc.get("runs", []))
        if pc.get("target") and pc["target"] != a.Target: say("FAIL", f"runs.local.json was made for '{pc['target']}', not '{a.Target}'")
        elif n >= pr: say("OK", f"payroll runs: {n} listed for {pr} payroll users")
        else: say("WARN", f"payroll runs: {n} listed for {pr} payroll users (some share a run)")
li = cnt(["lock-invoice"])
if li:
    lk = read_json("lockruns.local.json")
    if not lk: say("FAIL", "data/lockruns.local.json missing (periods for lock-invoice)")
    else:
        n = len(lk.get("items", []))
        say("WARN" if n < li else "OK", f"lock-invoice: {n} period(s) listed for {li} user(s); each pass leaves a Voided run + draft invoice")

# 6. thresholds
bl = read_json("baseline.local.json")
if bl:
    say("OK", "baseline file present (passes: " + ", ".join(f"{k} {v}" for k, v in (bl.get("passes") or {}).items()) + ") - thresholds.js must come from the FINAL baseline")
else: say("WARN", "no data/baseline.local.json: limits are placeholders")
tn, tt = (os.path.join(here, "config", f) for f in ("thresholds.next.js", "thresholds.js"))
if os.path.exists(tn) and os.path.exists(tt) and os.path.getmtime(tn) > os.path.getmtime(tt):
    say("WARN", "config/thresholds.next.js is newer than thresholds.js: the new limits are not swapped in yet")

# 7. this PC: quiet enough?
mem = {l.split(":")[0]: int(l.split()[1]) for l in open("/proc/meminfo")}
free_gb = round(mem["MemAvailable"] / 1048576, 1)
need_gb = round(1.5 + a.Vus * 0.8, 1)
if free_gb >= need_gb: say("OK", f"free memory {free_gb} GB (about {need_gb} GB wanted for {a.Vus} Chrome users)")
elif free_gb >= 2: say("WARN", f"free memory {free_gb} GB, about {need_gb} GB wanted for {a.Vus} Chrome users: close apps or start users further apart (STAGGER=40)")
else: say("FAIL", f"free memory only {free_gb} GB")
ncpu = os.cpu_count() or 1
load = os.getloadavg()[0]
cpu = round(100 * load / ncpu)
say("OK" if cpu <= 40 else "WARN", f"CPU load now about {cpu} % (1-minute load average {load:.1f} on {ncpu} cores)" + ("" if cpu <= 40 else ": something else is working on this PC"))
ps = subprocess.run(["ps", "-eo", "comm="], capture_output=True, text=True).stdout.split()
busy = {}
for p in ps:
    if re.match(r"^(python3?|pytest|node|chrome|chromium|firefox|k6)$", p): busy[p] = busy.get(p, 0) + 1
if busy: say("WARN", "other test/browser processes running: " + ", ".join(f"{k} x{v}" for k, v in busy.items()) + " (a load run needs the PC quiet; your own Chrome counts too; node = Claude Code itself is expected)")
else: say("OK", "no python / node / browser / k6 processes running")
tmp = os.environ.get("TMPDIR", "/tmp")
old = [d for d in os.listdir(tmp) if d.startswith("k6browser-data-")]
if old: say("WARN", f"{len(old)} leftover k6 Chrome profile folder(s) in {tmp} (run-linux.sh removes them after a run)")
gb = round(shutil.disk_usage(here).free / 2**30, 1)
say("OK" if gb >= 5 else "WARN", f"free disk {gb} GB for results" if gb >= 5 else f"free disk only {gb} GB (soak samples and screenshots are big)")

print()
print(f"Result: {fail} FAIL, {warn} WARN")
sys.exit(1 if fail else 0)
