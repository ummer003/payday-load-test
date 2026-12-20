"""Tests the SEED against a MOCK API (nothing real is touched; no app, no network beyond 127.0.0.1).

  python tests/test_seed_mock.py [--keep]        # exit 0 = all passed, 1 = something failed

What it does: copies seed/*.py into a temp "world", starts a mock API that accepts every create call and refuses what a real app
would (duplicate SSN, duplicate timecard day, second run for a period, wrong field set), and runs the REAL seed_all.py as a
subprocess through its real mechanisms (seed/envs.local.json, per-env template, LT_* dates).
Covers: preflight (good case, a field the app newly requires, a missing endpoint, wrong-folder manifest, SSN clash), first seed
(exact counts), rerun (no write call), verify, data files, three kinds of stopped run that must resume to the exact counts,
a verify that must catch a lost day, a manifest of the older seed version.
Rerun it after EVERY change to seed/*.py. It cannot show that the real app accepts the data: that is what the canary run is for."""
import json, os, re, shutil, subprocess, sys, tempfile, threading, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEED = os.path.join(ROOT, "seed")
sys.path.insert(0, SEED)
import seed_check as sc  # noqa: E402  (the contract: field sets the seed must send)

L = threading.Lock()
S = {}


def reset():
    S.clear()
    S.update(users={}, clients={}, projects={}, workers={}, engs={}, days={}, runs={}, ssn=set(), calc=0, wcount=0,
             fail_after=None, fail_days_after=None, calls=[], bad=[], spec_extra=None, spec_drop=None,
             calc_result=None, users_paged=False)


reset()


def need(name, body, keys):
    if set(body) != keys:
        S["bad"].append(f"{name}: sent {sorted(set(body) ^ keys)} differs from the contract")


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def out(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def spec(self):
        comp, paths = {}, {}
        comp["decoy"] = {"properties": {"decoy_field": {}}, "required": ["decoy_field"]}
        paths["/api/v1/clients/{id}/projects"] = {"post": {"requestBody": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/decoy"}}}}}}
        for mm, pp, sent, _ in sc.CONTRACT:
            if S["spec_drop"] == pp:
                continue
            op = {}
            if sent:
                nm = (mm + pp).replace("/", "_").replace("{}", "")
                props = set(sent) | ({S["spec_extra"][1]} if S["spec_extra"] and S["spec_extra"][0] == pp else set())
                comp[nm] = {"properties": {k: {} for k in props}, "required": list(props)}
                op["requestBody"] = {"content": {"application/json": {"schema": {"$ref": f"#/components/schemas/{nm}"}}}}
            paths.setdefault("/api/v1" + pp.replace("{}", "{id}"), {})[mm.lower()] = op
        return {"paths": paths, "components": {"schemas": comp}}

    def route(self, m):
        u = urlparse(self.path)
        p = re.sub(r"^/api/v1", "", u.path)
        if u.path == "/openapi.json":
            return self.out(self.spec())
        b = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}") if m in ("POST", "PUT", "PATCH") else {}
        with L:
            S["calls"].append((m, p))
            if (m, p) == ("POST", "/auth/login"):
                return self.out({"result": {"access_token": "t"}})
            if (m, p) == ("GET", "/users"):
                items = [{"id": k, "email": v["email"], "status": v["status"]} for k, v in S["users"].items()]
                return self.out({"result": {"items": items, "total": len(items)} if S["users_paged"] else items})
            if (m, p) == ("POST", "/users/bulk"):
                made = []
                for x in b["users"]:
                    i = str(uuid.uuid4())
                    S["users"][i] = {"email": x["email"], "status": "active"}
                    made.append({"id": i, "email": x["email"]})
                return self.out({"result": made})
            if m == "PATCH" and p.endswith("/reactivate"):
                S["users"][p.split("/")[2]]["status"] = "active"
                return self.out({"result": {}})
            if (m, p) == ("GET", "/employers"):
                return self.out({"result": [{"id": "emp1", "legal_name": "PayDay Inc"}]})
            if (m, p) == ("POST", "/clients"):
                need("clients", b, {"client_name", "client_type", "employer_of_record"})
                i = str(uuid.uuid4())
                S["clients"][i] = b
                return self.out({"result": {"id": i, "client_name": b["client_name"]}})
            if (m, p) == ("POST", "/projects"):
                need("projects", b, {"project_name", "client_id", "start_date", "end_date"})
                if b["client_id"] not in S["clients"]:
                    return self.out({"detail": "no client"}, 422)
                if any(x["project_name"] == b["project_name"] for x in S["projects"].values()):
                    return self.out({"detail": "duplicate project name"}, 409)
                i = str(uuid.uuid4())
                S["projects"][i] = dict(b, roles=[])
                return self.out({"result": {"id": i, "project_name": b["project_name"]}})
            if m == "PUT" and p.endswith("/access/roles"):
                S["projects"][p.split("/")[2]]["roles"] = b["roles"]
                return self.out({"result": {}})
            if (m, p) == ("POST", "/workers"):
                need("workers", b, sc.WORKER)
                if S["fail_after"] is not None and S["wcount"] >= S["fail_after"]:
                    return self.out({"detail": "boom"}, 500)
                if b["ssn"] in S["ssn"]:
                    return self.out({"detail": "duplicate ssn " + b["ssn"]}, 409)
                S["ssn"].add(b["ssn"])
                S["wcount"] += 1
                i = str(uuid.uuid4())
                S["workers"][i] = b
                return self.out({"result": {"id": i}})
            if (m, p) == ("POST", "/engagements"):
                need("engagements", b, sc.ENGAGEMENT)
                if b["worker_id"] not in S["workers"] or b["project_id"] not in S["projects"]:
                    return self.out({"detail": "bad reference"}, 422)
                if any(e["worker_id"] == b["worker_id"] for e in S["engs"].values()):
                    return self.out({"detail": "worker already has an engagement"}, 409)
                i = str(uuid.uuid4())
                S["engs"][i] = b
                return self.out({"result": {"id": i}})
            if (m, p) == ("POST", "/timecards/days"):
                need("days", b, sc.DAY)
                if b["engagement_id"] not in S["engs"]:
                    return self.out({"detail": "no engagement"}, 422)
                if S["fail_days_after"] is not None and len(S["days"]) >= S["fail_days_after"]:
                    return self.out({"detail": "boom days"}, 500)
                k = (b["engagement_id"], b["work_date"])
                if k in S["days"]:
                    return self.out({"detail": "day exists"}, 409)
                S["days"][k] = b
                return self.out({"result": {"id": str(uuid.uuid4())}})
            if (m, p) == ("POST", "/payroll-runs"):
                need("runs", b, sc.RUN)
                if b["project_id"] not in S["projects"]:
                    return self.out({"detail": "no project"}, 422)
                if any(r["project_id"] == b["project_id"] and r["pay_period_start"] == b["pay_period_start"] for r in S["runs"].values()):
                    return self.out({"detail": "run exists for period"}, 409)
                i = str(uuid.uuid4())
                S["runs"][i] = dict(b, status="DRAFT")
                return self.out({"result": {"run_id": i, "run_number": len(S["runs"])}})
            mm = re.match(r"/payroll-runs/([^/]+)/(calculate|status)$", p)
            if mm and mm.group(1) in S["runs"]:
                r = S["runs"][mm.group(1)]
                if mm.group(2) == "calculate" and m == "POST":
                    S["calc"] += 1
                    r["status"] = S["calc_result"] or "CALCULATED"
                    return self.out({"result": {"status": "QUEUED"}})
                if mm.group(2) == "status":
                    return self.out({"result": {"status": r["status"], "check_count": 3, "error_count": 0}})
        self.out({"detail": f"no route {m} {p}"}, 404)

    def do_GET(self): self.route("GET")
    def do_POST(self): self.route("POST")
    def do_PUT(self): self.route("PUT")
    def do_PATCH(self): self.route("PATCH")


srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
PORT = srv.server_address[1]
TMP = tempfile.mkdtemp(prefix="lt-seedtest-")
W = os.path.join(TMP, "world")
TPL = {k: f"id-{k}" for k in ("federal_filing_status_id", "work_location_state_id", "work_location_county_id", "work_location_city_id", "work_location_zip_id")}
PLAN = {"env": "mock", "period": {"start": "2026-12-06", "end": "2026-12-12", "pay_date": "2026-12-30", "hire": "2026-11-01"}, "entry_week": "2027-01-03",
        "users": {"count": 3, "first": 4}, "employer": "PayDay", "clients": 1, "projects": 4, "per_user": {"projects": 3, "workers": 2},
        "big": [{"workers": 5, "projects": 1, "calculate": True}, {"workers": 25, "projects": 3}],
        "lock": {"projects": 2, "workers": 1, "start": "2027-01-10", "end": "2027-01-16", "pay_date": "2027-01-20"}}
EXP = {"users": 4, "clients": 1, "projects": 8, "workers": 86, "engs": 86, "days": 440, "runs": 7}  # 3 + 1*5 + 3*25 workers, x5 days + 10 lock days
FAILS, PASSES = [], 0


def world(plan=None):
    """a clean copy of the seed folder + an empty mock database"""
    global PASSES
    reset()
    shutil.rmtree(W, ignore_errors=True)
    os.makedirs(W + "/data")
    shutil.copytree(SEED, W + "/seed", ignore=shutil.ignore_patterns("__pycache__", "manifest.*", "*.local.json", "plan.*", "_template_engagement.*"))
    json.dump({"users": [{"email": "admin@x.com", "password": "pw"}, {"email": "qa-loadtest-1@yopmail.com", "password": "pw"}]}, open(W + "/data/users.local.json", "w"))
    json.dump({"envs": {"mock": {"api": f"http://127.0.0.1:{PORT}/api/v1"}}}, open(W + "/seed/envs.local.json", "w"))
    json.dump(TPL, open(W + "/seed/_template_engagement.mock.json", "w"))
    json.dump(plan or PLAN, open(W + "/plan.mock.json", "w"))


def run(*args):
    r = subprocess.run([sys.executable, W + "/seed/seed_all.py", "--plan", W + "/plan.mock.json", *args], capture_output=True, text=True, cwd=W)
    return r.returncode, r.stdout + r.stderr


def counts():
    return {k: len(S[k]) for k in ("users", "clients", "projects", "workers", "engs", "days", "runs")}


def writes():
    return sorted({(m, re.sub(r"[0-9a-f-]{36}", "{id}", p)) for m, p in S["calls"] if m in ("POST", "PUT", "PATCH") and p != "/auth/login"})


def ok(name, cond, detail=""):
    global PASSES
    if cond:
        PASSES += 1
        print(f"  PASS  {name}")
    else:
        FAILS.append(name)
        print(f"  FAIL  {name}" + (f": {detail}" if detail else ""))


def data(f):
    return json.load(open(f"{W}/data/{f}"))


def main():
    keep = "--keep" in sys.argv
    print("== preflight")
    world()
    c, o = run("--preflight")
    ok("good plan, empty database: exit 0", c == 0, o[-300:])
    S["spec_extra"] = ("/workers", "tax_id")
    c, o = run("--preflight")
    ok("app newly requires a field: FAIL names it", c == 1 and "tax_id" in o, o[-300:])
    S["spec_extra"], S["spec_drop"] = None, "/payroll-runs"
    c, o = run("--preflight")
    ok("endpoint missing in the app: FAIL", c == 1 and "payroll-runs" in o and "not in the app" in o, o[-300:])
    S["spec_drop"] = None
    i = str(uuid.uuid4())
    S["users"][i] = {"email": "qa-loadtest-4@yopmail.com", "status": "active"}
    c, o = run("--preflight")
    ok("users exist but the manifest is empty (wrong folder): FAIL", c == 1 and "not the folder that did the seeding" in o, o[-300:])
    clash = json.loads(json.dumps(PLAN))
    clash["big"] = [{"workers": 5, "projects": 1}, {"workers": 104, "projects": 1}]
    world(clash)
    c, o = run("--preflight")
    ok("two big sizes sharing an SSN area: FAIL", c == 1 and "share SSN area" in o, o[-300:])

    ok("the preflight takes /projects, not the nested /clients/{id}/projects listed before it", "decoy_field" not in o)

    print("== first seed, rerun, verify")
    world()
    c, o = run("--yes")
    ok("first seed exit 0", c == 0, o[-400:])
    ok("first seed creates exactly the planned counts", counts() == EXP, f"{counts()} vs {EXP}")
    first = counts()
    S["calls"].clear()
    c, o = run("--yes")
    ok("rerun: exit 0, counts unchanged", c == 0 and counts() == first, o[-300:])
    ok("rerun: no write call at all", writes() == [], str(writes()))
    c, o = run("--verify")
    ok("verify: exit 0", c == 0, o[-500:])
    ok("seed bodies match the preflight contract", not S["bad"], str(S["bad"]))
    tc = data("timecards.local.json")
    ok("timecards file: copy week = period start + 7 days, entry week from the plan",
       all(x["week_start"] == "2026-12-13" and x["entry_week_start"] == "2027-01-03" for x in tc["items"]) and len(tc["items"]) == 3)
    ok("runs / bigprojects / lockruns files have the planned entries",
       len(data("runs.local.json")["runs"]) == 3 and [r["project"] for r in data("bigprojects.local.json")["runs"]] == ["LT-Big-0005", "LT-Big-0025", "LT-Big-0025-1", "LT-Big-0025-2"]
       and len(data("lockruns.local.json")["items"]) == 2)

    print("== a paged user list and a failed calculation")
    world()
    S["users_paged"] = True
    c, o = run("--yes")
    c2, o2 = run("--yes")
    ok("paged /users answer ({items, total}): seed and rerun work, counts as planned", c == 0 and c2 == 0 and counts() == EXP, o[-300:] + o2[-300:])
    c, o = run("--verify")
    ok("paged /users answer: verify exit 0", c == 0, o[-300:])
    world()
    S["calc_result"] = "FAILED"
    c, o = run("--yes")
    mf = json.load(open(W + "/seed/manifest.mock.json"))
    ok("calculation ended FAILED: not recorded as calculated", c == 0 and not mf["big"][0].get("calculated"), o[-300:])
    S["calc_result"] = None
    before = S["calc"]
    c, o = run("--yes")
    mf = json.load(open(W + "/seed/manifest.mock.json"))
    ok("rerun calculates again, now recorded", c == 0 and S["calc"] == before + 1 and mf["big"][0].get("calculated") is True, f"calc {before}->{S['calc']}")

    print("== a stopped run must resume to the exact counts")
    for title, flag in (("server error on worker 4 (per-user step, mid project)", {"fail_after": 3}),
                        ("server error on timecard days after 12 (per-user step)", {"fail_days_after": 12}),
                        ("server error on timecard days after 200 (big step)", {"fail_days_after": 200})):
        world()
        S.update(flag)
        c1, _ = run("--yes")
        for k in flag:
            S[k] = None
        c2, o = run("--yes")
        c3, ov = run("--verify")
        ok(f"{title}: first run stops, second finishes, verify clean", c1 == 1 and c2 == 0 and c3 == 0 and counts() == EXP, f"{c1}/{c2}/{c3} {counts()} {ov[-200:]}")

    print("== duplicate-day probe")
    world()
    run("--yes")
    pr = lambda *a: subprocess.run([sys.executable, W + "/seed/probe_duplicate_day.py", "--plan", W + "/plan.mock.json", *a], capture_output=True, text=True, cwd=W)
    days0 = len(S["days"])
    r = pr()
    ok("probe without --yes: posts nothing", r.returncode != 0 and len(S["days"]) == days0 and "dry run" in r.stdout + r.stderr, r.stdout + r.stderr)
    r = pr("--yes")
    ok("probe with --yes: the mock refuses the duplicate, the script says REFUSED, no extra day", r.returncode == 0 and "HTTP 409" in r.stdout and "REFUSED" in r.stdout and len(S["days"]) == days0, r.stdout + r.stderr)

    print("== verify catches damage; older manifests")
    world()
    run("--yes")
    mp = W + "/seed/manifest.mock.json"
    m = json.load(open(mp))
    m["big"][1]["engagements"][3]["days"].pop()
    json.dump(m, open(mp, "w"))
    c, o = run("--verify")
    ok("verify FAILs when a worker misses a recorded day", c == 1 and "miss days" in o, o[-300:])
    world()
    run("--yes")
    m = json.load(open(mp))
    for r in m["seeded"] + m["big"]:
        r.pop("roles_set", None)
        r.pop("calculated", None)
        for e in r["engagements"]:
            e.pop("days", None)
    json.dump(m, open(mp, "w"))
    before = counts()
    S["calls"].clear()
    c, o = run("--yes")
    creates = [w for w in writes() if "calculate" not in w[1]]
    ok("manifest of the older seed: rerun creates nothing (only a calculate may repeat)", c == 0 and counts() == before and not creates, f"{creates}")
    c, o = run("--verify")
    ok("manifest of the older seed: verify exit 0", c == 0, o[-300:])

    print(f"\n{PASSES} passed, {len(FAILS)} failed" + (": " + "; ".join(FAILS) if FAILS else ""))
    if not keep:
        shutil.rmtree(TMP, ignore_errors=True)
    else:
        print("kept", TMP)
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
