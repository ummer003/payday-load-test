# Seeding the PayDay load-test data: instructions for ops

Written for the person who runs the seed on the load environment. Nothing here is secret. Logins and passwords are sent separately, never by this file.
**Nothing is created until you run a command with `--yes`.** Every other command only reads.

## 1. What this does
The load test (real Chrome windows, 5 to 10 users) needs data that does not exist in a new database: test users, a client, projects, workers with one worked week, unlocked payroll runs, big projects of 175 / 250 / 300 workers, and a pool of 32 small projects. The seed scripts in `seed/` create it through the API. Everything is tagged: `LT-` for clients, projects and workers; `qa-loadtest-` for users (created without welcome mail).
The full seed makes about 1,575 workers and takes about 2 hours (about 4.6 s per worker on our test PC; yours may differ). The scripts can be stopped and started again (they resume). Do not stop a running seed with Ctrl+C; if it was stopped, run `--verify` before going on.

## 2. Before you start (we agree these first)
- **Name** of the environment, used everywhere: `loadenv` is the placeholder in our plan files. Change it if you prefer another name, in the plan file and in `seed/envs.local.json`.
- **Dates (set by QA on 21 Dec 2026, weeks in December; both plan files already hold them):** worked week Sun 6 Dec to Sat 12 Dec 2026 (pay date 30 Dec), copy week 13 to 19 Dec (empty), lock week 20 to 26 Dec (empty; pay date 6 Jan 2027), entry week 27 Dec to 2 Jan 2027 (empty). **The load run must happen before 30 Dec 2026**, because the pay date of the seeded runs must still be in the future (the app may refuse a run for a past pay date). If the dates change, rules (checked by `--check-plan`):
  - `period`: Sunday to Saturday; `pay_date` after the end; `hire` before the period and on or after the employer-of-record start.
  - copy week = period start + 7 days; `entry_week` is a Sunday that is neither the worked week nor the copy week.
  - `lock.start` .. `lock.end`: Sunday to Saturday, different from the other weeks, and the week must be EMPTY on the screen (no locked run).
- One **engagement built by hand** on the screen of that environment: California, Los Angeles, hourly $30, non-union, weekly pay, daily overtime, filing status "Single or Married Filing Separately", hired before the period. Note its id. (Ids of states, counties and filing statuses differ in every database; the seed copies them from this engagement.)
- Exactly **one active payroll-company employer** whose name starts with "PayDay (employer of record)" (the plan uses this exact start; the seed stops if there is not exactly one), with employer-of-record dates that cover the pay periods. **The employer-of-record START date must be 1 Jan 2026** (set it in the app before seeding). On our test PC it was 20 Dec 2026 at first and timecards before that date could not be priced ("no employer of record for the engagement"), which slowed the reports worker; changing it to 1 Jan 2026 cleared those errors. Check also that it has no end date before the test periods.
- Project dates: the plan has `"project_dates": {"start": "2026-01-01", "end": "2027-12-31"}`. Every project the seed creates gets these dates (the app does not accept a project without an end date; default 1 Jan 2026 to 31 Dec 2026 if the field is missing). They must cover the worked, copy, entry and lock weeks and the pay date: `--check-plan` says so if not. Project names are like `LT-Proj-0001` and `LT-Big-0175` (at most 14 characters).
- **Banking set-up (for the banking "Build file" test; the seed does NOT create these, ops must have them):** a bank (ODFI) profile with ACH switched on, and a sender (originator) profile for the "PayDay (employer of record)" employer. On our test PC: bank CITIZENS "QA Test Bank", one sender profile PAYDAY. The seed then adds one payment account (`LT-FUND-001`, test bank numbers) for the LT client, links it as that client's funding account, and creates a few locked runs with direct-deposit workers (step `bank`). It also builds a SECOND 175-worker project (`LT-Big-0175-1`, in the plan `big` entry `projects: 2`) used only for the big banking test: the step `bank` adds a bank account to each of its workers, then calculates and locks its run (about 16 min plus the calculation). The first 175 project stays uncalculated for the B-step test. Tell QA the environment's ACH timing rules (prenote wait, same-day effect, file cut-off time): on our test PC they are in "test timing" (no waits), the real environment may hold payments longer.
- The load users and **`qa-loadtest-approver`** (Paymaster Admin) exist after the seed's first step: the banking test needs the approver as the second person.
- An **admin login** that may create users, clients, projects and workers. QA sends it privately.
- API docs (`/openapi.json` or `/docs`) switched on: the preflight reads them to check the calls.
- Know how the **login limit** is set (5 sign-ins a minute per account is assumed) and who watches CPU / memory / database during the later load runs.

## 3. On the computer that runs the seed
1. Python 3.10 or newer and `pip install requests`. The repo (public): https://github.com/ummer003/payday-load-test (folder `seed/`). Nothing else is needed.
2. `data/users.local.json` (not in git): the **admin login first**:
   `{"users": [{"email": "<admin email>", "password": "<admin password>"}]}`
3. `seed/envs.local.json` (not in git): `{"envs": {"loadenv": {"api": "http://<API host>:8000/api/v1"}}}`
4. The load password for the test users, as an environment variable for this session only (never in a file or a chat):
   Windows `set LT_LOAD_PASSWORD=...`  /  Linux `export LT_LOAD_PASSWORD=...`
5. Plan files: `seed/plan.loadenv.canary.json` (small) and `seed/plan.loadenv.json` (full). QA sends them; they are not in git because they are local copies of the examples `seed/plan.canary.example.json` and `seed/plan.bigsteps.example.json`.

## 4. Steps, in this order (stop at the first problem and tell QA)
**Read-only:**
```
python seed/capture_template.py --env loadenv --engagement-id <id> --dry-run     # read the printed location and filing status: they must be the ones you built
python seed/capture_template.py --env loadenv --engagement-id <id>               # writes seed/_template_engagement.loadenv.json
python seed/seed_all.py --plan seed/plan.loadenv.canary.json --check-plan
python seed/seed_all.py --plan seed/plan.loadenv.canary.json --preflight          # every FAIL must be fixed or understood
```
(If the engagement address in `capture_template.py` fails, save that engagement's JSON and use `--from-file engagement.json`.)

**Canary (creates a little data):**
```
python seed/seed_all.py --plan seed/plan.loadenv.canary.json --dry-run
python seed/seed_all.py --plan seed/plan.loadenv.canary.json --yes
python seed/seed_all.py --plan seed/plan.loadenv.canary.json --verify              # must end with exit code 0
```
Then look on the screen as `qa-loadtest-4`: the project `LT-Proj-0001`, its 2 workers, their timecards and its run. Also `LT-Proj-0002`: one worker with a bank account and a LOCKED run (for the banking test), and in Banking the funding account `LT load test funding`. Tell QA the result. QA runs 1-user checks before the full seed.

**Full seed (only after QA says go; about 2 hours; keep the window open):**
```
python seed/seed_all.py --plan seed/plan.loadenv.json --check-plan
python seed/seed_all.py --plan seed/plan.loadenv.json --preflight
python seed/seed_all.py --plan seed/plan.loadenv.json --yes --only users,runs
python seed/seed_all.py --plan seed/plan.loadenv.json --verify
python seed/seed_all.py --plan seed/plan.loadenv.json --yes --only big            # longest part
python seed/seed_all.py --plan seed/plan.loadenv.json --verify
python seed/seed_all.py --plan seed/plan.loadenv.json --yes --only lock,bank,files
python seed/seed_all.py --plan seed/plan.loadenv.json --verify
```
Every `--verify` must end with exit code 0.

## 5. What to send back to QA (private channel, not email or chat in clear)
- The files the seed writes: `data/runs.local.json`, `data/timecards.local.json`, `data/lockruns.local.json`, `data/bigprojects.local.json`, `data/bankruns.local.json` (locked runs for banking), and `seed/manifest.loadenv.json` and `seed/manifest.bank.loadenv.json` (the logs of what exists; also needed for clean-up).
- The list of load users (`qa-loadtest-4` to `-13` and `qa-loadtest-approver`) and the load password.
- The frontend address and API address, and the confirmation that the test PC may reach them without a firewall or rate limit in the way.
- The `--verify` output of each step.

## 6. Answers QA still needs from ops (see DEV-NOTE-load-environment-request.md)
Production build or dev mode, reports-worker slots and `hot_cost_sweep`, monitoring windows, how to delete runs and invoices (each lock-invoice pass leaves one Voided run and one draft invoice), whether the load database may be reset, and the API calls for banking "Build file".

## 7. If something goes wrong
- Do not delete by hand and do not run the clean-up script before talking to QA: `seed/cleanup_a.py --env loadenv --dry-run` removes `LT-` projects and clients and inactivates the users; deleting workers and runs is untested.
- A user who has signed in cannot be deleted without crashing the API: users are only inactivated.
- A wrong password five times locks an account for 60 minutes.
