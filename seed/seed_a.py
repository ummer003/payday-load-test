"""Load test SEED part A (plan v2, 18 Dec 2026): load users + a block of tagged projects, through the API.

  python seed/seed_a.py --env local03 --users 10 --projects 20            # create (skips what exists)
  python seed/seed_a.py --env local03 --users 10 --projects 20 --dry-run   # only say what would be created
  python seed/cleanup_a.py --env local03                                    # remove what the manifest lists

Rules
- Everything created is tagged "LT-" (names) / "qa-loadtest-" (logins) and written to seed/manifest.<env>.json, so cleanup
  removes only what this seed made. The manifest is the seed log (it is NOT a bug / QA-sheet record).
- Admin login comes from data/users.local.json (first user). Load users get the SAME password as qa-loadtest-1.
- Users are created ACTIVE (password set, no invite mail: send_welcome_email=false).
- Projects: opened to PAYMASTER + PAYMASTER_ADMIN by role (one call per project) so every load user sees them.
- Needs the API (not the screen). API addresses per env are below; add an env there before using it.
"""
import argparse, json, os, sys, time
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
APIS = {"local03": "http://localhost:8000/api/v1"}  # TEST / load env only after dev approves (see config/environments.js)
# More environments: seed/envs.local.json = {"envs": {"<name>": {"api": "http://host:8000/api/v1"}}} (merged in; never commit).
_ENVS_FILE = os.path.join(HERE, "envs.local.json")
if os.path.exists(_ENVS_FILE):
    for _name, _cfg in json.load(open(_ENVS_FILE, encoding="utf-8")).get("envs", {}).items():
        APIS[_name] = _cfg["api"]
TAG = "LT-"


def template_path(env):
    """Engagement template (ids of state/county/city/zip/filing status). These ids belong to ONE database: local03 keeps the
    original file, every other env needs its own, made by seed/capture_template.py."""
    own = os.path.join(HERE, f"_template_engagement.{env}.json")
    if os.path.exists(own):
        return own
    if env == "local03":
        return os.path.join(HERE, "_template_engagement.json")
    sys.exit(f"No engagement template for env {env!r}: run seed/capture_template.py --env {env} --engagement-id <id of one hand-built engagement>")


def period_from_env():
    """Dates come from the environment (set by seed_all.py from the plan); the old fixed dates stay the default."""
    from datetime import date
    g = lambda k, d: date.fromisoformat(os.environ.get(k, d))
    return (g("LT_PERIOD_START", "2026-12-06"), g("LT_PERIOD_END", "2026-12-12"), g("LT_PAY_DATE", "2026-12-30"),
            os.environ.get("LT_HIRE", "2026-11-01"))


def load_logins():
    users = json.load(open(os.path.join(ROOT, "data", "users.local.json"), encoding="utf-8"))["users"]
    admin = users[0]
    # another environment has another load password: LT_LOAD_PASSWORD (environment variable, never a file) overrides
    load_pw = os.environ.get("LT_LOAD_PASSWORD") or next(u["password"] for u in users if u["email"].startswith("qa-loadtest-1@"))
    return admin, load_pw


class Api:
    def __init__(self, base):
        self.base, self.s = base, requests.Session()

    def login(self, email, password):
        for _ in range(4):  # login limit = 5 per minute per account: wait it out instead of failing
            r = self.s.post(f"{self.base}/auth/login", json={"identifier": email, "password": password}, timeout=60)
            if r.status_code != 429:
                break
            print("login limit reached, waiting 65 s ...")
            time.sleep(65)
        r.raise_for_status()
        self.s.headers["Authorization"] = "Bearer " + r.json()["result"]["access_token"]

    def call(self, method, path, **kw):
        r = self.s.request(method, f"{self.base}{path}", timeout=120, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path} -> {r.status_code} {r.text[:300]}")
        return r.json().get("result")


def manifest_path(env):
    return os.path.join(HERE, f"manifest.{env}.json")


def load_manifest(env):
    p = manifest_path(env)
    if os.path.exists(p):
        return json.load(open(p, encoding="utf-8"))
    return {"env": env, "users": [], "clients": [], "projects": []}


def save_manifest(m):
    json.dump(m, open(manifest_path(m["env"]), "w", encoding="utf-8"), indent=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", default="local03")
    ap.add_argument("--users", type=int, default=10, help="number of load users, qa-loadtest-<first>.. (existing ones are kept)")
    ap.add_argument("--first", type=int, default=4, help="number of the first load user. 1-3 were made by hand (password not known to the seed)")
    ap.add_argument("--approver", action="store_true", default=True, help="also qa-loadtest-approver (PAYMASTER_ADMIN)")
    ap.add_argument("--projects", type=int, default=0, help="tagged projects wanted IN TOTAL (LT-Proj-0001 ...); only the missing ones are created")
    ap.add_argument("--clients", type=int, default=1, help="clients the projects are spread over")
    ap.add_argument("--employer", default="PayDay", help="legal name start of the employer of record the clients get")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if a.env not in APIS:
        sys.exit(f"No API address for env {a.env!r} in seed_a.py")

    admin, load_pw = load_logins()
    api = Api(APIS[a.env])
    api.login(admin["email"], admin["password"])
    m = load_manifest(a.env)
    t0 = time.time()

    # ---- users
    have = {u["email"].lower(): u for u in api.call("GET", "/users", params={"search": "qa-loadtest"})}
    wanted = [(f"qa-loadtest-{i}@yopmail.com", "PAYMASTER", f"Loadtest{i}") for i in range(a.first, a.first + a.users)]
    if a.approver:
        wanted.append(("qa-loadtest-approver@yopmail.com", "PAYMASTER_ADMIN", "LoadtestApprover"))
    for w in wanted:  # a load user inactivated by cleanup_a.py comes back
        u = have.get(w[0])
        if u and str(u.get("status", "")).lower().endswith("inactive") and not a.dry_run:
            api.call("PATCH", f"/users/{u['id']}/reactivate")
            print(f"reactivated {w[0]}")
    new = [w for w in wanted if w[0] not in have]
    print(f"users: {len(wanted)} wanted, {len(wanted) - len(new)} exist, {len(new)} to create")
    if new and not a.dry_run:
        made = api.call("POST", "/users/bulk", json={"users": [
            {"email": e, "password": load_pw, "first_name": "QA", "last_name": ln, "is_internal": True,
             "role_codes": [role], "send_welcome_email": False} for e, role, ln in new]})
        for u in made:
            m["users"].append({"id": u["id"] if "id" in u else u.get("user_id"), "email": u["email"]})
        save_manifest(m)

    # manifest users = the live load users this seed owns (not the three made by hand: qa-loadtest-1..3), rebuilt from the system
    if not a.dry_run:
        live = api.call("GET", "/users", params={"search": "qa-loadtest"})
        mine = {w[0] for w in wanted} - {f"qa-loadtest-{i}@yopmail.com" for i in (1, 2, 3)}
        m["users"] = [{"id": u["id"], "email": u["email"].lower()} for u in live if u["email"].lower() in mine]
        save_manifest(m)

    # ---- clients + projects
    if a.projects:
        if a.dry_run:
            print(f"projects: would create {a.projects} over {a.clients} client(s)")
        else:
            clients = [c for c in m["clients"]][: a.clients]
            for i in range(len(clients) + 1, a.clients + 1):
                eor = api.call("GET", "/employers", params={"entity_kind": "PAYROLL_COMPANY_EOR", "active": "true"})
                eor = eor["items"] if isinstance(eor, dict) and "items" in eor else eor
                eor = [e for e in eor if (e.get("legal_name") or "").startswith(a.employer)]
                if len(eor) != 1:
                    raise RuntimeError(f"expected exactly 1 active employer starting with {a.employer!r}, found {len(eor)}")
                c = api.call("POST", "/clients", json={
                    "client_name": f"{TAG}Client {i:03d}", "client_type": "OTHER",
                    "employer_of_record": {"employer_entity_id": eor[0]["id"]}})
                clients.append({"id": c["id"], "name": c["client_name"]})
                m["clients"].append(clients[-1])
                save_manifest(m)
            start = len(m["projects"])
            # --projects is the TOTAL wanted (a rerun tops up, never doubles). The manifest is the record: run from the folder that has it.
            missing = max(0, a.projects - start)
            print(f"projects: {start} in the manifest, {a.projects} wanted, {missing} to create")
            for k in range(start + 1, start + missing + 1):
                cl = clients[(k - 1) % len(clients)]
                p = api.call("POST", "/projects", json={
                    "project_name": f"{TAG}Proj-{k:04d}", "client_id": cl["id"],
                    "start_date": "2026-01-01", "end_date": "2026-12-31"})
                api.call("PUT", f"/projects/{p['id']}/access/roles", json={"roles": ["PAYMASTER", "PAYMASTER_ADMIN"]})
                m["projects"].append({"id": p["id"], "name": p["project_name"], "client_id": cl["id"]})
                if k % 10 == 0:
                    save_manifest(m)
            save_manifest(m)
            print(f"projects: created {missing} (total in manifest {len(m['projects'])})")
    print(f"done in {time.time() - t0:.1f} s; manifest: {manifest_path(a.env)}")


if __name__ == "__main__":
    main()
