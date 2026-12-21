"""Load test SEED, everything in one go, from a plan file. Calls the single seed scripts in order (each one resumes, so a stopped
run is simply started again):

  1 users     seed_a.py     load users, approver, client(s), LT- projects
  2 runs      seed_runs.py  per-user projects: workers, one worked week, one unlocked run  -> data/runs + timecards files
  3 big       seed_big.py   big projects (B-steps / R-steps): N workers, one run each      -> data/bigprojects.local.json
  4 lock      seed_lock.py  an extra worked week for the lock-invoice runs                  -> data/lockruns.local.json
  4b bank     seed_bank.py  banking "Build file" flow: funding account + locked runs with direct-deposit workers -> data/bankruns.local.json
  5 files     fixes data/timecards.local.json (copy target week = period start + 7 days, entry week) after step 2

  python seed/seed_all.py --plan seed/plan.<env>.json --check-plan      # only read + check the plan, no network, nothing created
  python seed/seed_all.py --plan seed/plan.<env>.json --dry-run         # each step says what it would do (step 1 logs in, read-only)
  python seed/seed_all.py --plan seed/plan.<env>.json --preflight      # read-only: will this seed work on that environment? (seed_check.py)
  python seed/seed_all.py --plan seed/plan.<env>.json --verify         # read-only, after seeding: is the planned data really there?
  python seed/seed_all.py --plan seed/plan.<env>.json --yes             # REALLY creates data (ask the user first, see CLAUDE.md)
  add --only users,runs,big,lock,files to run some steps

The plan holds every date and size, so nothing is fixed in the scripts. New environment: seed/envs.local.json (API address),
seed/capture_template.py (ids of that database), admin login in data/users.local.json, LT_LOAD_PASSWORD (env var) if the load
password differs. The data lives in that environment's database: a new environment is seeded from zero.
"""
import argparse, json, os, subprocess, sys
from datetime import date, timedelta
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import seed_a as s

STEPS = ["users", "runs", "big", "lock", "bank", "files"]
SEC_PER_WORKER = 4.6  # measured on local03 (README / CLAUDE.md note); other environments will differ


def d(txt, what):
    try:
        return date.fromisoformat(txt)
    except Exception:
        sys.exit(f"plan: {what} {txt!r} is not a date (YYYY-MM-DD)")


def check(plan):
    """Return the list of problems; empty = plan is consistent."""
    bad = []
    for k in ("env", "period", "entry_week", "users", "projects", "per_user"):
        if k not in plan:
            bad.append(f"missing '{k}'")
    if bad:
        return bad
    if plan["env"] not in s.APIS:
        bad.append(f"env {plan['env']!r} has no API address (seed_a.py / seed/envs.local.json)")
    try:
        s.template_path(plan["env"])
    except SystemExit as e:
        bad.append(str(e))
    p = plan["period"]
    ps, pe, pay = d(p["start"], "period.start"), d(p["end"], "period.end"), d(p["pay_date"], "period.pay_date")
    ew = d(plan["entry_week"], "entry_week")
    if ps.weekday() != 6 or pe != ps + timedelta(days=6):
        bad.append("period must run Sunday..Saturday")
    if pay <= pe:
        bad.append("period.pay_date must be after the period end")
    if ew.weekday() != 6:
        bad.append("entry_week must be a Sunday")
    copy_week = ps + timedelta(days=7)
    if ew in (ps, copy_week):
        bad.append("entry_week must differ from the worked week and from the copy week (period start + 7 days)")
    pd = plan.get("project_dates")
    if pd is not None:
        pds = d(pd.get("start", s.PROJECT_START), "project_dates.start")
        open_end = "end" in pd and not pd["end"]  # "end": null = open-ended project, nothing to compare
        pde = date.max if open_end else d(pd.get("end", s.PROJECT_END), "project_dates.end")
        if pde <= pds:
            bad.append("project_dates.end must be after project_dates.start")
        lkp = plan.get("lock") or {}
        for name, a_, b_ in (("worked week", ps, pe), ("copy week", copy_week, copy_week + timedelta(days=6)),
                             ("entry week", ew, ew + timedelta(days=6)), ("pay date", pay, pay),
                             ("lock week", d(lkp["start"], "lock.start") if lkp else None, d(lkp["end"], "lock.end") if lkp else None)):
            if a_ is not None and (a_ < pds or b_ > pde):
                bad.append(f"{name} ({a_}..{b_}) is outside project_dates {pds}..{pde}: the app may refuse timecards or runs there")
    bk = plan.get("bank")
    if bk:
        if bk["first"] <= plan["per_user"]["projects"]:
            bad.append(f"bank.first ({bk['first']}) must come after the per-user projects (1..{plan['per_user']['projects']}): those already hold the payroll-calc runs")
        bg = bk.get("big")
        if bg:
            have = next((b.get("projects", 1) for b in plan.get("big", []) if b.get("workers") == bg["workers"]), 0)
            if have < bg.get("index", 1) + 1:
                bad.append(f"bank.big: {bg['workers']} workers index {bg.get('index', 1)} needs a big entry with projects: {bg.get('index', 1) + 1} (a SECOND project of that size, the first is the calculation test run)")
        if bk["first"] + bk["runs"] - 1 > plan["projects"]:
            bad.append(f"bank needs projects up to {bk['first'] + bk['runs'] - 1} but the plan creates only {plan['projects']}")
    if plan["per_user"]["projects"] > plan["users"]["count"]:
        bad.append("per_user.projects is more than users.count: one login per virtual user, never more users than accounts")
    if plan["per_user"]["projects"] > plan["projects"]:
        bad.append("per_user.projects is more than projects")
    sizes = [b.get("workers") for b in plan.get("big", [])]
    for w in sorted({x for x in sizes if sizes.count(x) > 1}):
        bad.append(f"big: size {w} is listed more than once (names would collide): use one entry with projects: N")
    for b in plan.get("big", []):
        w, n = b.get("workers", 0), b.get("projects", 1)
        span = w // 100 + 1  # must match seed_big.py (SSN group digits per project)
        if n < 1 or 10 + w // 100 + span * (n - 1) > 99:
            bad.append(f"big {w}: {n} projects of this size do not fit (most possible: {(89 // span) + 1})")
    lk = plan.get("lock")
    if lk:
        ls, le = d(lk["start"], "lock.start"), d(lk["end"], "lock.end")
        if ls.weekday() != 6 or le != ls + timedelta(days=6):
            bad.append("lock period must run Sunday..Saturday")
        for name, wk in (("the worked week", ps), ("the copy week", copy_week), ("the entry week", ew)):
            if ls == wk:
                bad.append(f"lock.start equals {name}: pick another week")
        if lk["projects"] > plan["per_user"]["projects"]:
            bad.append("lock.projects is more than per_user.projects (lock uses the per-user projects)")
    return bad


def commands(plan):
    py, e = sys.executable, plan["env"]
    pd = plan.get("project_dates") or {}
    pdargs = (["--project-start", pd["start"]] if pd.get("start") else []) + (["--project-end", pd["end"] or "none"] if "end" in pd else [])
    u, pu = plan["users"], plan["per_user"]
    cmds = {
        "users": [[py, os.path.join(HERE, "seed_a.py"), "--env", e, "--users", str(u["count"]), "--first", str(u.get("first", 4)),
                   "--projects", str(plan["projects"]), "--clients", str(plan.get("clients", 1)), "--employer", plan.get("employer", "PayDay")] + pdargs],
        "runs": [[py, os.path.join(HERE, "seed_runs.py"), "--env", e, "--projects", str(pu["projects"]), "--workers", str(pu["workers"])]],
        "big": [],
        "lock": [],
        "bank": [],
    }
    for b in plan.get("big", []):
        for i in range(b.get("projects", 1)):
            c = [py, os.path.join(HERE, "seed_big.py"), "--env", e, "--workers", str(b["workers"]), "--index", str(i)]
            c += pdargs
            if b.get("calculate"):
                c.append("--calculate")
            cmds["big"].append(c)
    lk = plan.get("lock")
    if lk:
        cmds["lock"].append([py, os.path.join(HERE, "seed_lock.py"), "--env", e, "--projects", str(lk["projects"]), "--workers", str(lk.get("workers", 1)),
                             "--start", lk["start"], "--end", lk["end"], "--pay-date", lk["pay_date"]])
    bk = plan.get("bank")
    if bk:
        cmds["bank"].append([py, os.path.join(HERE, "seed_bank.py"), "--env", e, "--runs", str(bk["runs"]), "--first", str(bk["first"]),
                             "--employer", plan.get("employer", "PayDay")])
        bg = bk.get("big")
        if bg:  # banking on a big project: its own (second) project of that size, bank accounts first, then calculate + lock
            cmds["bank"].append([py, os.path.join(HERE, "seed_bank.py"), "--env", e, "--steps", "big", "--big", str(bg["workers"]), "--big-index", str(bg.get("index", 1))])
    return cmds


def child_env(plan):
    p = plan["period"]
    env = dict(os.environ, LT_PERIOD_START=p["start"], LT_PERIOD_END=p["end"], LT_PAY_DATE=p["pay_date"], LT_ENTRY_WEEK=plan["entry_week"])
    if p.get("hire"):
        env["LT_HIRE"] = p["hire"]
    return env


def fix_timecards_file(plan, data_dir=None):
    """seed_runs.py writes week_start = the worked week; the copy flow needs the EMPTY week after it (decision of 19 Dec 2026)."""
    path = os.path.join(data_dir or os.path.join(s.ROOT, "data"), "timecards.local.json")
    if not os.path.exists(path):
        print("files: data/timecards.local.json not there yet (run step runs first)")
        return 0
    data = json.load(open(path, encoding="utf-8"))
    if data.get("target") != plan["env"]:
        sys.exit(f"files: data/timecards.local.json is for {data.get('target')!r}, plan is for {plan['env']!r}: not touching it")
    ws = d(plan["period"]["start"], "period.start") + timedelta(days=7)
    label = f"{ws:%d %b} - {ws + timedelta(days=6):%d %b %Y}"
    for it in data["items"]:
        it["week_start"], it["week_label"], it["entry_week_start"] = str(ws), label, plan["entry_week"]
    json.dump(data, open(path, "w", encoding="utf-8"), indent=1)
    print(f"files: {len(data['items'])} timecard targets -> copy week {ws} ({label}), entry week {plan['entry_week']}")
    return len(data["items"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--only", default=",".join(STEPS))
    ap.add_argument("--check-plan", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--yes", action="store_true", help="really create data")
    ap.add_argument("--preflight", action="store_true", help="BEFORE seeding: read-only check that this seed will work on the environment")
    ap.add_argument("--verify", action="store_true", help="AFTER seeding: read-only check that the plan's data is really there")
    a = ap.parse_args()
    plan = json.load(open(a.plan, encoding="utf-8"))
    only = [x for x in a.only.split(",") if x]
    if any(x not in STEPS for x in only):
        sys.exit(f"--only: choose from {STEPS}")
    if a.preflight:
        import seed_check
        sys.exit(seed_check.preflight(plan, check))
    bad = check(plan)
    for b in bad:
        print("PLAN PROBLEM:", b)
    if bad:
        sys.exit(1)
    if a.verify:
        import seed_check
        sys.exit(seed_check.verify(plan))
    cmds = commands(plan)
    workers = sum(b["workers"] * b.get("projects", 1) for b in plan.get("big", []))
    print(f"env {plan['env']} | period {plan['period']['start']}..{plan['period']['end']} pay {plan['period']['pay_date']} | "
          f"copy week {d(plan['period']['start'], '') + timedelta(days=7)} | entry week {plan['entry_week']}")
    print(f"{plan['users']['count']} users, {plan['projects']} projects, {plan['per_user']['projects']} per-user projects x {plan['per_user']['workers']} workers, "
          f"big workers {workers} (about {workers * SEC_PER_WORKER / 60:.0f} min on local03 timing), lock projects {plan.get('lock', {}).get('projects', 0)}")
    if a.check_plan:
        print("plan OK (nothing contacted, nothing created)")
        return
    if not (a.dry_run or a.yes):
        sys.exit("this creates data in the app: add --dry-run to look, or --yes after the user has said OK")
    for step in only:
        print(f"\n=== {step} ===")
        if step == "files":
            if not a.dry_run:
                fix_timecards_file(plan)
            continue
        for c in cmds[step]:
            c = c + (["--dry-run"] if a.dry_run else [])
            print(">", " ".join(os.path.basename(x) if i < 2 else x for i, x in enumerate(c)))
            r = subprocess.run(c, env=child_env(plan))
            if r.returncode:
                sys.exit(f"step {step} stopped with exit code {r.returncode}: fix it, then start again (finished work is skipped)")
    print("\nall requested steps finished")


if __name__ == "__main__":
    main()
