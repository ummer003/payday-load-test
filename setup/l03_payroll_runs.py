"""Load-test data for the payroll calculation flow on LOCAL_03 (10 Dec 2026). Screen only, headless.

Uses the existing QA client "QA Larelocs Fresh five 12071311F" (made 7 Dec, replaced by 'five2' on 8 Dec):
adds timecards (same hours as the 7 Dec lines) for weeks with no timecards yet, creates 5 payroll runs,
calculates each once and writes data/runs.local.json for k6. Runs are NEVER locked / invoiced.
Safe to re-run: done steps are kept in data/setup-state.local.json.

usage: python load-test/setup/l03_payroll_runs.py
"""
import datetime, json, os, re, sys

PW = "d:/Payday_QA/08_Automation/pw"
sys.path.insert(0, PW)
from playwright.sync_api import sync_playwright
from pages.login import LoginPage
from builders import timecard
from flows import payroll as pr

D = datetime.date
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE, RUNS, LOG = f"{HERE}/data/setup-state.local.json", f"{HERE}/data/runs.local.json", f"{HERE}/results/setup-l03.log"
os.makedirs(f"{HERE}/results", exist_ok=True)
SRC = json.load(open(f"{PW}/reports/ahha/larelocs-fresh-five.json"))
assert SRC["cname"] == "QA Larelocs Fresh five 12071311F", SRC["cname"]
env = {k.strip().lstrip("\ufeff"): v.strip().strip("\"'") for k, v in
       (l.split("=", 1) for l in open("d:/payday-documentation/.env", encoding="utf-8-sig") if "=" in l and not l.lstrip().startswith("#"))}

M1, M2 = ("09:00 AM", "09:30 AM"), ("03:00 PM", "03:30 PM")
DAYS = {  # same hours as the 7 Dec lines L4 (C), L6 (F), L8 (E)
    "C": {"MON": ("03:30 AM", "07:00 PM", M1, M2), "TUE": ("03:30 AM", "07:00 PM", M1, M2), "WED": ("03:30 AM", "07:30 PM", M1, M2),
          "THU": ("03:30 AM", "07:00 PM", M1, M2), "FRI": ("05:30 AM", "06:00 PM", ("11:00 AM", "12:00 PM"))},
    "F": {"WED": ("01:30 PM", "06:30 PM"), "THU": ("01:30 PM", "06:30 PM")},
    "E": {"FRI": ("05:30 AM", "06:00 PM", ("11:00 AM", "11:30 AM"))},
}
# (project key, hourly workers, weeks_back (0 = this week 6-12 Dec, -1 = next week ...), pay date)
RUNPLAN = [
    ("crew", ["C", "F"], 0, D(2026, 12, 16)),
    ("crew", ["C", "F"], -1, D(2026, 12, 23)),
    ("crew", ["C", "F"], -2, D(2026, 12, 30)),
    ("911", ["E"], 0, D(2026, 12, 16)),
    ("911", ["E"], -1, D(2026, 12, 23)),
]
WEEK0 = D(2026, 12, 6)  # Sunday of the current week

st = json.load(open(STATE)) if os.path.exists(STATE) else {"done": [], "runs": []}


def save():
    json.dump(st, open(STATE, "w"), indent=1)


def note(s):
    print(s, flush=True)
    open(LOG, "a", encoding="utf-8").write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {s}\n")


class Keep:  # records are kept (no automatic cleanup); listed in the README instead
    def add(self, *a, **k):
        pass


with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(base_url="http://localhost:8080", viewport={"width": 1600, "height": 1300})
    ctx.route(re.compile(r"^(?!http://localhost[:/]|data:|blob:)"), lambda route: route.abort())
    p = ctx.new_page(); p.set_default_timeout(60_000)
    LoginPage(p).login_until_in(env["PAYDAY_ADMIN_02_EMAIL"], env["PAYDAY_ADMIN_02_PASSWORD"]); p.wait_for_timeout(2000)
    note(f"start: client {SRC['cname']}")
    for pk, workers, wb, payd in RUNPLAN:
        proj = SRC["projs"][pk]
        start = WEEK0 - datetime.timedelta(days=7 * wb); end = start + datetime.timedelta(days=6)
        for w in workers:
            key = f"tc:{pk}:{w}:{start}"
            if key in st["done"]:
                continue
            # after a stopped run some days may already be saved: enter only the days not showing the right times
            tw = timecard.open(p, proj, SRC["emps"][w], weeks_back=wb); timecard.wait_grid_still(tw)
            todo = {}
            for day, times in DAYS[w].items():
                shown = [re.sub(r" \(.*\)$", "", v.input_value()) for v in tw.times(day).all()[:2]]
                if shown != list(times[:2]):
                    todo[day] = times
            if todo:
                tw = timecard.week(p, Keep(), proj, SRC["emps"][w], todo, weeks_back=wb)
            label = tw.week_label()
            if len(todo) < len(DAYS[w]):
                note(f"already saved before: {sorted(set(DAYS[w]) - set(todo))}")
            assert f"{start.day:02d} {start:%b}" in label or f"{start.day} {start:%b}" in label, f"wrong week {label} (want {start})"
            note(f"timecard saved: {proj} / {SRC['emps'][w]['name']} / {label}")
            st["done"].append(key); save()
        key = f"run:{pk}:{start}"
        if key not in st["done"]:
            try:
                row = pr.run_row(p, proj, start)
            except AssertionError:
                row = None
            if not row:
                pr.create_run(p, proj, start, end, payd)
                note(f"run created: {proj} {start}..{end} pay {payd}")
            pr.open_run(p, proj, start)
            pr.calculate(p); p.wait_for_timeout(3000)
            path = p.url.replace("http://localhost:8080", "").split("?")[0]
            note(f"run calculated: {proj} {start} -> {path}")
            st["runs"].append({"project": proj, "start": str(start), "end": str(end), "pay_date": str(payd), "path": path})
            st["done"].append(key); save()
    b.close()

json.dump({"target": "local03", "client": SRC["cname"], "runs": st["runs"]}, open(RUNS, "w"), indent=2)
note(f"done: {len(st['runs'])} runs -> {RUNS}")
