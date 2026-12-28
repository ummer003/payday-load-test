"""Load test SEED part D: data for the banking "Build file" flow (needs the user's OK: it creates data).

  python seed/seed_bank.py --env local03 --runs 1 [--steps funding,runs] [--dry-run]

steps:
  funding  one funding account (bank account tagged LT-) on the payroll-company employer of record ("PayDay ..."), set as the
           funding account of its sender profile (originator profile). Without it the ACH dashboard says NO_FUNDING_ACCOUNT.
  runs     for each of N unused projects (LT-Proj-0011 ...): 1 worker + engagement + one worked week of timecards + a worker bank
           account (direct deposit) + a payroll run, calculated and LOCKED. The flow (screens) then does Issue payments, Build file,
           Approve, Download, Settle. A pass uses one locked run up for good. Writes data/bankruns.local.json.
  big      (--big N) the big project of N workers (data/bigprojects.local.json, e.g. 10 or 175; made by seed_big.py, already calculated):
           a bank account for each of its workers, then the run is LOCKED. The banking flow then issues, releases (one by one),
           builds, approves, downloads, transmits and settles it, so the build file of a big run can be timed. Added to bankruns.local.json.
Progress is kept in seed/manifest.bank.<env>.json (resumes). Names carry the tag LT-, workers are named LT B0xx-01.
Test bank numbers only: routing 011000015 (valid ABA checksum), made-up account numbers.
"""
import argparse, json, os, sys, time
from datetime import datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import seed_a as s

ROUTING = "011000015"
PERIOD_START, PERIOD_END, PAY_DATE, HIRE = s.period_from_env()


def items(r):
    return r["items"] if isinstance(r, dict) and "items" in r else r


def mpath(env):
    return os.path.join(s.HERE, f"manifest.bank.{env}.json")


def load(env):
    return json.load(open(mpath(env), encoding="utf-8")) if os.path.exists(mpath(env)) else {"env": env, "runs": []}


def save(m):
    json.dump(m, open(mpath(m["env"]), "w", encoding="utf-8"), indent=1)


def funding(api, m, a):
    """One account per client (POST /payments/accounts, client_id = the LT client), then the sender profile's client-funding
    row (PUT .../client-funding) so the ACH dashboard no longer says NO_FUNDING_ACCOUNT for that client."""
    eor = [e for e in items(api.call("GET", "/employers", params={"entity_kind": "PAYROLL_COMPANY_EOR", "active": "true"}))
           if (e.get("legal_name") or "").startswith(a.employer)]
    if len(eor) != 1:
        sys.exit(f"expected exactly 1 active employer starting with {a.employer!r}, found {len(eor)}")
    prof = [p for p in items(api.call("GET", "/banking/ach/originator-profiles")) if p["employer_entity_id"] == eor[0]["id"]]
    if len(prof) != 1:
        sys.exit(f"expected exactly 1 sender profile for that employer, found {len(prof)}")
    prof = prof[0]
    proj = next(p for p in items(api.call("GET", "/projects/list", params={"search": "LT-Proj-0011", "page_size": 5})) if p["project_name"] == "LT-Proj-0011")
    client_id = api.call("GET", f"/projects/{proj['id']}")["client_id"]
    accts = api.call("GET", "/payments/accounts") or []
    accts = items(accts)
    acct = next((x for x in accts if x.get("client_id") == client_id and str(x.get("account_code", "")).startswith("LT-")), None)
    print(f"employer {eor[0]['legal_name']}, sender profile {prof['company_name']}, LT client {client_id}; payment accounts: {len(accts)}")
    if acct is None:
        if a.dry_run:
            print("  would create the account LT-FUND-001 for the LT client")
            return
        acct = api.call("POST", "/payments/accounts", json={
            "account_code": "LT-FUND-001", "name": "LT load test funding", "bank_name": "QA TEST BANK",
            "routing_number": ROUTING, "account_number": "7700110011", "client_id": client_id})
        print("  created account", acct.get("id"))
    m["funding_account_id"], m["originator_profile_id"], m["client_id"] = acct["id"], prof["id"], client_id
    save(m)
    cf = api.call("GET", f"/banking/ach/originator-profiles/{prof['id']}/client-funding")
    row = next((x for x in cf["clients"] if x["client_id"] == client_id), None)
    if row and row.get("funding_account_id") == acct["id"]:
        print("  client-funding already set")
        return
    if a.dry_run:
        print("  would set it as the client's funding account on the sender profile")
        return
    api.call("PUT", f"/banking/ach/originator-profiles/{prof['id']}/client-funding", json={"client_id": client_id, "funding_account_id": acct["id"]})
    print("  client funding set")
    stock(api, acct["id"], a)


def stock(api, account_id, a):
    """Issue payments needs verified check stock on the disbursement account (app answer NO_CHECK_STOCK, found 22 Dec 2026 on loadenv).
    A lot of laser checks is received by the admin and VERIFIED BY A SECOND PERSON: the approver login (data/approver.local.json)."""
    lots = api.call("GET", f"/check-printing/accounts/{account_id}/stock-lots") or []
    if any(x.get("verified_at") for x in lots):
        print("  check stock already verified")
        return
    if a.dry_run:
        print("  would receive + verify a lot of check stock")
        return
    lot = next((x for x in lots if not x.get("verified_at")), None) or api.call(
        "POST", f"/check-printing/accounts/{account_id}/stock-lots", json={"first_serial": 900001, "last_serial": 900100})
    ap = json.load(open(os.path.join(s.ROOT, "data", "approver.local.json"), encoding="utf-8"))["users"][0]
    api2 = s.Api(api.base)
    api2.login(ap["email"], ap["password"])
    api2.call("POST", f"/check-printing/stock-lots/{lot['id']}/verify", json={"first_seen": lot["first_serial"], "last_seen": lot["last_serial"]})
    print("  check stock received and verified (second person: approver)")


def runs(api, m, a):
    tpl = json.load(open(s.template_path(a.env), encoding="utf-8"))
    projs = {p["project_name"]: p for p in items(api.call("GET", "/projects/list", params={"search": "LT-Proj", "page_size": 100}))}
    names = [f"{s.TAG}Proj-{k:04d}" for k in range(a.first, a.first + a.runs)]
    for nm in names:
        if nm not in projs:
            sys.exit(f"project {nm} not found")
    for nm in names:
        k = int(nm.rsplit("-", 1)[1])
        pid = projs[nm]["id"]
        rec = next((x for x in m["runs"] if x["project_id"] == pid), None)
        if rec is None:
            rec = {"project_id": pid, "project": nm, "workers": [], "engagements": []}
            m["runs"].append(rec)
        if rec.get("locked"):
            print(f"{nm}: already locked, skipped")
            continue
        if a.dry_run:
            print(f"{nm}: would create worker LT B{k:03d}-01, timecards {PERIOD_START}..{PERIOD_END}, bank account, run (pay {PAY_DATE}), calculate, lock")
            continue
        client_id = api.call("GET", f"/projects/{pid}")["client_id"]
        name = f"LT B{k:03d}-01"
        wbody = {"first_name": "LT", "last_name": f"B{k:03d}-01", "date_of_birth": "1990-01-15", "gender": "male",
                 "ssn": f"402-{k % 90 + 10:02d}-0001", "tin_type": "SSN", "email": f"lt.b{k:03d}.01@yopmail.com",
                 "address_line1": "100 Load Test St", "state_name": "California", "city_name": "Los Angeles",
                 "county_name": "Los Angeles", "zip_code": "90001", "worker_type": "individual",
                 "default_federal_filing_status_id": tpl["federal_filing_status_id"]}
        s.build_worker(api, tpl, rec, name, wbody, client_id, pid, PERIOD_START, HIRE, lambda: save(m))
        wid = rec["workers"][0]["id"]
        if not rec.get("bank_account_id"):
            b = api.call("POST", f"/workers/{wid}/bank-accounts", json={
                "account_holder_name": name, "bank_name": "QA TEST BANK", "account_number": f"55{k:04d}{1:04d}",
                "routing_number": ROUTING, "account_type": "checking",
                "dd_authorization": {"source": "DESK_FORM", "reference": "LT-DD-AUTH", "signed_on": "2026-11-01"}})
            rec["bank_account_id"] = b["id"]
            save(m)
        if not rec.get("run_id"):
            run = api.call("POST", "/payroll-runs", json={
                "project_id": pid, "pay_period_start": str(PERIOD_START), "pay_period_end": str(PERIOD_END),
                "pay_date": str(PAY_DATE), "pay_frequency": "WEEKLY", "run_name": f"LT bank run {k:03d}"})
            rec["run_id"] = run["run_id"]
            save(m)
        if not rec.get("calculated"):
            api.call("POST", f"/payroll-runs/{rec['run_id']}/calculate")
            t1 = time.time()
            while True:
                st = api.call("GET", f"/payroll-runs/{rec['run_id']}/status")
                if st["status"] not in ("QUEUED", "CALCULATING", "RE_CALCULATING") or time.time() - t1 > 600:
                    break
                time.sleep(3)
            print(f"{nm}: calculate {st['status']} in {time.time() - t1:.0f} s, checks {st.get('check_count')}, errors {st.get('error_count')}")
            if st["status"] != "CALCULATED" or st.get("error_count"):
                sys.exit(f"{nm}: calculation did not end clean; stopped (run {rec['run_id']}); look on the screen")
            rec["calculated"] = True
            save(m)
        st = api.call("GET", f"/payroll-runs/{rec['run_id']}/status")
        if st["status"] != "LOCKED":
            api.call("POST", f"/payroll-runs/{rec['run_id']}/lock")  # answers at once, the lock itself runs in the background
            t2 = time.time()
            while st["status"] != "LOCKED" and time.time() - t2 < 180:
                time.sleep(3)
                st = api.call("GET", f"/payroll-runs/{rec['run_id']}/status")
        print(f"{nm}: lock -> {st['status']}")
        if st["status"] != "LOCKED":
            sys.exit(f"{nm}: run is {st['status']}, expected LOCKED")
        rec["locked"] = True
        save(m)
    if a.dry_run:
        return
    write_data(m, a)


def write_data(m, a):
    out = [{"project": r["project"], "worker": r["workers"][0]["name"], "workers": 1, "start": str(PERIOD_START), "end": str(PERIOD_END),
            "pay_date": str(PAY_DATE), "path": f"/projects/{r['project_id']}/payroll/runs/{r['run_id']}"}
           for r in m["runs"] if r.get("locked")]
    out += [dict(b["item"]) for b in m.get("big", []) if b.get("locked")]
    json.dump({"target": a.env, "client": "LT seed", "runs": out}, open(os.path.join(s.ROOT, "data", "bankruns.local.json"), "w"), indent=1)
    print(f"data/bankruns.local.json: {len(out)} locked run(s)")


def big(api, m, a):
    from concurrent.futures import ThreadPoolExecutor
    d = json.load(open(os.path.join(s.ROOT, "data", "bigprojects.local.json"), encoding="utf-8"))
    r = next((x for x in d["runs"] if int(x["workers"]) == a.big and int(x.get("index") or 0) == a.big_index), None)
    if r is None:
        sys.exit(f"no project with {a.big} workers (index {a.big_index}) in data/bigprojects.local.json")
    pid, rid = r["path"].split("/")[2], r["path"].rsplit("/", 1)[1]
    rec = next((x for x in m.setdefault("big", []) if x["project_id"] == pid), None)
    if rec is None:
        rec = {"project_id": pid, "run_id": rid, "project": r["project"]}
        m["big"].append(rec)
    if rec.get("locked") and not (a.new_run and not rec.get("fresh")):
        print(f"{r['project']}: already locked, skipped")
        return
    eng = items(api.call("GET", "/engagements/search", params={"project_id": pid, "limit": 500}))
    print(f"{r['project']}: {len(eng)} workers found, {r['workers']} expected")
    if len(eng) != int(r["workers"]):
        sys.exit("worker count differs from the data file: stopped")
    if a.dry_run:
        print("  would add a bank account to each worker, then lock the run")
        return
    done = set(rec.setdefault("banked", []))
    todo = [e for e in eng if e["worker_id"] not in done]

    def one(ie):
        i, e = ie
        if items(api.call("GET", f"/workers/{e['worker_id']}/bank-accounts") or []):
            return e["worker_id"]
        api.call("POST", f"/workers/{e['worker_id']}/bank-accounts", json={
            "account_holder_name": e["worker_name"], "bank_name": "QA TEST BANK", "account_number": f"66{a.big:04d}{i:04d}",
            "routing_number": ROUTING, "account_type": "checking",
            "dd_authorization": {"source": "DESK_FORM", "reference": "LT-DD-AUTH", "signed_on": "2026-11-01"}})
        return e["worker_id"]
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=4) as ex:
        for n, wid in enumerate(ex.map(one, list(enumerate(todo, 1))), 1):
            rec["banked"].append(wid)
            if n % 25 == 0:
                print(f"  {n}/{len(todo)} bank accounts ({time.time() - t0:.0f} s)")
                save(m)
    save(m)
    # The way each worker is paid (direct deposit or check) is decided when the run is CALCULATED. A run calculated before the bank accounts
    # existed pays everyone by check, and a locked run cannot be calculated again: void it and make a fresh run (leaves one Voided run).
    if a.new_run and not rec.get("fresh"):
        st0 = api.call("GET", f"/payroll-runs/{rid}/status")["status"]
        if st0 in ("CALCULATED", "LOCKED"):  # (already VOID after an earlier try: nothing to void)
            api.call("POST", f"/payroll-runs/{rid}/void", json={"reason": "Load test: run was calculated before the bank accounts existed (paid by check); fresh run for the direct-deposit test"})
            tv = time.time()
            while api.call("GET", f"/payroll-runs/{rid}/status")["status"] != "VOID" and time.time() - tv < 300:  # the void runs in the background
                time.sleep(3)
            print(f"{r['project']}: old run voided")
        run = api.call("POST", "/payroll-runs", json={
            "project_id": pid, "pay_period_start": r["start"], "pay_period_end": r["end"], "pay_date": r["pay_date"],
            "pay_frequency": "WEEKLY", "run_name": f"LT bank big run {a.big}"})
        rid = rec["run_id"] = run["run_id"]
        r = dict(r, path=f"/projects/{pid}/payroll/runs/{rid}")
        save(m)
        api.call("POST", f"/payroll-runs/{rid}/calculate")
        t1 = time.time()
        while True:
            st = api.call("GET", f"/payroll-runs/{rid}/status")
            if st["status"] not in ("QUEUED", "CALCULATING", "RE_CALCULATING") or time.time() - t1 > 1800:
                break
            time.sleep(3)
        print(f"{r['project']}: fresh run calculated {st['status']} in {time.time() - t1:.0f} s, checks {st.get('check_count')}, errors {st.get('error_count')}")
        if st["status"] != "CALCULATED" or st.get("error_count"):
            sys.exit("fresh run did not calculate cleanly: stopped")
        rec["fresh"] = True
        rec["path"] = r["path"]
        save(m)
    elif rec.get("path"):
        r = dict(r, path=rec["path"])
    st = api.call("GET", f"/payroll-runs/{rid}/status")
    if st["status"] not in ("CALCULATED", "LOCKED"):
        # a run the big seed made WITHOUT calculating: calculate it now that the bank accounts exist (pays by direct deposit)
        api.call("POST", f"/payroll-runs/{rid}/calculate")
        t1 = time.time()
        while True:
            st = api.call("GET", f"/payroll-runs/{rid}/status")
            if st["status"] not in ("QUEUED", "CALCULATING", "RE_CALCULATING") or time.time() - t1 > 1800:
                break
            time.sleep(3)
        print(f"{r['project']}: calculated {st['status']} in {time.time() - t1:.0f} s, checks {st.get('check_count')}, errors {st.get('error_count')}")
        if st["status"] != "CALCULATED" or st.get("error_count"):
            sys.exit(f"{r['project']}: calculation did not end clean: stopped")
    if st["status"] != "LOCKED":
        api.call("POST", f"/payroll-runs/{rid}/lock")
        t2 = time.time()
        while st["status"] != "LOCKED" and time.time() - t2 < 900:
            time.sleep(3)
            st = api.call("GET", f"/payroll-runs/{rid}/status")
    print(f"{r['project']}: lock -> {st['status']}")
    if st["status"] != "LOCKED":
        sys.exit("run did not lock")
    first = eng[0]["worker_name"].rsplit(" ", 1)[0]  # "LB 0010 W001" -> "LB 0010"
    token = eng[0]["worker_name"].split(" ", 1)[1].rstrip("0123456789")  # "0010 W": what the Held payments list shows for every worker ("0010 W001,LB")
    rec["item"] = {"project": r["project"], "worker": first, "token": token, "workers": int(r["workers"]), "start": r["start"], "end": r["end"],
                   "pay_date": r["pay_date"], "path": r["path"]}
    rec["locked"] = True
    save(m)
    write_data(m, a)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", default="local03")
    ap.add_argument("--steps", default="funding,runs")
    ap.add_argument("--runs", type=int, default=1, help="locked runs wanted")
    ap.add_argument("--first", type=int, default=11, help="number of the first LT-Proj project to use (11 = the first one without workers)")
    ap.add_argument("--new-run", action="store_true", help="step big: void the existing run and make a fresh one AFTER the bank accounts exist")
    ap.add_argument("--big-index", type=int, default=0, help="step big: which project of that size (0 = LT-Big-0175, 1 = LT-Big-0175-1 ...). Use a SECOND project for banking: the first one is the calculation test run")
    ap.add_argument("--big", type=int, default=10, help="step big: the big project with this many workers")
    ap.add_argument("--employer", default="PayDay (employer of record)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    admin, _ = s.load_logins()
    api = s.Api(s.APIS[a.env])
    api.login(admin["email"], admin["password"])
    m = load(a.env)
    if "funding" in a.steps.split(","):
        funding(api, m, a)
    if "runs" in a.steps.split(","):
        runs(api, m, a)
    if "big" in a.steps.split(","):
        big(api, m, a)


if __name__ == "__main__":
    main()
