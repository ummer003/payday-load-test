"""Rebuild seed/manifest.<env>.json from what is really in the app (GET calls only; nothing is created, changed or deleted in the app).

  python3 seed/rebuild_manifest.py --env loadenv [--worked-week 2026-12-06] [--lock-week 2026-12-20] [--out PATH]

Use when the seed was run by someone else (the manifest stayed on their computer). Afterwards seed_all.py / seed_runs.py /
seed_big.py / seed_bank.py continue from it and do not create the same project or worker twice.
Records follow the shapes the seed scripts write: users, clients, projects, seeded (LT-Proj-NNNN), big (LT-Big-NNNN), lock.
Days of each engagement are READ from its timecard of the worked week, so a half-built worker is finished by the next seed run.
The login is the first user of data/users.local.json. Also prints what it found, per project.
"""
import argparse, json, os, sys, collections
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import seed_a as s


def items(r):
    return r["items"] if isinstance(r, dict) and "items" in r else (r or [])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", required=True)
    ap.add_argument("--worked-week", default="2026-12-06")
    ap.add_argument("--lock-week", default="2026-12-20")
    ap.add_argument("--out")
    a = ap.parse_args()
    admin, _ = s.load_logins()
    api = s.Api(s.APIS[a.env])
    api.login(admin["email"], admin["password"])
    ww = date.fromisoformat(a.worked_week)
    lw = date.fromisoformat(a.lock_week)

    users = [u for u in items(api.call("GET", "/users", params={"search": "qa-loadtest"}))
             if u["email"].lower() not in {f"qa-loadtest-{i}@yopmail.com" for i in (1, 2, 3)}]
    projs = [p for p in items(api.call("GET", "/projects", params={"search": "LT-", "page_size": 200}))
             if p["project_name"].startswith("LT-")]
    clients = {}
    for p in projs:
        clients[p["client_id"]] = {"id": p["client_id"], "name": p["client_name"]}
    runs, off = [], 0
    while True:
        part = api.call("GET", "/payroll-runs", params={"offset": off}) or []
        runs += part
        off += 50
        if len(part) < 50:
            break
    live_runs = collections.defaultdict(list)
    for r in runs:
        if r["status"] not in ("VOID", "VOIDED") and r["pay_period_start"] == str(ww):
            live_runs[r["project_id"]].append(r)

    def week_timecards(pid, week):
        # the app ignores week_start on this list: take every timecard of the project and keep the ones that START on that week
        return {t["engagement_id"]: t for t in items(api.call("GET", "/timecards", params={"project_id": pid, "limit": 500}))
                if t["starting_date"] == str(week)}

    def days_of(tc):
        d = api.call("GET", f"/timecards/{tc['id']}")
        return sorted({(date.fromisoformat(x["work_date"]) - ww).days for x in d.get("days", [])})

    def build(p):
        eng = items(api.call("GET", "/engagements/search", params={"project_id": p["id"], "limit": 500}))
        # the seed names big-project workers "LB0175 W001" (first name "LB", last name "0175 W001"); the app shows "LB 0175 W001"
        fix = (lambda n: n.replace("LB ", "LB", 1)) if p["project_name"].startswith("LT-Big-") else (lambda n: n)
        for e in eng:
            e["worker_name"] = fix(e["worker_name"])
        eng.sort(key=lambda e: e["worker_name"])
        tcs = week_timecards(p["id"], ww)
        with ThreadPoolExecutor(8) as ex:
            days = list(ex.map(lambda e: days_of(tcs[e["id"]]) if e["id"] in tcs else [], eng))
        rec = {"project_id": p["id"], "project": p["project_name"], "client_id": p["client_id"],
               "workers": [{"id": e["worker_id"], "name": e["worker_name"]} for e in eng],
               "engagements": [{"id": e["id"], "worker": e["worker_name"], "days": d} for e, d in zip(eng, days)]}
        rr = live_runs.get(p["id"], [])
        if rr:
            rec["run_id"] = rr[0]["id"]
            if len(rr) > 1:
                print(f"  NOTE {p['project_name']}: {len(rr)} live runs for the worked week, took the first")
        return rec

    per_user = sorted((p for p in projs if p["project_name"].startswith("LT-Proj-")), key=lambda p: p["project_name"])
    big = sorted((p for p in projs if p["project_name"].startswith("LT-Big-")), key=lambda p: p["project_name"])
    seeded = [r for r in map(build, per_user) if r["engagements"]]
    bigs = []
    for p in big:
        r = build(p)
        r["roles_set"] = True
        bigs.append(r)
    lock = []
    for rec in seeded:
        for tid, tc in week_timecards(rec["project_id"], lw).items():
            for dd in api.call("GET", f"/timecards/{tc['id']}").get("days", []):
                lock.append({"project_id": rec["project_id"], "engagement_id": tid, "date": dd["work_date"]})

    m = {"env": a.env, "users": [{"id": u["id"], "email": u["email"].lower()} for u in users],
         "clients": list(clients.values()),
         "projects": [{"id": p["id"], "name": p["project_name"], "client_id": p["client_id"]} for p in per_user],
         "seeded": seeded, "big": bigs, "lock": lock}
    out = a.out or s.manifest_path(a.env)
    json.dump(m, open(out, "w", encoding="utf-8"), indent=1)
    print(f"users {len(m['users'])}, clients {len(m['clients'])}, per-user projects {len(per_user)}, lock days {len(lock)}")
    for r in seeded + bigs:
        full = sum(1 for e in r["engagements"] if e["days"] == [1, 2, 3, 4, 5])
        print(f"  {r['project']}: {len(r['workers'])} workers, {len(r['engagements'])} engagements ({full} with all 5 days), run {'yes' if r.get('run_id') else 'NO'}")
    print("written", out)


if __name__ == "__main__":
    main()
