"""Read-only: finds the timecard page link of workers C, F (CREW) and E (911) of the QA load-test client on LOCAL_03
and writes data/timecards.local.json for the k6 timecard copy flow. Saves nothing in the app.

Target week for "Copy Previous Timecard" = a week with NO entries whose previous week has entries:
  C, F (CREW): 27 Dec 2026 (copies 20 Dec)      E (911): 20 Dec 2026 (copies 13 Dec)

usage: python load-test/setup/l03_timecard_targets.py
"""
import datetime, json, os, re, sys

PW = "d:/Payday_QA/08_Automation/pw"
sys.path.insert(0, PW)
from playwright.sync_api import sync_playwright
from pages.login import LoginPage
from builders import timecard

D = datetime.date
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = f"{HERE}/data/timecards.local.json"
SRC = json.load(open(f"{PW}/reports/ahha/larelocs-fresh-five.json"))
assert SRC["cname"] == "QA Larelocs Fresh five 12071311F", SRC["cname"]
env = {k.strip().lstrip("\ufeff"): v.strip().strip("\"'") for k, v in
       (l.split("=", 1) for l in open("d:/payday-documentation/.env", encoding="utf-8-sig") if "=" in l and not l.lstrip().startswith("#"))}

WEEK0 = D(2026, 12, 6)
# (project key, worker, weeks ahead of 6 Dec (0 = 6 Dec, 1 = 13 Dec ...))
PLAN = [("crew", "C", 3), ("crew", "F", 3), ("911", "E", 2)]

out = []
with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(base_url="http://localhost:8080", viewport={"width": 1600, "height": 1300})
    ctx.route(re.compile(r"^(?!http://localhost[:/]|data:|blob:)"), lambda route: route.abort())
    p = ctx.new_page(); p.set_default_timeout(60_000)
    LoginPage(p).login_until_in(env["PAYDAY_ADMIN_02_EMAIL"], env["PAYDAY_ADMIN_02_PASSWORD"]); p.wait_for_timeout(2000)
    for pk, w, ahead in PLAN:
        proj, emp = SRC["projs"][pk], SRC["emps"][w]
        tw = timecard.open(p, proj, emp, weeks_back=-ahead); timecard.wait_grid_still(tw)
        label = tw.week_label()
        start = WEEK0 + datetime.timedelta(days=7 * ahead)
        assert f"{start.day:02d} {start:%b}" in label or f"{start.day} {start:%b}" in label, f"wrong week {label} (want {start})"
        has_copy = tw.copy_previous_button().count() > 0  # button shows only on a week with no entries
        path = re.sub(r"\?.*$", "", p.url.replace("http://localhost:8080", ""))
        print(f"{pk}/{w}: week {label}; Copy Previous button shown={has_copy}; {path}", flush=True)
        # entry_week_start = a week with no entries for the hand-entry flow (flows/timecard-entry.js); different from the copy flow's week
        out.append({"project": proj, "worker": emp["name"], "entry_week_start": "2027-01-03", "week_start": str(start), "week_label": label,
                    "copy_button_seen": has_copy, "path": path})
    b.close()

json.dump({"target": "local03", "client": SRC["cname"], "items": out}, open(OUT, "w"), indent=2)
print("written", OUT)
