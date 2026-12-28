"""Load test SEED part A2: per-user data. For each of the first N seeded projects (seed_a.py --projects): W workers, one
engagement each, one worked week of timecard days, and ONE unlocked payroll run. Writes data/runs.local.json (payroll-calc flow)
and data/timecards.local.json (timecard-entry flow) so user k uses project k (nobody shares a run or a worker).

  python seed/seed_runs.py --env local03 --projects 10 --workers 5 [--dry-run]

Needs seed_a.py first (projects + manifest). Everything created is listed in seed/manifest.<env>.json ("seeded").
The first project is built alone and calculated once as a check before the others are made (--no-check skips it).
Values copied from a working screen-built engagement (QA Larelocs worker, 26 Dec): CA, hourly $30, non-union, weekly, daily OT.
"""
import argparse, json, os, shutil, sys, time
from datetime import date, datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import seed_a as s

ROOT = s.ROOT
PERIOD_START, PERIOD_END, PAY_DATE, HIRE = s.period_from_env()  # default Sun 6 Dec .. Sat 12 Dec 2026, pay date 30 Dec (seed_all.py sets LT_* from the plan)
ENTRY_WEEK = os.environ.get("LT_ENTRY_WEEK", "2027-01-03")  # a week with no days, for the timecard-entry flow


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", default="local03")
    ap.add_argument("--projects", type=int, default=10)
    ap.add_argument("--workers", type=int, default=5, help="workers per project")
    ap.add_argument("--no-check", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    m = s.load_manifest(a.env)
    m.setdefault("seeded", [])
    if len(m["projects"]) < a.projects:
        sys.exit(f"manifest has {len(m['projects'])} projects; run seed_a.py --projects {a.projects} first")
    tpl = json.load(open(s.template_path(a.env), encoding="utf-8"))
    done = {x["project_id"] for x in m["seeded"] if x.get("run_id")}
    todo = [p for p in m["projects"][: a.projects] if p["id"] not in done]
    print(f"{a.projects} projects wanted, {len(done)} already seeded, {len(todo)} to build, {a.workers} workers each")
    if a.dry_run or not todo:
        return

    admin, _ = s.load_logins()
    api = s.Api(s.APIS[a.env])
    api.login(admin["email"], admin["password"])
    t0 = time.time()
    for n, proj in enumerate(todo):
        k = int(proj["name"].rsplit("-", 1)[1])
        rec = next((x for x in m["seeded"] if x["project_id"] == proj["id"]), None)  # half-built project (stopped run): finish it
        if rec is None:
            rec = {"project_id": proj["id"], "project": proj["name"], "client_id": proj["client_id"], "workers": [], "engagements": []}
            m["seeded"].append(rec)
        save = lambda: s.save_manifest(m)
        for w in range(1, a.workers + 1):
            ssn = f"400-{k % 90 + 10:02d}-{w:04d}" if k < 90 else f"401-{k % 90 + 10:02d}-{w:04d}"
            wbody = {
                "first_name": "LT", "last_name": f"W{k:03d}-{w:02d}", "date_of_birth": "1990-01-15", "gender": "male",
                "ssn": ssn, "tin_type": "SSN", "email": f"lt.w{k:03d}.{w:02d}@yopmail.com",
                "address_line1": "100 Load Test St", "state_name": "California", "city_name": "Los Angeles",
                "county_name": "Los Angeles", "zip_code": "90001", "worker_type": "individual",
                "default_federal_filing_status_id": tpl["federal_filing_status_id"]}
            s.build_worker(api, tpl, rec, f"LT W{k:03d}-{w:02d}", wbody, proj["client_id"], proj["id"], PERIOD_START, HIRE, save)
        new_run = not rec.get("run_id")
        if new_run:
            run = api.call("POST", "/payroll-runs", json={
                "project_id": proj["id"], "pay_period_start": str(PERIOD_START), "pay_period_end": str(PERIOD_END),
                "pay_date": str(PAY_DATE), "pay_frequency": "WEEKLY", "run_name": f"LT run {k:03d}"})
            rec["run_id"] = run["run_id"]
            save()
            print(f"{proj['name']}: {a.workers} workers, run {run['run_number']} ({time.time() - t0:.0f} s)")
        if n == 0 and new_run and not a.no_check:
            r = api.call("POST", f"/payroll-runs/{rec['run_id']}/calculate")
            print("check calculate answered:", json.dumps(r, default=str)[:200])

    # ---- data files for the flows (5-user originals are saved once in data/backup-5user/)
    bk = os.path.join(ROOT, "data", "backup-5user")
    if not os.path.isdir(bk):
        os.makedirs(bk)
        for f in ("runs.local.json", "timecards.local.json"):
            if os.path.exists(os.path.join(ROOT, "data", f)):
                shutil.copy(os.path.join(ROOT, "data", f), bk)
    runs, items = [], []
    for rec in sorted(m["seeded"], key=lambda r: r["project"]):
        pid = rec["project_id"]
        runs.append({"project": rec["project"], "start": str(PERIOD_START), "end": str(PERIOD_END), "pay_date": str(PAY_DATE),
                     "path": f"/projects/{pid}/payroll/runs/{rec['run_id']}"})
        # the SECOND worker: the lock step (seed_lock.py) fills the week before the entry week for the FIRST worker, and the app then
        # shows that week's days in the entry week (found 22 Dec 2026), so the entry/copy flows would find a "filled" week
        w = 1 if len(rec["workers"]) > 1 else 0
        items.append({"project": rec["project"], "worker": rec["workers"][w]["name"], "entry_week_start": ENTRY_WEEK,
                      "week_start": str(PERIOD_START), "week_label": "06 Dec - 12 Dec 2026",
                      "path": f"/projects/{pid}/engagements/{rec['engagements'][w]['id']}"})
    json.dump({"target": a.env, "client": "LT seed", "runs": runs}, open(os.path.join(ROOT, "data", "runs.local.json"), "w"), indent=1)
    json.dump({"target": a.env, "client": "LT seed", "items": items}, open(os.path.join(ROOT, "data", "timecards.local.json"), "w"), indent=1)
    print(f"done in {time.time() - t0:.0f} s: {len(runs)} runs, {len(items)} timecard targets written to data/")


if __name__ == "__main__":
    main()
