"""Remove what seed_a.py created: ONLY the records listed in seed/manifest.<env>.json (projects and clients deleted, users inactivated).

  python seed/cleanup_a.py --env local03 [--dry-run]

Records the seed found already existing (qa-loadtest-1..3, made by hand) are not in the manifest and are never touched.
A record that cannot be deleted (e.g. a project that already has payroll) is reported and kept in the manifest.
"""
import argparse, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import seed_a as s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", default="local03")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    m = s.load_manifest(a.env)
    print(f"manifest: {len(m['projects'])} projects, {len(m['clients'])} clients, {len(m['users'])} users")
    if a.dry_run:
        return
    admin, _ = s.load_logins()
    api = s.Api(s.APIS[a.env])
    api.login(admin["email"], admin["password"])
    for key, path in (("projects", "/projects"), ("clients", "/clients")):
        kept, done = [], 0
        for rec in m[key]:
            try:
                api.call("DELETE", f"{path}/{rec['id']}")
                done += 1
            except RuntimeError as e:
                print(f"kept {key[:-1]} {rec.get('name') or rec.get('email')}: {e}")
                kept.append(rec)
        m[key] = kept
        s.save_manifest(m)
        print(f"{key}: deleted {done}, kept {len(kept)}")
    # users are INACTIVATED, not deleted: DELETE /users/{id} drops the connection once a user has logged in (rows refer to them).
    # They stay in the manifest; the next seed run reactivates them.
    for rec in m["users"]:
        try:
            api.call("PATCH", f"/users/{rec['id']}/inactivate")
        except RuntimeError as e:
            print(f"user {rec['email']}: {e}")
    print(f"users: {len(m['users'])} inactivated (kept in manifest)")


if __name__ == "__main__":
    main()
