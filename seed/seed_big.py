"""Load test SEED part B: ONE big project (many workers, one payroll run) for the big-project test.

  python seed/seed_big.py --env local03 --workers 175 [--threads 4] [--calculate] [--dry-run]

Makes project "LT-Big-0175" (name from --workers) under LT-Client 001, opened to PAYMASTER roles, with N workers
("LB175 W001" ...), one engagement each (same terms as seed_runs.py: CA, hourly $30, non-union, weekly, daily OT), Mon-Fri
timecard days for 6-12 Dec (08:00-17:00, 30 min meal) and ONE payroll run (pay date 30 Dec). The run is left UNCALCULATED
unless --calculate is given (then it is calculated once and the time is printed). Resumes a half-built project.
Writes data/bigprojects.local.json (path of every big run) and lists everything in seed/manifest.<env>.json ("big").
"""
import argparse, json, os, sys, time, threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import seed_a as s

PERIOD_START, PERIOD_END, PAY_DATE, HIRE = s.period_from_env()
lock = threading.Lock()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", default="local03")
    ap.add_argument("--workers", type=int, required=True)
    ap.add_argument("--index", type=int, default=0, help="2nd, 3rd ... project of the SAME size: own names, e-mails and SSNs. 0 = the first one (LT-Big-0175). How many fit depends on the size (SSN group digits), see seed_all.py")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--calculate", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    m = s.load_manifest(a.env)
    m.setdefault("big", [])
    if not m["clients"]:
        sys.exit("no seed client in the manifest: run seed_a.py --projects N first")
    span = a.workers // 100 + 1  # SSN group digits one project uses; each index moves up by that many
    if a.index < 0 or 10 + (a.workers // 100) + span * a.index > 99:
        sys.exit(f"--index {a.index} does not fit for {a.workers} workers (SSN group digits run out)")
    tpl = json.load(open(s.template_path(a.env), encoding="utf-8"))
    tag = f"{a.workers:04d}" + (f"-{a.index}" if a.index else "")
    pname = f"LT-Big-{tag}"
    rec = next((b for b in m["big"] if b["project"] == pname), None)
    have = len(rec["engagements"]) if rec else 0
    print(f"{pname}: {a.workers} workers wanted, {have} already built")
    if a.dry_run:
        return

    admin, _ = s.load_logins()
    api = s.Api(s.APIS[a.env])
    api.login(admin["email"], admin["password"])
    t0 = time.time()
    if rec is None:
        client = m["clients"][0]
        p = api.call("POST", "/projects", json={"project_name": pname, "client_id": client["id"],
                                                "start_date": "2026-01-01", "end_date": "2026-12-31"})
        api.call("PUT", f"/projects/{p['id']}/access/roles", json={"roles": ["PAYMASTER", "PAYMASTER_ADMIN"]})
        rec = {"project_id": p["id"], "project": pname, "client_id": client["id"], "workers": [], "engagements": []}
        m["big"].append(rec)
        s.save_manifest(m)
    pid, cid = rec["project_id"], rec["client_id"]
    built = {w["name"] for w in rec["workers"]}
    area = 500 + (a.workers % 99)  # SSN area 5xx, different per project size

    def build(w):
        name = f"LB{tag} W{w:03d}"
        if name in built:
            return
        sess = s.Api(s.APIS[a.env])
        sess.s.headers["Authorization"] = api.s.headers["Authorization"]
        wk = sess.call("POST", "/workers", json={
            "first_name": "LB", "last_name": f"{tag} W{w:03d}", "date_of_birth": "1990-01-15", "gender": "male",
            "ssn": f"{area}-{w // 100 + 10 + span * a.index:02d}-{w % 100 + 1000:04d}", "tin_type": "SSN",
            "email": f"lb{tag}.w{w:03d}@yopmail.com", "address_line1": "100 Load Test St", "state_name": "California",
            "city_name": "Los Angeles", "county_name": "Los Angeles", "zip_code": "90001", "worker_type": "individual",
            "default_federal_filing_status_id": tpl["federal_filing_status_id"]})
        en = sess.call("POST", "/engagements", json={
            "worker_id": wk["id"], "client_id": cid, "project_id": pid, "worker_classification": "EMPLOYEE_W2",
            "hire_date": HIRE, "job_title": "Site Rep", "employee_type": "CREW",
            "work_location_state_id": tpl["work_location_state_id"], "work_location_county_id": tpl["work_location_county_id"],
            "work_location_city_id": tpl["work_location_city_id"], "work_location_zip_id": tpl["work_location_zip_id"],
            "pay_type": "hourly", "pay_rate": "30.00", "payroll_type": "non_union", "overtime_eligible": True,
            "pay_frequency": "weekly", "standard_hours_per_day": "8.00", "ot_hourly_rate": "30.00", "ot_law": "daily",
            "federal_filing_status_id": tpl["federal_filing_status_id"],
            "state_filing_statuses": [{"state_id": tpl["work_location_state_id"], "filing_status_id": tpl["federal_filing_status_id"],
                                       "is_home_state": True}]})
        with lock:  # record the worker as soon as it exists, so a crash never leaves it unknown
            rec["workers"].append({"id": wk["id"], "name": name})
            rec["engagements"].append({"id": en["id"], "worker": name})
            s.save_manifest(m)
        for d in range(1, 6):
            day = PERIOD_START + timedelta(days=d)
            at = lambda h, mi=0: datetime(day.year, day.month, day.day, h, mi).isoformat()
            sess.call("POST", "/timecards/days", json={
                "engagement_id": en["id"], "work_date": str(day), "day_of_week": d,
                "time_in": at(8), "time_out": at(17), "meal_break_1_out": at(12), "meal_break_1_in": at(12, 30)})

    todo = [w for w in range(1, a.workers + 1)]
    done = 0
    with ThreadPoolExecutor(max_workers=a.threads) as ex:
        for _ in ex.map(build, todo):
            done += 1
            if done % 10 == 0:
                print(f"  {done}/{a.workers} workers done ({time.time() - t0:.0f} s)")

    # a worker whose engagement exists but whose days failed halfway is not detected here: the check below counts days per run
    if not rec.get("run_id"):
        run = api.call("POST", "/payroll-runs", json={
            "project_id": pid, "pay_period_start": str(PERIOD_START), "pay_period_end": str(PERIOD_END),
            "pay_date": str(PAY_DATE), "pay_frequency": "WEEKLY", "run_name": f"LT big run {tag}"})
        rec["run_id"] = run["run_id"]
        s.save_manifest(m)
    print(f"run {rec['run_id']} created, {len(rec['engagements'])} engagements ({time.time() - t0:.0f} s)")

    if a.calculate:
        t1 = time.time()
        api.call("POST", f"/payroll-runs/{rec['run_id']}/calculate")
        while True:
            st = api.call("GET", f"/payroll-runs/{rec['run_id']}/status")
            if st["status"] not in ("QUEUED", "CALCULATING", "RE_CALCULATING") or time.time() - t1 > 1800:
                break
            time.sleep(5)
        print(f"calculate: {st['status']} in {time.time() - t1:.0f} s, checks {st['check_count']}, errors {st['error_count']}")

    path = os.path.join(s.ROOT, "data", "bigprojects.local.json")
    data = json.load(open(path)) if os.path.exists(path) else {"target": a.env, "runs": []}
    data["runs"] = [r for r in data["runs"] if r["project"] != pname] + [{
        "project": pname, "workers": a.workers, "index": a.index, "start": str(PERIOD_START), "end": str(PERIOD_END), "pay_date": str(PAY_DATE),
        "path": f"/projects/{pid}/payroll/runs/{rec['run_id']}"}]
    json.dump(data, open(path, "w"), indent=1)
    print(f"done in {time.time() - t0:.0f} s; data/bigprojects.local.json updated")


if __name__ == "__main__":
    main()
