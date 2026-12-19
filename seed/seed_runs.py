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
TEMPLATE = os.path.join(s.HERE, "_template_engagement.json")
PERIOD_START, PERIOD_END, PAY_DATE = date(2026, 12, 6), date(2026, 12, 12), date(2026, 12, 30)  # Sun..Sat, pay date in the future
ENTRY_WEEK = "2027-01-03"  # a week with no days, for the timecard-entry flow
HIRE = "2026-11-01"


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
    tpl = json.load(open(TEMPLATE, encoding="utf-8"))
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
        rec = next((x for x in m["seeded"] if x["project_id"] == proj["id"]), None)  # half-built project: reuse its workers
        fresh = rec is None
        if fresh:
            rec = {"project_id": proj["id"], "project": proj["name"], "client_id": proj["client_id"], "workers": [], "engagements": []}
            m["seeded"].append(rec)
        for w in range(1, (a.workers if fresh else 0) + 1):
            ssn = f"400-{k % 90 + 10:02d}-{w:04d}" if k < 90 else f"401-{k % 90 + 10:02d}-{w:04d}"
            name = f"LT W{k:03d}-{w:02d}"
            wk = api.call("POST", "/workers", json={
                "first_name": "LT", "last_name": f"W{k:03d}-{w:02d}", "date_of_birth": "1990-01-15", "gender": "male",
                "ssn": ssn, "tin_type": "SSN", "email": f"lt.w{k:03d}.{w:02d}@yopmail.com",
                "address_line1": "100 Load Test St", "state_name": "California", "city_name": "Los Angeles",
                "county_name": "Los Angeles", "zip_code": "90001", "worker_type": "individual",
                "default_federal_filing_status_id": tpl["federal_filing_status_id"]})
            en = api.call("POST", "/engagements", json={
                "worker_id": wk["id"], "client_id": proj["client_id"], "project_id": proj["id"],
                "worker_classification": "EMPLOYEE_W2", "hire_date": HIRE, "job_title": "Site Rep", "employee_type": "CREW",
                "work_location_state_id": tpl["work_location_state_id"], "work_location_county_id": tpl["work_location_county_id"],
                "work_location_city_id": tpl["work_location_city_id"], "work_location_zip_id": tpl["work_location_zip_id"],
                "pay_type": "hourly", "pay_rate": "30.00", "payroll_type": "non_union", "overtime_eligible": True,
                "pay_frequency": "weekly", "standard_hours_per_day": "8.00", "ot_hourly_rate": "30.00", "ot_law": "daily",
                "federal_filing_status_id": tpl["federal_filing_status_id"],
                "state_filing_statuses": [{"state_id": tpl["work_location_state_id"], "filing_status_id": tpl["federal_filing_status_id"],
                                           "is_home_state": True}]})
            rec["workers"].append({"id": wk["id"], "name": name})
            rec["engagements"].append({"id": en["id"], "worker": name})
            s.save_manifest(m)
            for d in range(1, 6):  # Mon..Fri of the period, 08:00-17:00, 30 min meal
                day = PERIOD_START + timedelta(days=d)
                at = lambda h, mi=0: datetime(day.year, day.month, day.day, h, mi).isoformat()
                api.call("POST", "/timecards/days", json={
                    "engagement_id": en["id"], "work_date": str(day), "day_of_week": d,
                    "time_in": at(8), "time_out": at(17), "meal_break_1_out": at(12), "meal_break_1_in": at(12, 30)})
        run = api.call("POST", "/payroll-runs", json={
            "project_id": proj["id"], "pay_period_start": str(PERIOD_START), "pay_period_end": str(PERIOD_END),
            "pay_date": str(PAY_DATE), "pay_frequency": "WEEKLY", "run_name": f"LT run {k:03d}"})
        rec["run_id"] = run["run_id"]
        s.save_manifest(m)
        print(f"{proj['name']}: {a.workers} workers, run {run['run_number']} ({time.time() - t0:.0f} s)")
        if n == 0 and not a.no_check:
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
        items.append({"project": rec["project"], "worker": rec["workers"][0]["name"], "entry_week_start": ENTRY_WEEK,
                      "week_start": str(PERIOD_START), "week_label": "06 Dec - 12 Dec 2026",
                      "path": f"/projects/{pid}/engagements/{rec['engagements'][0]['id']}"})
    json.dump({"target": a.env, "client": "LT seed", "runs": runs}, open(os.path.join(ROOT, "data", "runs.local.json"), "w"), indent=1)
    json.dump({"target": a.env, "client": "LT seed", "items": items}, open(os.path.join(ROOT, "data", "timecards.local.json"), "w"), indent=1)
    print(f"done in {time.time() - t0:.0f} s: {len(runs)} runs, {len(items)} timecard targets written to data/")


if __name__ == "__main__":
    main()
