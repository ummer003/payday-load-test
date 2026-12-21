"""Read-only checks around the seed (called by seed_all.py). Nothing here creates, changes or deletes data in the app.

  preflight(plan)  BEFORE seeding: will this seed work on that environment?
      - the plan is consistent, the API answers, the admin login works (1 login call)
      - the app's own API description (/openapi.json) is read, and every call the seed makes is checked against it:
        the address exists with that method, every field we send is known, every required field is among those we send
      - users / employer of record / manifest / data files / dates
  verify(plan)     AFTER seeding: is what the plan asked for really there?
      - manifest and data files against the plan (counts, names, weeks, run ids)
      - the app: load users exist and are active, every run answers on its status address,
        a sample engagement has the terms and ids the seed meant (only if the API description offers that address)

Each line is PASS / WARN / FAIL / SKIP. Exit code 1 if any FAIL. SKIP = could not be checked from here, and says why.
Nothing is assumed: an address that the API description does not list is not called.
"""
import json, os, re, sys
from datetime import date, timedelta
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import seed_a as s

# What the seed sends (copied from seed_a/seed_runs/seed_big/seed_lock; keep in step when a body changes).
WORKER = {"first_name", "last_name", "date_of_birth", "gender", "ssn", "tin_type", "email", "address_line1", "state_name", "city_name",
          "county_name", "zip_code", "worker_type", "default_federal_filing_status_id"}
ENGAGEMENT = {"worker_id", "client_id", "project_id", "worker_classification", "hire_date", "job_title", "employee_type",
              "work_location_state_id", "work_location_county_id", "work_location_city_id", "work_location_zip_id", "pay_type", "pay_rate",
              "payroll_type", "overtime_eligible", "pay_frequency", "standard_hours_per_day", "ot_hourly_rate", "ot_law",
              "federal_filing_status_id", "state_filing_statuses"}
DAY = {"engagement_id", "work_date", "day_of_week", "time_in", "time_out", "meal_break_1_out", "meal_break_1_in"}
RUN = {"project_id", "pay_period_start", "pay_period_end", "pay_date", "pay_frequency", "run_name"}
# (method, address with {} for ids, fields sent or None, needed by plan part)
CONTRACT = [
    ("POST", "/auth/login", {"identifier", "password"}, "all"),
    ("GET", "/users", None, "users"),
    ("POST", "/users/bulk", {"users"}, "users"),
    ("PATCH", "/users/{}/reactivate", None, "users"),
    ("GET", "/employers", None, "clients"),
    ("POST", "/clients", {"client_name", "client_type", "employer_of_record"}, "clients"),
    ("POST", "/projects", {"project_name", "client_id", "start_date", "end_date"}, "projects"),
    ("PUT", "/projects/{}/access/roles", {"roles"}, "projects"),
    ("POST", "/workers", WORKER, "workers"),
    ("POST", "/engagements", ENGAGEMENT, "workers"),
    ("POST", "/timecards/days", DAY, "workers"),
    ("POST", "/payroll-runs", RUN, "workers"),
    ("POST", "/payroll-runs/{}/calculate", None, "calc"),
    ("GET", "/payroll-runs/{}/status", None, "all"),
]
STATUS_BAD = ("LOCKED", "VOIDED", "VOID")


class Report:
    def __init__(self):
        self.rows = []

    def add(self, kind, name, detail=""):
        self.rows.append((kind, name, detail))
        print(f"  {kind:<4}  {name}" + (f": {detail}" if detail else ""))

    def done(self, title):
        n = {k: sum(1 for r in self.rows if r[0] == k) for k in ("PASS", "WARN", "FAIL", "SKIP")}
        print(f"\n{title}: {n['PASS']} pass, {n['WARN']} warn, {n['FAIL']} fail, {n['SKIP']} skipped")
        return 1 if n["FAIL"] else 0


# ---------- the app's API description
def norm(path):
    return re.sub(r"\{[^}]*\}", "{}", path)


def load_openapi(base):
    root = base.split("/api/v1")[0]
    for url in (root + "/openapi.json", base + "/openapi.json", root + "/api/v1/openapi.json"):
        try:
            r = requests.get(url, timeout=20)
            if r.status_code == 200 and "paths" in r.json():
                return r.json(), url
        except Exception:
            continue
    return None, None


def find_op(spec, method, path):
    """The operation for `method path`. The description may carry a base prefix (/api/v1), so a path ENDING with the wanted address
    counts, but a nested route does not: /clients/{}/projects is not /projects. Among the candidates the one with the shortest
    prefix wins (/api/v1/projects before /api/v1/admin/projects)."""
    want = norm(path)
    best = None
    for p, ops in spec["paths"].items():
        n = norm(p)
        if method.lower() not in ops or not n.endswith(want):
            continue
        prefix = n[: len(n) - len(want)]
        if "{}" in prefix:
            continue
        if best is None or len(prefix) < best[0]:
            best = (len(prefix), ops[method.lower()])
    return best[1] if best else None


def resolve(spec, sch, depth=0):
    if not isinstance(sch, dict) or depth > 6:
        return {}
    if "$ref" in sch:
        node = spec
        for part in sch["$ref"].lstrip("#/").split("/"):
            node = node.get(part, {})
        return resolve(spec, node, depth + 1)
    if "properties" in sch:
        return sch
    for key in ("allOf", "anyOf", "oneOf"):
        for sub in sch.get(key, []):
            got = resolve(spec, sub, depth + 1)
            if got.get("properties"):
                return got
    return sch


def body_info(spec, op):
    content = (op.get("requestBody") or {}).get("content", {})
    sch = (content.get("application/json") or next(iter(content.values()), {})).get("schema", {})
    sch = resolve(spec, sch)
    return set(sch.get("properties", {})), set(sch.get("required", [])), sch.get("additionalProperties") is False


def check_contract(rep, spec, open_end=False):
    for method, path, sent, _ in CONTRACT:
        if open_end and path == "/projects":
            sent = sent - {"end_date"}  # open-ended projects: end_date is not sent
        op = find_op(spec, method, path)
        if op is None:
            rep.add("FAIL", f"{method} {path}", "not in the app's API description: the seed would fail here")
            continue
        if not sent:
            rep.add("PASS", f"{method} {path}", "exists")
            continue
        props, req, strict = body_info(spec, op)
        if not props:
            rep.add("WARN", f"{method} {path}", "exists, but the body fields could not be read from the description")
            continue
        missing, extra = sorted(req - sent), sorted(sent - props)
        if missing:
            rep.add("FAIL", f"{method} {path}", f"app REQUIRES fields the seed does not send: {missing}")
        elif extra and strict:
            rep.add("FAIL", f"{method} {path}", f"app rejects fields the seed sends: {extra}")
        elif extra:
            rep.add("WARN", f"{method} {path}", f"seed sends fields the app does not list (ignored or rejected): {extra}")
        else:
            rep.add("PASS", f"{method} {path}", f"all {len(sent)} fields known, no required field missing")


# ---------- helpers
def monday_ok(txt):
    try:
        return date.fromisoformat(txt)
    except Exception:
        return None


def get_users(api):
    return s.list_users(api)


def data_file(name):
    p = os.path.join(s.ROOT, "data", name)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None


def area_clash(plan):
    """seed_big gives each size its own SSN area (500 + workers % 99); two sizes with the same value would collide."""
    seen = {}
    for b in plan.get("big", []):
        a = 500 + b["workers"] % 99
        if a in seen and seen[a] != b["workers"]:
            return f"big sizes {seen[a]} and {b['workers']} share SSN area {a}"
        seen[a] = b["workers"]
    return None


def preflight(plan, check_plan):
    rep = Report()
    env = plan["env"]
    print(f"PREFLIGHT for {env} (read-only)\n")
    probs = check_plan(plan)
    for p in probs:
        rep.add("FAIL", "plan", p)
    if not probs:
        rep.add("PASS", "plan", "consistent")
    c = area_clash(plan)
    rep.add("FAIL" if c else "PASS", "big project SSN areas", c or "no clash between sizes")
    if env not in s.APIS:
        return rep.done("preflight")
    base = s.APIS[env]
    print(f"\n  API address: {base}")
    admin, _ = s.load_logins()
    spec, url = load_openapi(base)
    if spec is None:
        rep.add("WARN", "API description", "no /openapi.json answered (docs may be switched off there): the address and field checks are SKIPPED, "
                "only the canary run can prove them")
    else:
        rep.add("PASS", "API description", f"read from {url} ({len(spec['paths'])} addresses)")
        check_contract(rep, spec, open_end=("end" in (plan.get("project_dates") or {}) and not plan["project_dates"]["end"]))
    api = s.Api(base)
    try:
        api.login(admin["email"], admin["password"])
        rep.add("PASS", "admin login", "worked (1 login call)")
    except Exception as e:
        rep.add("FAIL", "admin login", str(e)[:200])
        return rep.done("preflight")

    m = s.load_manifest(env)
    live = {u["email"].lower(): u for u in get_users(api)}
    wanted = [f"qa-loadtest-{i}@yopmail.com" for i in range(plan["users"].get("first", 4), plan["users"].get("first", 4) + plan["users"]["count"])]
    have = [w for w in wanted if w in live]
    inactive = [w for w in have if str(live[w].get("status", "")).lower().endswith("inactive")]
    rep.add("PASS", "load users", f"{len(have)} of {len(wanted)} exist, {len(wanted) - len(have)} would be created, {len(inactive)} would be reactivated")
    if have and not m["users"]:
        rep.add("FAIL", "manifest", f"{len(have)} load users exist in the app but seed/manifest.{env}.json lists none: this is not the folder that did "
                "the seeding. Running the seed here would duplicate clients and projects")
    elif not have and (m["projects"] or m.get("seeded")):
        rep.add("FAIL", "manifest", f"manifest lists projects but no load user exists in the app: the manifest belongs to another database")
    else:
        rep.add("PASS", "manifest", f"{len(m['users'])} users, {len(m['clients'])} clients, {len(m['projects'])} projects, "
                f"{len(m.get('seeded', []))} per-user, {len(m.get('big', []))} big recorded")

    if len(m["clients"]) < plan.get("clients", 1):
        emp = plan.get("employer", "PayDay")
        try:
            e = api.call("GET", "/employers", params={"entity_kind": "PAYROLL_COMPANY_EOR", "active": "true"})
            e = e["items"] if isinstance(e, dict) and "items" in e else e
            n = [x for x in e if (x.get("legal_name") or "").startswith(emp)]
            rep.add("PASS" if len(n) == 1 else "FAIL", "employer of record", f"{len(n)} active employer(s) start with {emp!r} (need exactly 1)")
        except Exception as ex:
            rep.add("FAIL", "employer of record", str(ex)[:200])
    else:
        rep.add("SKIP", "employer of record", "no new client to create")

    tp = None
    try:
        tp = s.template_path(env)
        t = json.load(open(tp, encoding="utf-8"))
        miss = [k for k in ("federal_filing_status_id", "work_location_state_id", "work_location_county_id", "work_location_city_id", "work_location_zip_id") if not t.get(k)]
        rep.add("FAIL" if miss else "PASS", "engagement template", f"missing {miss}" if miss else os.path.basename(tp))
        rep.add("SKIP", "template ids exist in this database", "cannot be read without creating data: the canary run proves them (then verify checks a sample engagement)")
    except SystemExit as ex:
        rep.add("FAIL", "engagement template", str(ex))

    for fn in ("runs.local.json", "timecards.local.json", "bigprojects.local.json", "lockruns.local.json"):
        d = data_file(fn)
        if d is None:
            rep.add("SKIP", f"data/{fn}", "not there yet: the seed writes it")
        elif d.get("target") != env:
            rep.add("FAIL", f"data/{fn}", f"belongs to {d.get('target')!r}, not {env!r}: the seed would overwrite it (backups: data/backup-*)")
        else:
            rep.add("PASS", f"data/{fn}", "same target")

    today = date.today()
    pay = date.fromisoformat(plan["period"]["pay_date"])
    rep.add("PASS" if pay > today else "WARN", "pay date", f"{pay} is {'after' if pay > today else 'NOT after'} today ({today})")
    for name, txt in (("entry week", plan["entry_week"]), ("lock week", (plan.get("lock") or {}).get("start"))):
        if txt and date.fromisoformat(txt) <= today:
            rep.add("WARN", name, f"{txt} is not in the future")
    if plan.get("lock"):
        rep.add("SKIP", "lock week empty", "existing timecard days cannot be listed from here: look at one project's week "
                f"{plan['lock']['start']} on the screen before seeding")
    rep.add("SKIP", "load user passwords", "not tried on purpose: 5 wrong passwords lock an account for 60 minutes. The canary run proves them")
    return rep.done("preflight")


# ---------- verify
def verify(plan):
    rep = Report()
    env = plan["env"]
    print(f"VERIFY {env} (read-only)\n")
    m = s.load_manifest(env)
    pu, ps = plan["per_user"], date.fromisoformat(plan["period"]["start"])
    if not m["users"] and not m.get("seeded"):
        rep.add("FAIL", "manifest", f"seed/manifest.{env}.json is empty or missing: run this from the folder that did the seeding")
        return rep.done("verify")
    exp_users = plan["users"]["count"] + 1  # + approver
    rep.add("PASS" if len(m["users"]) == exp_users else "FAIL", "manifest users", f"{len(m['users'])} (plan {plan['users']['count']} + approver)")
    rep.add("PASS" if len(m["clients"]) >= plan.get("clients", 1) else "FAIL", "manifest clients", f"{len(m['clients'])}")
    rep.add("PASS" if len(m["projects"]) >= plan["projects"] else "FAIL", "manifest projects", f"{len(m['projects'])} (plan {plan['projects']})")
    seeded = sorted((r for r in m.get("seeded", []) if r.get("run_id")), key=lambda r: r["project"])[: pu["projects"]]
    bad = [r["project"] for r in seeded if not (len(r["workers"]) == pu["workers"] == len(r["engagements"]))]
    rep.add("PASS" if len(seeded) == pu["projects"] and not bad else "FAIL", "per-user projects",
            f"{len(seeded)} with a run (plan {pu['projects']}), workers per project wrong in: {bad}" if bad else f"{len(seeded)} with a run, {pu['workers']} workers each")

    def day_gaps(recs):
        """engagements (of the manifest records) whose 5 timecard days are not all recorded; older records without the list are skipped"""
        known = [e for r in recs for e in r["engagements"] if "days" in e]
        return [f"{r['project']}/{e['worker']}" for r in recs for e in r["engagements"] if "days" in e and len(e["days"]) != 5], len(known)
    gaps, known = day_gaps(seeded)
    if known:
        rep.add("FAIL" if gaps else "PASS", "per-user timecard days", f"{len(gaps)} of {known} workers miss days: {gaps[:3]}" if gaps else f"all {known} workers have their 5 days recorded")
    else:
        rep.add("SKIP", "per-user timecard days", "manifest has no day records (made by an older seed version)")
    big_recs, want_big = [], []
    for b in plan.get("big", []):
        for i in range(b.get("projects", 1)):
            name = f"LT-Big-{b['workers']:04d}" + (f"-{i}" if i else "")
            want_big.append((name, b["workers"]))
    for name, w in want_big:
        r = next((x for x in m.get("big", []) if x["project"] == name), None)
        big_recs.append(r)
        if r is None:
            rep.add("FAIL", name, "not in the manifest")
        else:
            ok = len(r["workers"]) == w == len(r["engagements"]) and r.get("run_id")
            rep.add("PASS" if ok else "FAIL", name, f"{len(r['workers'])} workers, {len(r['engagements'])} engagements, run {'yes' if r.get('run_id') else 'MISSING'} (plan {w})")
    gaps, known = day_gaps([r for r in big_recs if r])
    if known:
        rep.add("FAIL" if gaps else "PASS", "big-project timecard days", f"{len(gaps)} of {known} workers miss days: {gaps[:3]}" if gaps else f"all {known} workers have their 5 days recorded")
    elif big_recs:
        rep.add("SKIP", "big-project timecard days", "manifest has no day records (made by an older seed version)")
    lk = plan.get("lock")
    if lk:
        n = sum(1 for x in m.get("lock", []) if lk["start"] <= x["date"] <= lk["end"])
        want = lk["projects"] * lk.get("workers", 1) * 5
        rep.add("PASS" if n == want else "FAIL", "lock week timecard days", f"{n} in the manifest (plan {want})")

    # data files against the manifest
    def runid(path):
        return path.rsplit("/", 1)[-1]
    d = data_file("runs.local.json")
    if d is None or d.get("target") != env:
        rep.add("FAIL", "data/runs.local.json", "missing or for another target")
    else:
        ids = {runid(i["path"]) for i in d["items"]} if "items" in d else {runid(i["path"]) for i in d["runs"]}
        exp = {r["run_id"] for r in seeded}
        rep.add("PASS" if exp <= ids and len(ids) >= len(exp) else "FAIL", "data/runs.local.json", f"{len(ids)} runs, all {len(exp)} manifest runs present" if exp <= ids else f"missing run ids: {len(exp - ids)}")
    d = data_file("timecards.local.json")
    cw = str(ps + timedelta(days=7))
    if d is None or d.get("target") != env:
        rep.add("FAIL", "data/timecards.local.json", "missing or for another target")
    else:
        wrong = [i["project"] for i in d["items"] if i["week_start"] != cw or i["entry_week_start"] != plan["entry_week"]]
        rep.add("FAIL" if wrong or len(d["items"]) < pu["projects"] else "PASS", "data/timecards.local.json",
                f"{len(d['items'])} targets; wrong weeks in {wrong[:3]}" if wrong else f"{len(d['items'])} targets, copy week {cw}, entry week {plan['entry_week']}")
    d = data_file("bigprojects.local.json")
    if want_big:
        if d is None or d.get("target") != env:
            rep.add("FAIL", "data/bigprojects.local.json", "missing or for another target")
        else:
            got = {x["project"]: x for x in d["runs"]}
            lost = [n for (n, _), r in zip(want_big, big_recs) if r and (n not in got or runid(got[n]["path"]) != r["run_id"])]
            rep.add("FAIL" if lost else "PASS", "data/bigprojects.local.json", f"no entry / wrong run for {lost}" if lost else f"{len(want_big)} entries match the manifest")
    if lk:
        d = data_file("lockruns.local.json")
        if d is None or d.get("target") != env:
            rep.add("FAIL", "data/lockruns.local.json", "missing or for another target")
        else:
            wrong = [i["project"] for i in d["items"] if i["start"] != lk["start"]]
            rep.add("FAIL" if wrong or len(d["items"]) != lk["projects"] else "PASS", "data/lockruns.local.json", f"{len(d['items'])} items, period {lk['start']}")

    # the app
    base = s.APIS.get(env)
    if not base:
        rep.add("FAIL", "app", f"no API address for {env}")
        return rep.done("verify")
    admin, _ = s.load_logins()
    api = s.Api(base)
    try:
        api.login(admin["email"], admin["password"])
    except Exception as e:
        rep.add("FAIL", "admin login", str(e)[:200])
        return rep.done("verify")
    live = {u["email"].lower(): u for u in get_users(api)}
    gone = [u["email"] for u in m["users"] if u["email"] not in live]
    off = [u["email"] for u in m["users"] if u["email"] in live and str(live[u["email"]].get("status", "")).lower().endswith("inactive")]
    rep.add("FAIL" if gone or off else "PASS", "load users in the app", f"missing {gone}, inactive {off}" if gone or off else f"all {len(m['users'])} exist and are active")
    states, errs, failed = {}, [], []
    runs = [(r["project"], r["run_id"]) for r in seeded] + [(r["project"], r["run_id"]) for r in big_recs if r and r.get("run_id")]
    for name, rid in runs:
        try:
            st = api.call("GET", f"/payroll-runs/{rid}/status")
            states.setdefault(str(st.get("status")), []).append(name)
            if st.get("error_count"):
                errs.append(f"{name}: {st['error_count']}")
        except Exception as e:
            failed.append(f"{name}: {str(e)[:80]}")
    rep.add("FAIL" if failed else "PASS", "runs answer in the app", f"{len(runs) - len(failed)} of {len(runs)}; " + (f"failed {failed[:3]}" if failed else "status " + ", ".join(f"{k} x{len(v)}" for k, v in states.items())))
    locked = [n for k, v in states.items() if k.upper() in STATUS_BAD for n in v]
    if locked:
        rep.add("WARN", "run status", f"locked/voided (the payroll-calc flow needs unlocked runs): {locked[:5]}")
    if errs:
        rep.add("WARN", "run errors", "calculated runs with errors: " + "; ".join(errs[:5]))

    spec, _ = load_openapi(base)
    if spec is None or find_op(spec, "GET", "/engagements/{}") is None:
        rep.add("SKIP", "sample engagement terms", "GET /engagements/<id> is not in the API description (or it is unreachable)")
    else:
        try:
            t = json.load(open(s.template_path(env), encoding="utf-8"))
            rec = seeded[0]
            en = api.call("GET", f"/engagements/{rec['engagements'][0]['id']}")
            hire = plan["period"].get("hire", "2026-11-01")
            checks = {"project_id": rec["project_id"], "hire_date": hire, "pay_type": "hourly", "pay_rate": "30.00",
                      **{k: t[k] for k in ("work_location_state_id", "work_location_county_id", "work_location_city_id", "work_location_zip_id", "federal_filing_status_id")}}
            diff = {k: (en.get(k), v) for k, v in checks.items() if en.get(k) != v}
            rep.add("FAIL" if diff else "PASS", "sample engagement terms", f"differs (found, wanted): {diff}" if diff else f"{rec['project']} worker 1: terms and template ids as intended")
        except Exception as e:
            rep.add("FAIL", "sample engagement terms", str(e)[:200])
    return rep.done("verify")
