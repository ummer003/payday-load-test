"""Canary probe: what does the REAL app do when the same timecard day is posted twice?

  python seed/probe_duplicate_day.py --plan seed/plan.<env>.json --yes

Why: a seed stopped at the wrong moment (Ctrl+C, network drop) can repeat a day that was already created, and we do not know if the
app then refuses it (an error: the resume stops loudly) or stores a second row (silently doubled hours). Learn it once, on the CANARY,
where one extra row hurts nobody.

It takes the first seeded project's first worker, posts Monday of the worked week a SECOND time (same body the seed sent) and prints the
answer of the app. It creates at most one extra timecard day. Then look at that worker's timecard on the screen (the text says which).
Needs the manifest of the seeded environment (run it from the folder that did the seeding). Refuses to run without --yes.
"""
import argparse, json, os, sys
from datetime import date, datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import seed_a as s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--yes", action="store_true", help="really post the duplicate day (ask the user first)")
    a = ap.parse_args()
    plan = json.load(open(a.plan, encoding="utf-8"))
    env = plan["env"]
    m = s.load_manifest(env)
    seeded = sorted((r for r in m.get("seeded", []) if r.get("engagements")), key=lambda r: r["project"])
    if not seeded:
        sys.exit(f"no seeded project with an engagement in seed/manifest.{env}.json: run this from the folder that did the seeding")
    rec = seeded[0]
    en, wk = rec["engagements"][0], rec["workers"][0]
    day = date.fromisoformat(plan["period"]["start"]) + timedelta(days=1)  # Monday of the worked week = day 1 the seed created
    at = lambda h, mi=0: datetime(day.year, day.month, day.day, h, mi).isoformat()
    body = {"engagement_id": en["id"], "work_date": str(day), "day_of_week": 1,
            "time_in": at(8), "time_out": at(17), "meal_break_1_out": at(12), "meal_break_1_in": at(12, 30)}
    print(f"{env}: {rec['project']}, worker {wk['name']}, day {day} (Monday): would be posted a second time")
    if not a.yes:
        sys.exit("dry run: nothing posted. Add --yes after the user has said OK (it adds at most one timecard day).")
    admin, _ = s.load_logins()
    api = s.Api(s.APIS[env])
    api.login(admin["email"], admin["password"])
    r = api.s.post(f"{api.base}/timecards/days", json=body, timeout=120)
    print(f"answer of the app: HTTP {r.status_code} {r.text[:300]}")
    if r.status_code >= 400:
        print("=> REFUSED. A resume after a hard stop would stop with this error (loud, nothing doubled): record the day in the "
              "manifest by hand ('days' list of that engagement), then run again.")
    else:
        print("=> ACCEPTED. Now open the worker's timecard for that week on the screen:\n"
              f"   {wk['name']}, Monday {day}: ONE entry = the app merged or ignored it; TWO entries = stored twice (hours doubled, "
              "tell dev, and never stop a seed with Ctrl+C: always run --verify after).")
    print("Write the result into README.md (refused / merged / stored twice).")


if __name__ == "__main__":
    main()
