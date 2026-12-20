"""Make the engagement template for an environment (the ids the seed needs to create workers/engagements there).

  python seed/capture_template.py --env <name> --engagement-id <id> [--dry-run]     # reads ONE engagement through the API (GET only)
  python seed/capture_template.py --env <name> --from-file engagement.json          # or from a saved copy of that engagement's JSON

Why: state / county / city / zip / filing-status ids are different in every database. The local03 template cannot be used
anywhere else. Build ONE engagement by hand on the screen in the new environment first (California, Los Angeles, hourly $30,
non-union, weekly, daily OT, filing status "Single or Married Filing Separately": same terms as seed_runs.py), then point this at it.
Only the five ids the seed uses are saved (no worker data). Writes seed/_template_engagement.<env>.json.
NOT TESTED against a second environment yet; the GET /engagements/<id> address is assumed from the POST one, check the first run.
"""
import argparse, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import seed_a as s

KEYS = ["federal_filing_status_id", "work_location_state_id", "work_location_county_id", "work_location_city_id", "work_location_zip_id"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", required=True)
    ap.add_argument("--engagement-id")
    ap.add_argument("--from-file")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if bool(a.engagement_id) == bool(a.from_file):
        sys.exit("give exactly one of --engagement-id / --from-file")
    if a.from_file:
        src = json.load(open(a.from_file, encoding="utf-8"))
        src = src.get("result", src)
    else:
        if a.env not in s.APIS:
            sys.exit(f"No API address for env {a.env!r}: add it to seed/envs.local.json")
        admin, _ = s.load_logins()
        api = s.Api(s.APIS[a.env])
        api.login(admin["email"], admin["password"])
        src = api.call("GET", f"/engagements/{a.engagement_id}")
    missing = [k for k in KEYS if not src.get(k)]
    if missing:
        sys.exit(f"engagement has no value for {missing}")
    tpl = {k: src[k] for k in KEYS}
    tpl["_source"] = {"env": a.env, "work_location": f"{src.get('work_location_city_name')}, {src.get('work_location_county_name')}, "
                      f"{src.get('work_location_state_name')} {src.get('work_location_zip_code')}",
                      "filing_status": src.get("federal_filing_status_name")}
    out = os.path.join(s.HERE, f"_template_engagement.{a.env}.json")
    print(json.dumps(tpl, indent=1))
    if a.dry_run:
        print("dry run: nothing written")
        return
    json.dump(tpl, open(out, "w", encoding="utf-8"), indent=1)
    print("written", out)


if __name__ == "__main__":
    main()
