"""Continuation of l03_lock_void_check.py (11 Dec 2026): the first script locked + invoiced the spare 911 run (week 27 Dec 2026),
then stopped at the void step because its message check matched an OLD toast. This opens the run, reports its state, voids it
(only if it is still Locked) and then tries to create a NEW run for the same week. SAVES DATA (void, new run)."""
import datetime, os, re, sys, time

PW = "d:/Payday_QA/08_Automation/pw"
sys.path.insert(0, PW)
from playwright.sync_api import sync_playwright
from pages.login import LoginPage
from pages.forms import Dialog
from flows import payroll as pr

D = datetime.date
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = f"{HERE}/results/lock-void-check.log"
env = {k.strip().lstrip("\ufeff"): v.strip().strip("\"'") for k, v in
       (l.split("=", 1) for l in open("d:/payday-documentation/.env", encoding="utf-8-sig") if "=" in l and not l.lstrip().startswith("#"))}
PROJ = "QA LFresh 911 12071311F"
START, END, PAY = D(2026, 12, 27), D(2027, 1, 2), D(2027, 1, 6)
flat = lambda s: " ".join(s.split())


def note(s):
    print(s, flush=True)
    open(LOG, "a", encoding="utf-8").write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {s}\n")


with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(base_url="http://localhost:8080", viewport={"width": 1600, "height": 1300})
    ctx.route(re.compile(r"^(?!http://localhost[:/]|data:|blob:)"), lambda route: route.abort())
    p = ctx.new_page(); p.set_default_timeout(60_000)
    LoginPage(p).login_until_in(env["PAYDAY_ADMIN_02_EMAIL"], env["PAYDAY_ADMIN_02_PASSWORD"]); p.wait_for_timeout(2000)
    row = pr.run_row(p, PROJ, START)
    note(f"=== resume: list row now: {row['text'][:220]}")
    if row["status"] == "Locked":
        pr.open_run(p, PROJ, START)
        t = time.time()
        p.get_by_role("button", name="Void Run").first.click()
        d = Dialog(p, "Void Payroll Run")
        d.fill("Reason for Voiding", "Load-test check: spare run, voiding after lock + draft invoice")
        d.root.get_by_role("button", name="Void Payroll Run").click()
        outcome = None
        while time.time() - t < 120:
            p.wait_for_timeout(1000)
            dlg_open = p.get_by_role("dialog").filter(visible=True).count()
            toasts = [flat(x) for x in p.locator("[data-sonner-toast], [role=status], [role=alert]").all_inner_texts() if x.strip()]
            head = flat(p.locator("main").first.inner_text())[:200]
            if re.search(r"\bVoided\b", head) and not dlg_open:
                outcome = "VOIDED"; break
            if dlg_open and time.time() - t > 8:  # dialog still open after 8 s = refused
                outcome = f"DIALOG STILL OPEN: {flat(p.get_by_role('dialog').last.inner_text())[:500]}"; break
        note(f"{'OK  ' if outcome == 'VOIDED' else 'FAIL'} void run: {outcome} after {time.time() - t:.1f} s; toasts {toasts}; page {head}")
    else:
        note(f"run is {row['status']}, not Locked - nothing to void")

    row = pr.run_row(p, PROJ, START)
    note(f"list row after void: {row['text'][:220]}")
    if row["status"] == "Voided":
        t = time.time()
        try:
            num = pr.create_run(p, PROJ, START, END, PAY)
            note(f"OK   create NEW run for the same week: {time.time() - t:.1f} s, number {num}")
        except Exception as e:  # noqa: BLE001
            note(f"FAIL create NEW run for the same week: {str(e)[:400]}")
        p.goto("/payroll"); p.wait_for_timeout(3000)
        import flows.common  # noqa: F401
        rows = p.locator("tbody tr").filter(has_text=PROJ).filter(has_text="December 27, 2026")
        note(f"rows for this project + week: {[flat(x)[:150] for x in rows.all_inner_texts()]}")
    b.close()
note("=== done (resume)")
