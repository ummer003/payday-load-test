# Run-day checklist: first load test on the real (approved) environment

> **21 Dec 2026: `run.ps1` is MEASURE-ONLY by default** (no pass/fail, exit code 99 only with `-Judge`); `-Samples` is now always on; every run writes `LOAD-TEST-REPORT.html` in its folder. Where a step below says a run must pass its limits, read the report instead, or add `-Judge`. See CLAUDE.md section 5.


Order matters. Stop at the first problem and tell the user in plain words before going on. `<env>` = the name of the environment, the same
everywhere: `config/environments.js` key, `TARGET`, the plan's `env`, `seed/envs.local.json`. **STOP-AND-ASK** marks steps that create data,
use up runs, or need a decision (CLAUDE.md section 7). The user flips `allowed: true`, Claude never does.

## 0. Before the day (needs dev / ops: see DEV-NOTE-load-environment-request.md)
- [ ] Approval to load the environment; frontend + API addresses; this PC may reach them (no WAF / rate limit in the way).
- [ ] Admin login that may create users / clients / projects / workers; the load password for the test users.
- [ ] Login limit per account known (we assume 5 a minute); monitoring (CPU, memory, DB) and a time window agreed; someone to ask if a run goes wrong.
- [ ] Answers on: production build vs dev mode, reports worker slots / `hot_cost_sweep`, how to delete runs and invoices, API docs on or off.
- [ ] One engagement built BY HAND on the screen there (California, Los Angeles, hourly $30, non-union, weekly, daily OT, hired 1 Nov, filing status "Single or Married Filing Separately"). Its id is needed in step 3.
- [ ] Exactly one active payroll-company employer whose name starts with "PayDay", with employer-of-record dates covering the pay periods.
- [ ] The dates in the plan are still right (pay periods in the future, copy week = period start + 7 days, entry week, lock week EMPTY on the screen). Today's date checked.

## 1. This PC (robot) is ready
- [ ] `k6 version` (2.4.0+), Chrome, `python --version`, `python -m pip show requests`. Free RAM: 5 users about 6 GB, 10 users about 9.5 GB (`precheck` says).
- [ ] `python tests/test_seed_mock.py` and `python tests/test_flows_mock_web.py` pass (code is as last tested).
- [ ] Nothing else heavy running; the user's own Chrome closed during runs.

## 2. Point this PC at the environment (config only, nothing created)
- [ ] `config/environments.js`: add `<env>: { name, baseUrl: <frontend address>, allowed: false }`; the USER sets `allowed: true` after approval.
- [ ] `seed/envs.local.json`: `{"envs": {"<env>": {"api": "<API address>/api/v1"}}}` (never committed).
- [ ] `data/users.local.json`: admin login FIRST in the list (used by the seed and by the admin flows). Load password: set `$env:LT_LOAD_PASSWORD` for the seed session (do not write it into a file or chat).
- [ ] Network check: frontend answers; one manual sign-in in Chrome works; login screen loads AND login works (if data does not load: CORS or wrong API address first).

## 3. Engagement template and preflight (read-only)
- [ ] `python seed/capture_template.py --env <env> --engagement-id <id> --dry-run`: read the printed location and filing status, they must be the ones you built; then without `--dry-run`. (The GET address is untested: if it fails, save that engagement's JSON and use `--from-file`.)
- [ ] Copy `seed/plan.canary.example.json` to `seed/plan.<env>.json`; set `env` and the dates.
- [ ] `python seed/seed_all.py --plan seed/plan.<env>.json --check-plan`, then `--preflight`. **Every FAIL must be fixed or understood before going on.** SKIPs are expected (template ids, passwords, lock week).

## 4. Canary seed: STOP-AND-ASK (creates 1 user + approver, 1 client, 1 project, 2 workers, one 5-worker project, 1 lock week)
- [ ] User says yes. `python seed/seed_all.py --plan seed/plan.<env>.json --dry-run`, then `--yes`, then `--verify` (exit 0).
- [ ] Make `data/users-10.local.json` for this environment: the seeded load users (`qa-loadtest-4@yopmail.com` ...) with the load password, and `data/approver.local.json` for `qa-loadtest-approver`. The seed does not write them. Never print passwords.
- [ ] On the screen, signed in as `qa-loadtest-4`: sees `LT-Proj-0001`, its 2 workers, their timecards, its run; the 5-worker big project is open to the same roles.
- [ ] **Duplicate-day probe, STOP-AND-ASK** (posts ONE timecard day a second time, on the 1-worker canary, at most one extra row): `python seed/probe_duplicate_day.py --plan seed/plan.<env>.json` (dry run), then with `--yes`. It prints the app's answer and what to look at on the screen. Write the result in README: refused (error code) / merged / stored twice. Why: a seed stopped at the wrong moment can repeat a day on resume; if the app stores it twice, hours are silently doubled. Whatever the answer: never stop a long seed with Ctrl+C, and always run `--verify` after a stopped seed. Not run before the full seed unless this is answered.
- [ ] Sample engagement terms check passes in `--verify` (if the API description offers it); otherwise look at one engagement on the screen: same location, rate, filing status as the hand-built one.
- [ ] `.\precheck.ps1 -Target <env> -Vus 1 -UsersFile users-10.local.json -Flow read-only`, then `.\run.ps1 -Profile check -Flow read-only -Target <env> -UsersFile users-10.local.json`, then `payroll-calc`, `timecard-entry`, `reports`, one at a time (1 user, `-Profile check`). New or changed flows: 3 times.

## 5. Full seed: STOP-AND-ASK (about 1,575 workers, 2 h on the dev PC timing)
- [ ] Plan from `plan.example.json` / `plan.bigsteps.example.json` (users 10 + approver, 20 projects, 10 per-user projects, big 175 / 250 / 300, pool 32 x 25 workers, lock 10 x 1). Change sizes only on the user's say-so.
- [ ] In steps, `--only users,runs` then `--verify`; `--only big` (long; keep the window open, it resumes if stopped) then `--verify`; `--only lock,files` then `--verify`. Every `--verify` exit 0.
- [ ] Count check on the screen for 2 users (projects, workers, timecards, run), like on 19 Dec.

## 6. 1-user baseline and limits: STOP-AND-ASK (`baseline.ps1` leaves Voided runs and draft invoices that cannot be deleted)
- [ ] `.\baseline.ps1 -Target <env>` (about 40 min, 3 passes per flow, lock-invoice 2). Then `python baseline.py <list file> <env>`.
- [ ] Limits in `config/thresholds.js` = slowest of 3 x 3, floor 2 s, p95. **Changing thresholds needs the user's OK** and a stated reason. Never loosen a limit to make a run pass.
- [ ] Decide with the user: ok-rate limit for reports; B1 / R1 time limit ("10 min" is only a proposal).

## 7. The runs (each: `precheck`, user's Chrome closed, 1+ minute since the last run on the same logins, note the time for dev's monitoring)
| Step | Command (PowerShell) | Ask first? |
|---|---|---|
| S1 normal, 5 users, about 25 min | `$env:STAGGER="40"; .\run.ps1 -Profile load -Flow mixed -Vus 5 -Target <env> -UsersFile users-10.local.json -Samples` | no (5 users) |
| S2 headroom, 10 users | `$env:MIX="10"; $env:STAGGER="40"; .\run.ps1 -Profile load -Flow mixed -Vus 10 ...` (needs about 9.5 GB free RAM) | YES (more than 5 users) |
| S3 stress, 15 users (optional, not pass/fail) | `.\run.ps1 -Profile stress -Flow mixed -Vus 15 ...` (set `$env:MIX="10"` for the mix) | YES |
| B1 / B2 / B3 big project | `.\run.ps1 -Profile check -Flow big-run -BigWorkers 175` (250, 300); 3 passes; first pass = `first`, later = `re` | no for calculate; **YES for `-BigLock`** (about 5 passes per step) |
| R1 / R2 / R3 many runs | `.\run.ps1 -Profile check -Flow r-step -Vus 3 -RRuns 18 -UsersFile users-10.local.json -Samples` (24, 32); then `python rstep.py results\<folder>` | YES for the first one (calculates 18-32 runs at once) |
| Soak 8 h at 5 users / 4 h at 10 users | `.\run.ps1 -Profile soak -Duration 8h -Flow mixed -Vus 5 ... -Series`, then `python hourly.py results\<folder>` | YES (long run) |
| lock-invoice alone | `-Flow lock-invoice` (separate runs, never in a mix) | YES (leaves Voided run + draft invoice per pass) |
| Banking "Build file" | not built yet (see BANKING-BUILD-FILE-PLAN.md) | - |
- Exit code 99 = a limit was crossed (the test ran). Read `summary.json` and `report.html` first. Decide and say which it is: test setup problem, robot machine too weak, or app slow / wrong (that is the result we want; do not tune the test until it passes).

## 8. After each run
- [ ] **Calculate minimum (every run with `payroll-calc`):** the flow can count a run as calculated at once if it never saw Queued / Calculating (its baseline was built on that pattern). Look at the smallest calculate time: `python -c "import json;print(json.load(open(r'results\<folder>\summary.json'))['metrics']['payroll_calc_ms']['min'])"` (milliseconds). On LOCAL_03 the smallest ever was 3,214 ms. **Under 1,000 ms = suspected false OK**: do not trust the calculate numbers of that run, tell the user, and ask about adding the "not confirmed" handling (as in `r-step` / `big-run`) with a new baseline.
- [ ] Result note: numbers per step, slow screens, app defects, and the caveats of that environment (dev or production mode, worker slots, data size). Ask the user to read or paste server evidence (CPU / memory / DB, worker logs): the robot PC cannot see the server.
- [ ] Dated entry at the end of `README.md`. Nothing is written to the QA sheets or defect tracker from here.
- [ ] Clean-up only after dev says how: `python seed/cleanup_a.py --env <env> --dry-run` removes `LT-` projects and clients and inactivates the load users; deleting workers and runs is untested.
