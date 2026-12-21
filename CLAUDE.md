# PayDay load test: read this first

You are helping a QA engineer (the user) run and tune the PayDay load test. This file is the hand-over. You have no memory of earlier work, so
rely on this file, `README.md` (how every flow, profile and script works) and `LOAD-TEST-PLAN-v2.md` (the agreed numbers). If they disagree, the newest dated entry in README wins; tell the user about the clash.

Files in this folder you should know about:
- `SETUP-NEW-DEVICE.md` = checklist for a computer that has never run this test (software to install, what to copy, network checks, date-bound data, caveats). **If this is a new computer, do that file first.**
- `MAIN-PC-START-FOR-LAN.md` = what the user must start on the main PC so this computer can reach the app (you cannot do it from here).
- `report.py` = builds `LOAD-TEST-REPORT.html` from result folders (see section 5, 21 Dec update). `run.ps1` calls it at the end of every run.
- `README.md` = every flow, profile, script and past result. `LOAD-TEST-PLAN-v2.md` = the agreed numbers.
- `RUN-DAY-CHECKLIST.md` = ordered steps for the first run on a real environment. `tests/README.md` = mock tests for seed and flows (run them after changing either). `DEV-NOTE-*.md` = notes for dev/ops (the user sends them). `seed/seed_all.py` = the seed entry point (plans in `seed/plan.*.example.json`).

## 1. Goal
Show, with numbers, that PayDay (payroll app, FastAPI backend + React frontend + Celery workers) holds the client's real usage and some growth:
1. **S1 normal:** 5 users at the same time (client has 5 logins, 9-17 PT).
2. **S2 headroom:** 10 users (client asked for more users). S3 = 15 users is an optional stress, not pass/fail.
3. **Keeps working:** 8 h soak at 5 users, 4 h at 10 users.
4. **Big projects:** the client's biggest project is 175 workers / 400+ paychecks in one run; we test 175, 250, 300 workers on one project (B1-B3) and runs of 450 / 600 / 800 paychecks (R1-R3).
5. Output for the dev team: numbers per step, which screens/steps are slow, any app defect found, and a server-size conclusion (dev records CPU/memory/DB; we record test results).

Client numbers behind this: ~150 active clients, 751+ new projects/year, ~500 workers paid per period, average 25 / max 175 workers per project,
1 payroll run per day, 1 direct-deposit file per day, peak mix 3 users calculating/entering timecards + 2 viewing reports.

## 2. Decisions already made (do not re-open without asking the user)
- k6 **browser mode**: every virtual user drives real Chrome through the screens. The load test itself is **screen-only** (no API calls inside flows).
  Seeding test data uses the API (`seed/*.py`); that was agreed.
- 5 users, then 10. Mix per size lives in `config/mix.js` (`MIXES[5]` = 2 calc / 1 entry / 1 reports / 1 browse; `MIXES[10]` = 3 / 3 / 2 / 2). Pick with `-e MIX=5|10`.
- **Year-of-data seed is SKIPPED.** The big-project test stays in scope.
- **MEASURE-ONLY IS THE DEFAULT (decided by the user 21 Dec 2026).** `run.ps1` records every step time and does not judge pass/fail; the deliverable is the measured numbers + `LOAD-TEST-REPORT.html`, analysed and sent to dev/ops. Pass/fail is opt-in: `.\run.ps1 ... -Judge` (exit code 99 on a breach). Reason: the client gave no target times; the old limits came only from our own 1-user baseline. `config/thresholds.js` was NOT changed and stays as the REFERENCE; new limits are re-derived from measured numbers on the target environment, with the user's OK.
- Old pass/fail rule (now only with `-Judge`): limit per flow = 1-user baseline (slowest of 3 runs) x 3, floor 2 s (`baseline.py`, results in `data/baseline.local.json`).
  Errors must be under 1 %. Calculate time for big run (proposal, not agreed): B1 and R1 within 10 min.
- `lock-invoice` is never part of the mix (each pass leaves a Voided run + a draft invoice that cannot be deleted). Separate runs only, about 5 passes per step.
- Banking "Build file" is not in any flow yet (needs a locked run + Issue payments + Settle now + second-role approval).
- TEST (the shared environment) is **blocked** in `config/environments.js` until dev/ops approve. Never load test it, never unblock it yourself.

## 3. Where things run (important: this folder may be on a second computer)
- The app (frontend :8080, backend :8000, Celery workers, Postgres, Redis) runs on the user's **main PC** ("LOCAL_03" data, project tag **LT-**).
  Its LAN IP was `10.195.117.34` on 19 Dec 2026 and can change: ask the user for the current address, or let them run `ipconfig`.
- This folder holds the **robot side** only: k6 + Chrome (+ Python `requests` for seed scripts). k6 must reach the app over the network.
- Hard-coded `localhost` that must point to the main PC when the robots run elsewhere:
  - `config/environments.js` -> `local03.baseUrl` is `http://localhost:8080`. On the second computer's copy, change that address to `http://<main-PC-IP>:8080` and KEEP the name `local03` (the data files are labelled `local03`; a new name would fail the precheck). Never edit the main PC's copy.
  - `seed/seed_a.py` -> `APIS = {"local03": "http://localhost:8000/api/v1"}` (the other seed scripts reuse it). It is merged with `seed/envs.local.json` (git-ignored): put the main PC's backend address there instead of editing the script.
- The main PC must be started with the app reachable on the LAN (backend `--host 0.0.0.0`, frontend `npm run dev -- --host`, `VITE_API_BASE_URL` = main PC IP:8000, backend `CORS_ORIGINS` containing `http://<IP>:8080`, firewall open for 8000/8080). If the login screen loads but data/login fails, suspect CORS or a wrong API URL first.
- The data (users, projects, workers, timecards, runs, the 175-worker project) lives in the database on the main PC, not in this folder. This folder only holds the ids/paths in `data/*.local.json`. A second computer cannot rebuild it unless the app is reachable.
- Machine limit seen on the main PC (i5, 8 GB, app running on it too): 7 Chrome users crashed. That is why the robots move to a bigger machine. Run `.\precheck.ps1 -Vus 5` before every run (read-only: tools, app answers, logins, data files, free RAM).

## 4. Data and logins
- Logins: `data/users-10.local.json` (load users qa-loadtest-4..13, run with `-UsersFile users-10.local.json`) and `data/approver.local.json` (qa-loadtest-approver, banking approve). Passwords are in those files. Do not print them in chat, do not copy them into any other file, do not commit.
- One login per virtual user. Never more virtual users than accounts.
- **Login limit:** 5 logins per minute per account. Wait 1+ minute between reruns with the same logins.
- **Never type a wrong password:** 5 wrong passwords lock the account for 60 minutes.
- Each user has its own project (LT-Proj-0001..10), 5 workers, 1 unlocked payroll run (pay date 30 Dec 2026): `data/runs.local.json`, `data/timecards.local.json`.
  qa-loadtest-1..3 (hand-made) do NOT work; ignore them.
- Big projects: `LT-Big-0010` (probe) and `LT-Big-0175` (175 workers, calculated once in 150 s). Run paths in `data/bigprojects.local.json`; the `big-run` and `r-step` flows read them. 250, 300 and the R pool: `python seed/seed_all.py --plan seed/plan.bigsteps.example.json --check-plan` first, then `--preflight`, then `--yes` only with the user's OK (about 4.6 s per worker, 175 took 16 min).
- Seed scripts keep their log in `seed/manifest.<env>.json`. `seed/cleanup_a.py` deletes LT- projects/clients and **inactivates** users (deleting a user who has logged in crashes the API). Cleanup of workers/runs is untested.

## 5. Status at 21 Dec 2026 (20 Dec block below, then the 21 Dec update)
**Update 21 Dec 2026 (clone `load-test-remote` made today; the original `..\load-test` was NOT changed):**
- `run.ps1`: measure-only default (`--no-thresholds` unless `-Judge`); every sample saved always (`samples.json`, or `series.json.gz` for `-Profile soak`); `-NoThresholds` / `-Samples` kept as no-ops for `baseline.ps1`; at the end it runs `python report.py <run folder>` (`-NoReport` skips). k6's own `report.html` is still written too.
- `report.py` (new, read-only on app and results): offline HTML `LOAD-TEST-REPORT.html` = runs table, top-10 slowest steps, run comparison (1 vs 5 vs 10 users), per step n/min/median/p95/max + OK share + failed tries, hourly medians for runs over 1.5 h, old limits as a reference column only, notes box for dev/ops findings and server CPU/memory/DB (typed by hand; the test cannot measure those). Whole session: `python report.py --all` (writes `results\LOAD-TEST-REPORT.html`).
- Step-timer check of all flows done. Fixes: (1) every step time now carries tag `ok` = true/false, so a timeout or error page no longer inflates the times: the report uses successful tries only and lists failed tries in their own column (flows touched: lib/measure.js, payroll-calc, banking, big-run, lock-invoice, r-step, reports, search, timecard-copy, timecard-entry); (2) timecard-entry clock now stops when the save is seen, BEFORE its fixed 3 s pause, so it reads about 3 s lower than the 19 Dec baseline (older results and `baseline.local.json` include the 3 s).
- Verified only by: JS syntax check of every flow file, and `report.py` on old LOCAL_03 check results + a synthetic file with an `ok:false` sample. **NOT run with k6 against a real app after these edits.** Next safe step: one 1-user `.\run.ps1 -Profile check -Flow read-only` and open the report (needs the user's go-ahead for which PC/env).
- Known gaps in step timing, NOT built: `big-run` has no timers for invoice PDF, payroll register / journal reports, check print, direct-deposit file build (the plan section 5 wants them per B/R step); `r-step` done-time is checked in rounds of page loads (a few seconds of granularity); `admin-browse` pages have no baseline (placeholder 5 s limits, only matter with `-Judge`).
- Open decisions for the user: B1/R1 calculate time and report ok-rate limit (proposals only; matter once `-Judge` is used); when to re-derive limits from measured numbers; whether `report.py` should also read server monitor numbers from dev/ops.
- Conversation summary of the decision path: user asked whether the setup has expected times or just measures -> answer: limits were derived from our own baseline (no client target) -> user asked for a measure-and-analyse setup with an HTML report -> chose measure-only as the default for every run -> asked for the flow step-timer check (done above).

## Status at 20 Dec 2026 (still valid unless the 21 Dec update says otherwise)
Done:
- All flows built and checked with 1 user: read-only, search, payroll-calc, timecard-copy, timecard-entry, reports, banking (read-only), lock-invoice. New: `big-run` (B-steps, `-BigWorkers`, `-BigLock`) and `r-step` (R-steps, `-RRuns`, `-RSync`, summary `rstep.py`). `-Flow mixed` works; mix 5 and 10 verified with `k6 inspect`.
- 1-user baseline done (19 Dec) and real thresholds applied; 5-user mixed runs done 19-20 Dec on LOCAL_03 (only the report limits were crossed, while `maintenance.hot_cost_sweep` blocked the reports worker; see README).
- Seed on LOCAL_03: part A (users, LT- client + projects), A2 (10 projects with workers/timecards/runs), B (175 workers). Verified by API and by the user's screen check.
- Seed orchestrator built: `seed/seed_all.py` (plan-driven, resumable, `--check-plan`, `--dry-run`, `--preflight`, `--verify`, refuses to write without `--yes`). Example plans: `seed/plan.example.json`, `seed/plan.canary.example.json`, `seed/plan.bigsteps.example.json` (B1-B3 + R pool of 32 projects x 25 workers). Extra seeds: `seed_lock.py`, `capture_template.py`, `probe_duplicate_day.py`.
- R-step decision: the client's 400+ paychecks are spread over DIFFERENT projects, so R-steps = many runs calculated at once (R1 = 18, R2 = 24, R3 = 32 runs of 25 workers; the 25 is our division).
- Tests kept in `tests/` (mock only: seed 26 checks, flows 18 checks; see `tests/README.md`). Code review done, findings fixed. Silent-pass audit done: a flow that cannot open its page now records a failed sample (k6 treats a rate over zero samples as passed).
- `RUN-DAY-CHECKLIST.md` = ordered steps for the first run on a real environment, with STOP-AND-ASK points. Dev notes written, NOT sent (the user sends): `DEV-NOTE-hot-cost-sweep.md`, `DEV-NOTE-load-environment-request.md`.
- The lock week for lock-invoice is empty on screen (user checked).
Not done:
- **Nothing from the new seed, `big-run` or `r-step` has run against a real app** (all checked on mocks only). This PC is the robot PC; the main PC was unreachable on 20 Dec.
- 250 / 300-worker projects and the R pool (32 x 25) are not seeded (about 2 h). Run the canary plan first, then `seed_all.py --verify`.
- Banking "Build file" seed and flow (see `BANKING-BUILD-FILE-PLAN.md`; needs main PC `/openapi.json`, bank setup, two logins).
- 10-user run, soaks (8 h / 4 h), 15-user stress.
- Decisions for the user: report ok-rate limit, B1/R1 calculate limit (10 min is only a proposal), `payroll-calc` "Queued never seen" pattern kept on purpose (its baseline was built on it).
- After every payroll-calc run read `payroll_calc_ms` min in `summary.json`: under 1,000 ms = suspected false OK.
- Dev answers still open: load environment + monitoring, login limit on that environment, how to delete runs/invoices.
- Git: commits are local only (not pushed); `config/environments.js` is deliberately left uncommitted (this PC's address for `local03`). Check the GitHub repo is private before any push.

Known app behaviour seen during checks (report as app findings, do not hide):
- `maintenance.hot_cost_sweep` (every 15 min, 3-5 min) blocks the reports worker (`--pool=solo`), so reports sit Queued. Dev note drafted in `DEV-NOTE-hot-cost-sweep.md`.
- The first calculation of a NEW run takes much longer than a re-calculate (91 s vs 9 s in one case). Calculate time varies a lot between passes.
- Reports (margin, outstanding checks) stayed **Queued** for 2+ minutes while other users were active (11 Dec, 2 of 3 mixed runs).
- The "saved" toast in timecard entry shows only a few seconds; the flow also accepts "day total turned non-zero".

## 6. When a run does not go as expected
1. **Look first, change nothing.** Open `results/<run>/LOAD-TEST-REPORT.html` first, then `summary.json` and k6's `report.html`, the failed-login screenshots saved in the run folder, and the k6 output. Compare with `config/thresholds.js` and `data/baseline.local.json`.
2. Decide and tell the user plainly which one it is:
   - **Test setup problem** (wrong data, shared worker/run between two users, login limit hit, Chrome crash from low RAM, stale seed data, wrong URL): fix it in this folder (flows, mix, profiles, seed, data files), explain what you changed and why, re-run the smallest case that proves it.
   - **Robot machine too weak** (RAM/CPU full, Chrome exits with status 1, logins hang on "Signing in..."): that is not an app result. Lower users, raise `STAGGER` (seconds between user starts, default 10; try 40), or tell the user the machine is the limit.
   - **App is slow or wrong** (slow calculate, Queued reports, wrong totals, errors under normal load): this is the result we want to catch. Do not tune the test until it passes. Describe it with numbers and the screen where it happened and give it to the user.
3. **Never loosen a threshold, drop a flow, or cut users to turn a failing run green.** Threshold changes need the user's OK and a stated reason (for example a new 1-user baseline).
4. Run new or changed flows with 1 user first (3 times), then the full mix. Use `-Profile check` for a single pass.
5. Reruns after a change: exit code 99 means a threshold was crossed, but only runs started with `-Judge` can do that (measure-only is the default since 21 Dec). In a measure-only run read the report; a step that always fails shows as 'failed tries' / low OK share.

## 7. What you may change and what you must ask first
Change freely (inside this folder): flows, `config/mix.js`, `config/profiles.js`, `lib/`, `main.js`, scripts, `config/environments.js` (add a LAN entry only), README notes.
Ask the user first:
- anything that changes `config/thresholds.js`, the pass/fail rules, or the measure-only default,
- creating or deleting data in the app (seed or cleanup scripts, new users/projects/runs), or running `lock-invoice` / banking (they use up runs and leave records),
- unblocking TEST or pointing the test at any environment other than the main PC's LOCAL_03 data,
- starting long runs (soak 4-8 h) or runs with more than 5 users,
- anything on the main PC itself (start/stop of its app or workers).
Never write into the QA Google Sheets / defect tracker from here. Results go in `results/` and in this folder's README; the user decides what is logged elsewhere.

## 8. How to work with the user
- They are learning the app and the load-test method: explain in plain words, step by step, no rushing, one change at a time.
- **No assumptions.** If a number, URL, account, or environment is not in these files, ask. Do not fill gaps with guesses and do not record guesses as facts.
- Report faithfully: failed runs are reported with their numbers, skipped steps are said to be skipped.
- Keep token use low: targeted reads (grep a file, read the part you need), no full-folder dumps, no sub-agents.
- Run k6 headless; do not open extra browsers for checking.
- Keep this folder clean: no temp files here except real results in `results/`.
- Before ending a session, add a dated "status" entry (what ran, what the numbers were, what is next) to the end of `README.md`, so the next session (on either computer) continues from facts.

## 9. Things that are easy to get wrong on a second computer
- **Software:** k6 (v2.4.0+), Google Chrome, PowerShell, Python 3 + `requests`. The other computer may have none of them: check with `k6 version`, `python --version`, and look for Chrome before anything else. Install steps are in `SETUP-NEW-DEVICE.md` section 1. Ask the user before installing anything.
- **The scripts are Windows PowerShell** (`run.ps1`, `precheck.ps1`, `baseline.ps1`). Ask the user which operating system this is. Execution policy may block them (use `powershell -ExecutionPolicy Bypass -File ...`).
- **`setup\*.py` only work on the main PC** (they need the Playwright automation folder and the admin `.env` there). Do not try to run or fix them here; they already did their job.
- **`data\*.local.json` target field:** the files are labelled `local03`; `precheck.ps1` fails if you run another target name. That is why the address of `local03` is changed instead of adding a new target. Do not edit the data files silently.
- **Dates:** runs have pay date 30 Dec 2026, timecard weeks are 20/27 Dec 2026 and 3-9 Jan 2027, the reports flow uses the current month. Check the date before trusting old data.
- **Precheck always WARNs about `node`** here because Claude Code runs on node. Ignore that one warning.
- **The main PC is the server.** Its CPU/RAM/DB are what is being loaded, its Celery windows (payroll worker, reports worker, beat) must be running, and it runs in development mode (Vite dev server, uvicorn `--reload`, one process). Say this in every result note; ask the user whether the long soaks should use a production build.
- **You cannot see the main PC** (its screens, logs, task manager). When you need server evidence, ask the user to read or paste it.
- **Never run `baseline.ps1` or `-Flow lock-invoice` without asking:** they create Voided runs and draft invoices that cannot be deleted.

## 10. First things to do on a new computer
Follow `SETUP-NEW-DEVICE.md` sections 0, 1, 3, 4, then 9, one step at a time, telling the user the result of each step before going on:
1. Ask the questions in section 0 (operating system, RAM, network, main PC IP).
2. Check/install k6, Chrome, Python + `requests`; check `data\` is complete.
3. Network check to the main PC, one manual sign-in in Chrome, change the `local03` address in `config/environments.js` to the main PC's IP (keep the name).
4. `.\precheck.ps1 -Vus 5`, then a 1-user `read-only` check, then the 1-user mixed dry run, then (with the user's OK) the 1-user baseline, then the 5-user run.
