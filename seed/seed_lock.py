"""Load test SEED part C: one extra worked week per project for the lock-invoice runs.

  python seed/seed_lock.py --env local03 --projects 10 --workers 1 --start 2026-12-20 --end 2026-12-26 --pay-date 2027-01-06 [--dry-run]

The lock-invoice flow makes its OWN payroll run each pass (Calculate > Lock > Generate Invoice > Void), so it needs no run, only a
project + period with timecards. This script adds Mon-Fri timecard days (08:00-17:00, 30 min meal) for the first W workers of the
first N seeded projects (seed_runs.py), in a period that must be DIFFERENT from the payroll-calc period (that period already holds
the unlocked run) and from the copy / entry weeks. Writes data/lockruns.local.json (the hand-made original is saved once in
data/backup-lock/). Progress is kept in seed/manifest.<env>.json ("lock") so a stopped run resumes. Each lock-invoice pass later
leaves one Voided run + one draft invoice that cannot be deleted: seed only as many projects as the passes need.
"""
import argparse, json, os, shutil, sys, time
from datetime import date, datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import seed_a as s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", default="local03")
    ap.add_argument("--projects", type=int, required=True)
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--start", required=True, help="Sunday that starts the period")
    ap.add_argument("--end", required=True, help="Saturday that ends the period")
    ap.add_argument("--pay-date", required=True)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    start, end, pay = date.fromisoformat(a.start), date.fromisoformat(a.end), date.fromisoformat(a.pay_date)
    if start.weekday() != 6 or end != start + timedelta(days=6) or pay <= end:
        sys.exit("period must run Sunday..Saturday and the pay date must be after it")
    m = s.load_manifest(a.env)
    seeded = sorted((r for r in m.get("seeded", []) if r.get("run_id")), key=lambda r: r["project"])[: a.projects]
    if len(seeded) < a.projects:
        sys.exit(f"manifest has {len(seeded)} seeded projects with a run; run seed_runs.py --projects {a.projects} first")
    m.setdefault("lock", [])
    done = {(x["engagement_id"], x["date"]) for x in m["lock"]}
    jobs = []
    for rec in seeded:
        for en in rec["engagements"][: a.workers]:
            for d in range(1, 6):
                day = start + timedelta(days=d)
                if (en["id"], str(day)) not in done:
                    jobs.append((rec, en, d, day))
    print(f"lock period {start}..{end} (pay {pay}): {len(seeded)} projects x {a.workers} worker(s); {len(jobs)} timecard days to create")
    if a.dry_run or not jobs:
        if not a.dry_run:
            write_data(a, m, seeded, start, end, pay)
        return
    admin, _ = s.load_logins()
    api = s.Api(s.APIS[a.env])
    api.login(admin["email"], admin["password"])
    t0 = time.time()
    for n, (rec, en, d, day) in enumerate(jobs, 1):
        at = lambda h, mi=0: datetime(day.year, day.month, day.day, h, mi).isoformat()
        api.call("POST", "/timecards/days", json={
            "engagement_id": en["id"], "work_date": str(day), "day_of_week": d,
            "time_in": at(8), "time_out": at(17), "meal_break_1_out": at(12), "meal_break_1_in": at(12, 30)})
        m["lock"].append({"project_id": rec["project_id"], "engagement_id": en["id"], "date": str(day)})
        s.save_manifest(m)
        if n % 10 == 0:
            print(f"  {n}/{len(jobs)} days ({time.time() - t0:.0f} s)")
    write_data(a, m, seeded, start, end, pay)


def write_data(a, m, seeded, start, end, pay):
    path = os.path.join(s.ROOT, "data", "lockruns.local.json")
    bk = os.path.join(s.ROOT, "data", "backup-lock")
    if os.path.exists(path) and not os.path.isdir(bk):
        os.makedirs(bk)
        shutil.copy(path, bk)
    items = [{"project": r["project"], "start": str(start), "end": str(end), "pay": str(pay), "worker": r["workers"][0]["name"]}
             for r in seeded]
    json.dump({"target": a.env, "client": "LT seed", "items": items}, open(path, "w"), indent=1)
    print(f"data/lockruns.local.json: {len(items)} items")


if __name__ == "__main__":
    main()
