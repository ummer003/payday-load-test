"""One-off check (11 Dec 2026, LOCAL_03, screen only): can a run be locked, invoiced, VOIDED, and a new run created for the same
week? Uses a SPARE period on the QA client's 911 project: week 27 Dec 2026 - 2 Jan 2027, worker E (not one of the 5 load-test runs).
SAVES DATA: 1 timecard day, 1 run (Locked -> Voided), 1 DRAFT invoice, then a 2nd (new) run for the same week.
Times every step so the numbers can go into the load-test plan. Prints one line per step; stops at the first failure.

usage: python load-test/setup/l03_lock_void_check.py
"""
import datetime, json, os, re, sys, time

PW = "d:/Payday_QA/08_Automation/pw"
sys.path.insert(0, PW)
from playwright.sync_api import sync_playwright, expect
from pages.login import LoginPage
from pages.forms import Dialog
from builders import timecard
from flows import payroll as pr

D = datetime.date
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = f"{HERE}/results/lock-void-check.log"
os.makedirs(f"{HERE}/results", exist_ok=True)
SRC = json.load(open(f"{PW}/reports/ahha/larelocs-fresh-five.json"))
assert SRC["cname"] == "QA Larelocs Fresh five 12071311F", SRC["cname"]
env = {k.strip().lstrip("\ufeff"): v.strip().strip("\"'") for k, v in
       (l.split("=", 1) for l in open("d:/payday-documentation/.env", encoding="utf-8-sig") if "=" in l and not l.lstrip().startswith("#"))}
PROJ, EMP = SRC["projs"]["911"], SRC["emps"]["E"]
START, END, PAY = D(2026, 12, 27), D(2027, 1, 2), D(2027, 1, 6)
WEEKS_BACK = -3  # 6 Dec + 3 weeks
TIMES = ("05:30 AM", "06:00 PM", ("11:00 AM", "11:30 AM"))


def note(s):
    print(s, flush=True)
    open(LOG, "a", encoding="utf-8").write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {s}\n")


class Keep:
    def add(self, *a, **k):
        pass


def timed(label, fn):
    t = time.time()
    try:
        r = fn()
        note(f"OK   {label}: {time.time() - t:.1f} s")
        return r
    except Exception as e:  # noqa: BLE001
        note(f"FAIL {label} after {time.time() - t:.1f} s: {str(e)[:400]}")
        raise


with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(base_url="http://localhost:8080", viewport={"width": 1600, "height": 1300})
    ctx.route(re.compile(r"^(?!http://localhost[:/]|data:|blob:)"), lambda route: route.abort())
    p = ctx.new_page(); p.set_default_timeout(60_000)
    LoginPage(p).login_until_in(env["PAYDAY_ADMIN_02_EMAIL"], env["PAYDAY_ADMIN_02_PASSWORD"]); p.wait_for_timeout(2000)
    note(f"=== start: {PROJ} / {EMP['name']} / {START}..{END} pay {PAY}")

    def timecard_step():
        tw = timecard.open(p, PROJ, EMP, weeks_back=WEEKS_BACK); timecard.wait_grid_still(tw)
        tw = timecard.week(p, Keep(), PROJ, EMP, {"TUE": TIMES}, weeks_back=WEEKS_BACK)
        note(f"     week shown: {tw.week_label()}")
    timed("timecard (1 day)", timecard_step)

    num = timed("create run", lambda: pr.create_run(p, PROJ, START, END, PAY))
    note(f"     run number {num}")
    timed("open run", lambda: pr.open_run(p, PROJ, START))
    timed("calculate", lambda: pr.calculate(p))
    timed("lock run", lambda: pr.lock(p))
    timed("generate invoice (draft)", lambda: pr.generate_invoice(p))
    note(f"     run page after invoice: {' '.join(p.locator('main').first.inner_text().split())[:260]}")
    note(f"     buttons: {[' '.join(x.split()) for x in p.locator('main button').all_inner_texts() if x.strip()][:12]}")

    # ---- void the locked run (a draft invoice exists) ----
    def void_step():
        p.get_by_role("button", name="Void Run").first.click()
        d = Dialog(p, "Void Payroll Run")
        d.fill("Reason for Voiding", "Load-test check: spare run, voiding after lock + draft invoice")
        d.root.get_by_role("button", name="Void Payroll Run").click()
        end = time.time() + 120
        while time.time() < end:
            body = " ".join(p.locator("body").inner_text().split())
            if re.search(r"\bVoided\b", body) and not p.get_by_role("dialog").filter(visible=True).count():
                note(f"     after void: {body[:300]}")
                return
            msgs = [" ".join(x.split()) for x in p.locator("[role=alert], [role=status], [data-sonner-toast], [class*='text-red'], [class*='text-error']").all_inner_texts() if x.strip()]
            if msgs and re.search(r"(?i)cannot|can't|unable|invoice|error|fail", " ".join(msgs)):
                note(f"     messages while voiding: {msgs}")
                raise AssertionError(f"void not accepted: {msgs}")
            p.wait_for_timeout(1000)
        raise AssertionError("run not Voided after 120 s")
    timed("void run (draft invoice present)", void_step)

    # ---- the list shows the voided run; can a NEW run be created for the same week? ----
    row = pr.run_row(p, PROJ, START)
    note(f"     list row after void: {row['text'][:200]}")
    num2 = timed("create NEW run for the same week", lambda: pr.create_run(p, PROJ, START, END, PAY))
    note(f"     new run number {num2} (old was {num})")
    p.goto("/payroll"); p.wait_for_timeout(3000)
    pr.run_row(p, PROJ, START)
    rows = p.locator("tbody tr").filter(has_text=PROJ).filter(has_text="December 27, 2026")
    note(f"     rows for this project + week: {[' '.join(t.split())[:150] for t in rows.all_inner_texts()]}")
    b.close()
note("=== done")
