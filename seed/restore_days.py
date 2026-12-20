"""Re-creates the seeded timecard days of ONE worker (written 19 Dec 2026 after the copy-flow cleanup deleted them).

  python seed/restore_days.py --worker "LT W001-01" --api http://<main-PC-IP>:8000/api/v1            # dry run: shows what it would do
  python seed/restore_days.py --worker "LT W001-01" --api http://<main-PC-IP>:8000/api/v1 --go       # writes the 5 days

Same values as seed_runs.py: Mon-Fri of 6-12 Dec 2026 (7-11 Dec), 08:00-17:00, 30 min meal (12:00-12:30).
Touches only this worker's engagement (id taken from the "path" of its entry in data/timecards.local.json). Logs in with the
first entry of data/users.local.json (admin); nothing is printed about the password.
It cannot read the week first (no read endpoint is known here): run it only when the week is EMPTY on screen. If a day already
exists the server may refuse (the script stops at the first error) or may create a second row - check the week on screen after.
"""
import argparse, json, os, re, sys
from datetime import date, datetime, timedelta
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

PERIOD_START = date(2026, 12, 6)  # Sunday; days are +1..+5 = Mon..Fri (same as seed_runs.py)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--worker", required=True, help='worker name as in data/timecards.local.json, e.g. "LT W001-01"')
    ap.add_argument("--api", required=True, help="backend base URL incl. /api/v1 (the main PC's address when run from another computer)")
    ap.add_argument("--go", action="store_true", help="really write (default: dry run)")
    a = ap.parse_args()

    items = json.load(open(os.path.join(ROOT, "data", "timecards.local.json"), encoding="utf-8"))["items"]
    hits = [i for i in items if i["worker"] == a.worker]
    if len(hits) != 1:
        sys.exit(f'{len(hits)} entries for worker "{a.worker}" in data/timecards.local.json (need exactly 1)')
    item = hits[0]
    m = re.search(r"/engagements/([0-9a-f-]{36})", item["path"])
    if not m:
        sys.exit("no engagement id in the path: " + item["path"])
    eng = m.group(1)
    print(f'worker "{a.worker}" ({item["project"]}), engagement {eng}')

    rows = []
    for d in range(1, 6):
        day = PERIOD_START + timedelta(days=d)
        at = lambda h, mi=0: datetime(day.year, day.month, day.day, h, mi).isoformat()
        rows.append({"engagement_id": eng, "work_date": str(day), "day_of_week": d,
                     "time_in": at(8), "time_out": at(17), "meal_break_1_out": at(12), "meal_break_1_in": at(12, 30)})
    for r in rows:
        print(f'  {"WRITE" if a.go else "would write"}: {r["work_date"]}  {r["time_in"][11:16]}-{r["time_out"][11:16]}, meal 12:00-12:30')
    if not a.go:
        print("dry run only - nothing written. Add --go to write (the week must be empty on screen).")
        return

    import seed_a as s  # needs Python 'requests'; only loaded when writing, so the dry run works without it
    admin, _ = s.load_logins()
    api = s.Api(a.api)
    api.login(admin["email"], admin["password"])
    for r in rows:
        api.call("POST", "/timecards/days", json=r)  # stops at the first error
        print("  created", r["work_date"])
    print("done: 5 days. Check the week 06 Dec - 12 Dec 2026 on screen (5 filled days, no doubles).")


if __name__ == "__main__":
    main()
