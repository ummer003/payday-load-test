# PayDay load test (k6)

k6 **browser mode**: every virtual user drives a real Chrome through the screens, so the load test stays screen-only (no API calls).
The setup is ready; a real load test is run only when needed and after the dev items below are settled.

## One-time setup (done 10 Dec 2026)
- k6 installed: `winget install k6 --source winget` (check: `k6 version`, v2.4.0). Update: `winget upgrade k6`.
- Chrome must be installed. If k6 cannot find it: `setx K6_BROWSER_EXECUTABLE_PATH "C:\Program Files\Google\Chrome\Application\chrome.exe"`.
- Logins: `data/users.local.json` (not in git). Copy `data/users.example.json` and fill it in. Ideally one login per virtual user.

## Run
```powershell
cd D:\Payday_QA\08_Automation\load-test
.\precheck.ps1 -Vus 5                # READ-ONLY ready check before any run (tools, app answers, logins, data files, free RAM, other processes)
.\run.ps1 -Profile check              # 1 user, 1 pass: proves the setup works (not a load test)
.\run.ps1 -Profile smoke              # 2 users, 2 min
.\run.ps1 -Profile load -Vus 15       # normal load
.\run.ps1 -Profile stress -Vus 40     # ramps up to 40 users in 4 steps
.\run.ps1 -Profile spike -Vus 20
.\run.ps1 -Profile soak -Vus 10 -Duration 4h
```
- `-Flow read-only` (default) opens the main list screens; `-Flow payroll-calc` re-calculates payroll runs, e.g. `.\run.ps1 -Profile check -Flow payroll-calc -Vus 2`.
- `-Flow search` types into the search box of Clients, Projects and Employees (a word taken from the first row, then a word that matches nothing). Read-only. Time = from typing until the rows show the result (about 0.3 s with 1 user on LOCAL_03).
- `-Flow reports` runs 5 reports from the Reports catalogue one after another (Employer tax + workers' comp margin, General-ledger payroll journal, Invoice register, Check and direct-deposit register, Outstanding checks), each with a date range of day 1-10 of the current month (output PDF), and times each until "Report is ready". Every run is stored in the Recent Runs panel and expires by itself after 30 days, so no cleanup step; a pass creates 5 runs. `REPORT_LIMIT_S=<s>` env shortens the 120 s wait (debug).
- `-Flow banking` opens the Banking screens, READ-ONLY: Today, Direct deposits (+ Bank files, Held payments, Reversals), Checks, Reconcile, Manage > Approvals. **"Build file" is NOT in it yet**: it is greyed out on LOCAL_03 ("0 entries ready"). A file can only be built from payments released by a LOCKED run + "Issue payments" + "Settle now", for a funded client with a sender profile, then approved by a second role (steps: `pw/tests/recheck_old/test_zz_l03_bank_phaseC_1208.py`). That chain uses up locked runs, so it waits for the Lock Run + Invoice decision.
- `-Flow lock-invoice` runs one full cycle on a project's pay period with a FRESH run every pass: finds the project's Draft run for the period (or creates one through Payroll > Create Payroll Run) > Calculate > Lock Run > Generate Invoice (draft, never issued) > **Void Run**. The void is what makes the next pass possible. **Each pass leaves 1 Voided run + 1 draft invoice that cannot be deleted.** One project + period per virtual user, listed in `data/lockruns.local.json` (needs timecards in that period). Metrics `lockinv_step_ms{step}`, `lockinv_step_ok{step}`, `lockinv_cycle_ok`.
- `-Flow timecard-entry` types 2 working days (MON, TUE: time in 09:00 AM, time out 05:30 PM, picked from the time list under each field, then the save icon) into a week with no entries, times each day until "Timecard entries saved successfully", then deletes the saved days again (self-cleaning; repeats the delete until nothing is left, then checks). Week = `entry_week_start` in `data/timecards.local.json` (3 Jan 2027 for all 3 workers; different from the copy flow's week). Refuses to enter if the week already has filled days; `CLEANUP_FIRST=1` only deletes leftovers of a stopped pass. Metrics `timecard_entry_ms{day}`, `timecard_entry_ok`, `timecard_entry_cleanup_ok`. No meal breaks, no overtime/night hours yet.
- **`-Flow mixed`** runs ALL flows at the same time, users split by the weights in `config/mix.js` (placeholders: 8 payroll-calc, 3 timecard-copy, 3 timecard-entry, 2 read-only, 1 search, 1 reports, 2 banking, lock-invoice 0 = off, total 20). `-Vus N` sets the TOTAL users (weights are rescaled, largest-remainder rounding); without `-Vus` it is 20. `-Profile check -Flow mixed` = every flow once with 1 user each (dry run). Each user is its own k6 scenario (k6 numbers its users in an unpredictable order, so the flow, login number and run/worker number are passed as scenario env), and users START ONE AFTER THE OTHER: `STAGGER` seconds apart (default 10; `$env:STAGGER="40"` before the run). The ramp-up of load/stress/spike/soak is made with these start times.
  - Login number = user number in the whole test (one account each); run / worker / period number = number within the flow. In a mixed run the timecard-entry users take the workers AFTER the timecard-copy users, so no worker's page is used by two users.
  - **Machine limit:** this PC (i5-10210U, 4 cores, 7.8 GB RAM, ~1.6 GB free, and LOCAL_03 runs on it too) cannot run many Chrome windows. 7 users starting 10 s apart: 4 of 7 logins hung on "Signing in..." and Chrome processes crashed; with 40 s apart all 7 logged in but Chrome crashes still showed. A real 20-40 user run needs a stronger machine (or several machines) and a server that is not on the same PC, otherwise the test measures this PC.
- **Login once per user:** each virtual user logs in once, then repeats its flow in a loop until the test time ends (profile `check` and flow `login-only` do a single pass). Needed because the server allows only 5 logins/minute per account. If there are fewer logins than users, the run prints a warning.
- `-Flow timecard-copy` opens a worker's timecard page (All Timecards tab), goes to an EMPTY week, clicks **Copy Previous Timecard**, times it, then deletes the copied days again (self-cleaning), e.g. `.\run.ps1 -Profile check -Flow timecard-copy`. One worker per virtual user (3 workers: C, F, E), so at most 3 users.
- `-Target local03` is the default. TEST is blocked in `config/environments.js` until dev/ops approve.
- Each run saves `results/<time>-<profile>-<target>/report.html` (graphs) and `summary.json`.
- Exit code 99 = a time limit in `config/thresholds.js` was crossed (the test itself still ran).

## Files
| File | What it holds |
|---|---|
| `main.js` | Starts each virtual user: login, then the flow |
| `config/environments.js` | Where tests may run |
| `config/profiles.js` | Test types and user counts (placeholders) |
| `config/thresholds.js` | Pass/fail time limits (placeholders: 5 s per page) |
| `lib/auth.js` | Login steps (same as D:/Payday/smoke-test) |
| `lib/measure.js` | Times each page; marks it failed on /login, /403 or error text |
| `flows/read-only.js` | Opens Dashboard, Clients, Projects, Employees, Timecards, Payroll, Reports |
| `flows/payroll-calc.js` | Opens the user's own UNLOCKED run, clicks Calculate / Re-Calculate, waits until Calculated again (reloads every 30 s if stuck on Queued, as the automation does). Never locks or invoices |
| `config/mix.js` | WHO DOES WHAT in a mixed run: weights per flow (placeholders), default total 20, split function. Change the numbers here when the client answers |
| `flows/timecard-entry.js` | Hand entry of 2 days + save + delete again. Re-uses week navigation and the delete step of `timecard-copy.js` |
| `flows/lock-invoice.js` | Create-or-find Draft run > Calculate > Lock > Generate Invoice > Void (fresh run every pass). Includes a calendar date picker for the Create Run dialog |
| `data/lockruns.local.json` | One project + pay period per virtual user for lock-invoice (today 1: QA LFresh 911, 27 Dec 2026 - 2 Jan 2027). More users need more projects/periods with timecards; setup script to be extended |
| `flows/banking.js` | Read-only walk through the 7 Banking screens; metrics `banking_tab_ms{tab}`, `banking_tab_ok{tab}`. No Build file / Settle / Approve |
| `flows/reports.js` | Runs 5 reports from /reports (dates picked through the calendar, Run Report, waits for "Report is ready"). Metrics `report_ms{report}`, `report_ok{report}`. Edit the `REPORTS` list at the top to change which reports run |
| `flows/search.js` | Search box on Clients / Projects / Employees; metrics `search_ms{page,kind}`, `search_ok`. Polls the rows (the app never goes "network idle") |
| `flows/timecard-copy.js` | Copy Previous Timecard on an empty week, then deletes the copied days (hover each row icon, "Delete Saved row", confirm). Metrics `timecard_copy_ms`, `timecard_copy_ok`, `timecard_cleanup_ok`. Env `CLEANUP_FIRST=1` only deletes leftovers of a stopped pass; `DEBUG_SHOTS=1` prints icon/tooltip debug |
| `data/timecards.local.json` | One worker timecard link + empty target week per virtual user (made by `setup/l03_timecard_targets.py`, read-only on screen). C, F (CREW): week 27 Dec 2026 (copies 20 Dec); E (911): week 20 Dec 2026 (copies 13 Dec) |
| `data/runs.local.json` | One payroll run per virtual user (made by `setup/l03_payroll_runs.py`); a new environment needs its own list |
| `setup/l03_payroll_runs.py` | One-off, screen-only (Python Playwright, reuses `pw/flows/payroll.py` + timecard builder): adds timecards, creates + calculates the runs. Safe to re-run |

## Records created for the load test (cleanup list)
LOCAL_03, client **QA Larelocs Fresh five 12071311F** (QA client made 7 Dec, replaced by 'five2' on 8 Dec):
- Timecards: CREW project, workers C + F, weeks 6-12, 13-19, 20-26 Dec 2026; 911 project, worker E, weeks 6-12, 13-19 Dec 2026.
- Payroll runs (UNLOCKED, kept on purpose for re-calculation): CREW 6-12 Dec (pay 16 Dec), 13-19 Dec (23 Dec), 20-26 Dec (30 Dec); 911 6-12 Dec (16 Dec), 13-19 Dec (23 Dec).
- Exact run links: `data/runs.local.json`; log: `results/setup-l03.log`.

## What the report numbers mean
- `page_load_ms{page:x}`: time until page x shows its content. Watch **p(95)** (95% of loads were faster than this).
- `page_ok`: share of pages that opened correctly.
- `browser_http_req_failed`: share of failed server requests behind the screens.
- `browser_web_vital_*`: browser speed measures (lcp = main content painted).

## Scope: areas to load test (agreed with QA 10 Dec 2026; dev to confirm order + peak usage)
| Priority | Area | Why | Flow status |
|---|---|---|---|
| 1 | Payroll calculation | Heaviest job; goes through a queue; stayed "Queued" with only 4 parallel tests (25 Oct) | Built (`flows/payroll-calc.js`, 5 runs on LOCAL_03) |
| 1 | Lock run + Generate Invoice | Done for every run right after calculation, same days | Chain checked once by script 11 Dec (create, calculate, lock, invoice, void, new run for the same week all work; see "Lock + invoice + void chain"). K6 flow BUILT 11 Dec (`flows/lock-invoice.js`, fresh run per pass, 2 clean passes with 1 user). Each pass leaves a Voided run + draft invoice (cannot be deleted) |
| 1 | Timecard entry + copy previous week | All projects enter timecards in the same days before payroll. Copy previous week = button "Copy Previous Timecard" (POST /timecards/copy, one worker's week; only on a week with no entries; see `pw/tests/test_timecards_high.py` TC_TIME_007). No file/bulk import found in the automation or guide (11 Dec); add one here only if a screen for it is confirmed | Copy previous week BUILT 11 Dec (`flows/timecard-copy.js`, self-cleaning, admin login works via the worker page; the /403 is only the top-level /timecards list). Hand entry BUILT 11 Dec (`flows/timecard-entry.js`, 2 days per pass, self-cleaning) |
| 1 | Login | Everyone logs in at start of day; ~9 s with 1 user (10 Dec) | Done (`lib/auth.js`) |
| 2 | Clients / Projects / Employees lists + search | Grow with data; Clients list stops at 1,000 of 1,778 (UATD-APP-0261) | Lists done (`flows/read-only.js`); search BUILT 11 Dec (`flows/search.js`, checked with 1 user) |
| 2 | Reports (margin, payroll registers) + invoice PDF preview | Add up many paychecks | Reports BUILT 11 Dec (`flows/reports.js`, 5 reports, checked with 1 user). Invoice PDF preview not built |
| 2 | Banking: direct-deposit file build | Many runs on payday; reads every paycheck | Screens BUILT 11 Dec (`flows/banking.js`, read-only). Build file NOT built: needs locked runs + Issue payments + Settle now first (see Run section) |
| 3 | Dashboard, Settings, Tax Management, union re-import | Lighter or rare | Dashboard open done; rest not planned |

Screen steps for payroll flows come from the automation: `pw/flows/payroll.py` (create run, calculate, lock, generate invoice) and `pw/pages/payroll_runs.py`.

## Still needed before a real load test (ask dev)
0. Confirm the scope table above (areas, order) and peak usage per area (e.g. runs calculated per hour on payday).
1. Expected users at the same time and concurrent payroll runs -> numbers in `config/profiles.js`.
2. Time targets per page -> `config/thresholds.js`.
3. Which environment may be load tested; who watches server CPU, memory and database during the run.
4. About 20 load-test logins with access to the test projects (and Timecards).
11. Sign-in limit (found in backend code 11 Dec, see "Sign-in limit" below). Open for dev: on the load-test server, how many API workers and what is RATE_LIMIT_STORAGE_URI (memory:// with several workers = separate counters, random-looking 429s)? Is the deployed backend the same code as the repo? Does any proxy/gateway add its own limit?
5. Data-changing flows (timecard entry/copy previous week, payroll calculation, invoice/report build, banking file) need a test-data and cleanup plan before they are added.

## Setup check result (10 Dec 2026, LOCAL_03, 1 user, admin login)
All 8 steps ran. Timecards went to /403 for this login (same as the earlier smoke test). Login took ~9 s, other pages 2.7-5.4 s on a single user.

## Payroll-calc check result (10 Dec 2026, LOCAL_03)
- 1 user: login 5.3 s, run page 3.8 s, Re-Calculate 8.7 s - OK.
- 2 users, SAME login (admin) at the same moment: one login stayed on /login (37.8 s), the other recalculated in 29.7 s. Seen once; not checked further.
- 2 users, 2 different logins (admin + user1): both OK; login 12-13 s, Re-Calculate 22.3 s and 77 s (second one much slower - to ask dev whether the queue does one run at a time, question 9).
- So each virtual user should have its own login (`data/users.local.json` now has 2).

### Timecard-copy check result (11 Dec 2026, LOCAL_03, 1 user, admin, worker C, week 27 Dec)
- Copy Previous Timecard took 6.7-7.1 s; cleanup deleted the copied days; the week was empty again (Copy button back). 2 passes in a row clean.
- Not yet run: workers F and E (need 2-3 logins; sign-in limit, question 11).
- While building, two passes left copied days in C's 27 Dec week (cleanup code was still wrong); deleted by hand-run (`CLEANUP_FIRST=1`), week confirmed empty. Records left in the app: none from this flow.
- To check later: how often the cleanup misses a day under load (`timecard_cleanup_ok`); the flow prints a warning if the week is not empty.

### Sign-in limit (from backend code, 11 Dec 2026; supersedes the "one PC" explanation below)
- `POST /auth/login` is limited to **5 requests per minute per account** (slowapi, hard-coded `"5/minute"` in `PayDay-Backend/app/modules/auth/router.py:27`). The counter key is a hash of the typed email / user code, NOT the IP (IP only if that field is missing). All attempts count, not only failed ones. No env switch; raising it needs a code change.
- So 20 DIFFERENT accounts can all log in at the same moment; the limit only bites when one account logs in more than 5 times in a minute (shared accounts, back-to-back reruns with the same logins, or a flow that logs in again on every iteration).
- Other limited routes: forgot-password 3/min, reset-password 5/min, validate-invite 10/min. Refresh token, logout, change-password: no limit.
- Separate rule: 5 WRONG passwords lock the account for 60 min (returns 401, not 429). Never use a wrong password in a test.
- Not explained by the code: "different accounts also failed" (1 of 4). Likely cause: the earlier same-account (admin) runs were seconds apart, so admin's per-minute counter was still full. Re-check = wait 2 min, run once with two different accounts.
- Rules for the load test: one login per virtual user, never more virtual users than accounts, wait 1+ min between runs with the same logins.

### Reports check result (11 Dec 2026, LOCAL_03, 1 user, admin)
- 2 clean passes in a row: 5 of 5 reports ready each time; 0.9-8.2 s per report (typical 2-5 s). Slowest were the margin and GL journal reports; the 2 runs differed (7.5 s vs 8.2 s max), so expect spread.
- The very first run (before I fixed the check) once showed the margin report not ready after 2 min; not seen again in 4 later passes. Worth watching under load (`report_ok{report}`).
- Records left in LOCAL_03: about 17 report runs in Recent Runs (made while building, mostly Dec 11 2026), all expire by themselves on ~Jan 10 2027.

### Banking screens check result (11 Dec 2026, LOCAL_03, 1 user, admin)
- 7 of 7 screens opened; 1.5-2.8 s each (includes a 1 s fixed pause per tab click). The first pass showed one screen at about 30 s, not seen on the second pass (cold first load?) - watch `banking_tab_ms{tab}` under load.
- Banking Today on LOCAL_03: "Ready to build: 0 entries", Build file disabled, "No files today".

### Lock + invoice + void chain (11 Dec 2026, LOCAL_03, 1 user, admin; scripts `setup/l03_lock_void_check.py` + `..._check2.py`)
Spare run: QA LFresh 911 project, worker E, week 27 Dec 2026 - 2 Jan 2027, pay date 6 Jan 2027 (not one of the 5 load-test runs). Times with 1 user:
| Step | Time |
|---|---|
| 1 timecard day entered by hand (setup script, includes opening the page) | 116 s |
| Create run (Payroll > Create Payroll Run) | 21.8 s |
| Open run | 12.7 s |
| First Calculate of a NEW run | 91.2 s (a Re-Calculate of an existing run took 8.7 s) |
| Lock Run | 9.7 s |
| Generate Invoice (draft) | 2.1 s |
| Void Run with the draft invoice present | accepted (reason required); run shows Voided |
| Create a NEW run for the same week after the void | works, 31.6 s; list then shows the Voided run + the new Draft run |
- So a locked run CAN be voided even with a draft invoice, and the same week can then get a new run: every pass can use a fresh run of the same week. There is no unlock and no delete: each pass leaves a Voided run (stays in the list for good).
- The first script stopped at the void step only because of a wrong message check in the script (it read an old toast); the void itself had worked.
- Not checked: what happens to the draft invoice after the void (still listed? voided?), and whether Issue payments / Settle now (Banking) work on a run that is about to be voided.
- Records left in LOCAL_03: 1 timecard day (E, TUE 29 Dec 2026), run PR-PRJ001790-20270102-5ba45785 (Voided) + its draft invoice, run PR-PRJ001790-20270102-0b54cae6 (new, Draft, kept as the spare for the next cycle test).

### Lock-invoice flow check result (11 Dec 2026, LOCAL_03, 1 user, admin, QA LFresh 911 / 27 Dec period)
- Pass 1 (used the Draft run left from the chain check): open, calculate, lock, invoice, void all OK; 2 min 33 s in total (calculate was the slow step, up to 1 min 28 s).
- Pass 2 (no Draft run left, so the flow CREATED one through the dialog and the calendar): all 7 steps OK; 1 min 0 s in total. Calculate time varies a lot between passes with the same 1 user.
- Records left in LOCAL_03 by these 2 passes: 2 more Voided runs + 2 draft invoices (QA LFresh 911, period 27 Dec 2026). With the chain check the project now has 3 Voided runs for that period and no Draft run.
- Not checked: more than 1 user, several periods at once, and what the draft invoices look like after the void.

### Timecard hand-entry check result (11 Dec 2026, LOCAL_03, 1 user, admin, worker C, week 3-9 Jan 2027)
- 2 passes in a row clean: MON and TUE both saved, week empty again after cleanup. A day took 10.8-17.4 s (time in + time out + save + reload wait of 3 s); whole pass about 4 min (most of it cleanup: hover each row icon to find "Delete Saved row").
- While building: first runs failed (my "week already filled" check read the wrong thing; the first cleanup left 1 of 2 days and the second pass removed it). Fixed: delete repeats until none is left. The week was checked empty on screen afterwards. Records left in LOCAL_03 from this flow: none.
- Workers F and E not run yet (need 2-3 logins).

### Mixed profile dry runs (11 Dec 2026, LOCAL_03, `-Profile check -Flow mixed`, 7 users: 1 per flow, 2 logins shared)
- Wiring OK: every user got the right flow and number (log with `$env:DEBUG_SHOTS="1"`).
- Run 1, users 10 s apart: 4 of 7 logins failed (hung on "Signing in...", no server reply seen; Chrome processes ended with exit status 1) = this PC overloaded, not the app and not the 429 limit.
- Run 2, 40 s apart: all 7 logged in; payroll-calc, timecard-copy, search, banking (7/7 screens), page_ok 21/21 all fine. Problems seen: (a) the margin report stayed **Queued** for over 2 minutes while the other 6 users were active (screenshot in that run's results folder) - a real app-side queue wait; (b) the read-only flow's Timecards list gave /403 (known), now left out of `flows/read-only.js`; (c) copy and entry users shared worker C and saw each other's days -> entry users now take other workers.
- Run 3, 40 s apart: payroll-calc, copy, search, banking all OK; the "Outstanding checks" report again not ready after 2 min (4 of 5 reports ready) - reports queue under load; hand entry on worker F reported "not saved" although it WAS saved (the "saved" message shows only for a few seconds and polling missed it). Fixed: saved = message seen OR the day's total hours turned non-zero; cleanup now repeats in up to 3 rounds. One leftover Tuesday entry (worker F, 3 Jan 2027) was removed; weeks of C, F, E checked empty afterwards. Worker F then passed alone (Mon + Tue saved, week empty).
- Not run: a mixed run with more than 7 users, any ramp profile in mixed mode (load/stress/spike/soak build their scenarios from start times, untested), and thresholds for the new flows (placeholders only for pages / payroll-calc).

### Login failure re-check (superseded by the section above) (10 Dec 2026, LOCAL_03, `-Flow login-only -Vus 2`)
- 10 tries: failed 3 of 6 with the same login, 1 of 4 with different logins -> NOT tied to the same account.
- Seen on screen (try with pop-up capture): login request answered **429** (`/api/v1/auth/login`), pop-up "Too many requests. Please wait a few minutes before trying again." Fields filled, no other error.
- This is the server's sign-in limit (the automation already waits 30 s and retries: `pw/pages/login.py` `login_until_in`). All k6 users log in from this one PC, and many sign-ins in a few minutes hit the limit.
- Effect: a load test with more than a couple of users will be stopped at login. Needs dev answer (question 11) before a real load test.
- Failed logins now save a screenshot + the login reply + any pop-up to the run's results folder (`lib/auth.js`).

## Plan v2 (18 Dec 2026): steps, mixes, seed
Plan file: `LOAD-TEST-PLAN-v2.md` (numbers, big-project steps, data volume). Steps: 5 users (normal), 10 users (headroom, client request), 15 (optional stress).
- Mix: `config/mix.js` has `MIXES[5]` (2 calc / 1 entry / 1 reports / 1 browse) and `MIXES[10]` (3 / 3 / 2 / 2). `-e MIX=5|10` picks one; without it 10+ users use the 10 mix.
- Logins: `data/users-10.local.json` = qa-loadtest-1..10 (use `-UsersFile users-10.local.json`); `data/approver.local.json` = qa-loadtest-approver (PAYMASTER_ADMIN, banking approve).
- Seed part A (API): `python seed/seed_a.py --env local03 --users 10 --projects 20 [--dry-run]` creates missing load users (active, no mail) + tagged "LT-" clients/projects opened to PAYMASTER roles. Log = `seed/manifest.<env>.json` (what was created, ids). `python seed/cleanup_a.py --env local03` deletes the manifest's projects/clients and INACTIVATES its users (DELETE /users crashes for a user who has logged in); the next seed run reactivates them.
- Still to seed: worker/engagement/timecard/run data per user (10 runs + 10 timecard weeks), then big project, then year of data.

### Seed part A2 (per-user runs), 18 Dec 2026
`python seed/seed_runs.py --env local03 --projects 10 --workers 5` : for the first N seeded projects makes W workers (LT W001-01 ...), one engagement each (CA, hourly $30, non-union, weekly), Mon-Fri 08:00-17:00 timecard days for 6-12 Dec, and one unlocked payroll run (pay date 30 Dec). Writes data/runs.local.json + data/timecards.local.json (10 entries: user k = project k; originals saved in data/backup-5user/). Resumes a half-built project.
- Load logins are now qa-loadtest-4..13 (seed-made, password set by the seed): `-UsersFile users-10.local.json`. qa-loadtest-1..3 (made by hand) do NOT accept the password stored in users.local.json - not used.
- Checked by API 18 Dec: all 10 users log in and open their own run; all 10 runs calculate (5 checks each, 0 errors; project 1 has 2 workers = probe).
- Not done: copy flow data (needs an empty target week per worker), lock-invoice periods (lockruns.local.json still the old one), cleanup of workers/engagements/runs (cleanup_a.py only deletes projects/clients - untested once data exists).

### Seed part B: big project (18 Dec 2026)
`python seed/seed_big.py --env local03 --workers 175 [--calculate]` builds ONE project "LT-Big-0175" (N workers "LB0175 W001.." + engagements + Mon-Fri days 6-12 Dec + one run, pay date 30 Dec); run path goes to data/bigprojects.local.json. ~4.6 s per worker (threads do not speed it up). Built on LOCAL_03: LT-Big-0010 (probe, calc 12 s) and LT-Big-0175 (16 min to build, first calculation 150 s, 175 checks, 0 errors). Next sizes: 250, 300 (same command). No flow uses these runs yet.

## Status 19 Dec 2026: second computer set up, roles found, flows changed (robot PC = this computer, app on main PC 10.195.117.34)
Setup of this computer (Windows 11, 16 GB RAM, 10 cores, same hotspot as the main PC = Wi-Fi, so every time includes Wi-Fi delay):
- Cloned from GitHub; k6 v2.4.0 installed with winget; Chrome and Python 3.12 were there (`requests` is not installed, only the seed scripts need it). `data\*.local.json` copied by hand and checked (all 9 present, valid, labelled local03).
- `config/environments.js`: `local03` now points to `http://10.195.117.34:8080` (name kept). Network checks to ports 8080/8000 passed; one manual sign-in worked.
- `precheck.ps1 -Vus 5`: 0 FAIL, 1 WARN (other Chrome/node/python processes; node is expected). Free RAM 5.6 -> 6.9 GB after closing apps (5.5 GB wanted for 5 users; 10 users need about 9.5 GB, not reached).

Finding (test setup, not an app defect): the load users have the **PAYMASTER** role and the screens Clients, Employees, Payroll and Reports are **Admin-only** (PAYDAY_ADMIN) -> `/403`. Seen in the first mixed dry run (read-only user: 4 pages `/403`; reports user: Reports Catalogue timeout) and again with qa-loadtest-4 alone. A PAYMASTER's side menu shows only "Projects"; inside a project the tabs are Pay master, Employees, Payroll, Payments, Budget (no Reports). Role codes found by API (read-only): admin@payday.com and ummer@yopmail.com = PAYDAY_ADMIN, qa-loadtest-4 = PAYMASTER, qa-loadtest-approver = PAYMASTER_ADMIN. The role of the real client users is not known yet (question for the team).

Changes made (all in this computer's copy, not committed):
- `flows/read-only.js` rewritten: Projects list, the user's OWN project (the run row with the user's number in `data/runs.local.json`) and its tabs. Metrics `proj_home`, `proj_employees`, `proj_payroll`, `proj_payments`, `proj_budget`, `proj_paymaster`. The old baseline numbers for read-only (Admin screens) no longer apply to this flow.
- `flows/admin-browse.js` new: the old Admin screens list (dashboard, clients, projects, employees, payroll, reports). Not in the mixes (weight 0), runs alone with `-Flow admin-browse`.
- `main.js`: the flows `reports` and `admin-browse` take their logins from the FIRST 2 entries of `data/users.local.json` (admin@payday.com, ummer@yopmail.com), read in place (no password copied); the n-th user of such a flow gets the n-th admin; `ADMIN_COUNT = 2`. Do not run both flows at once with the same admin. `run.ps1` accepts `-Flow admin-browse`. `config/mix.js`: `admin-browse` off.
- `config/thresholds.js` (user OK 19 Dec): 6 new `page_load_ms{page:proj_*}` limits, placeholder p(95)<5000 like the others. No other limit changed.

Results (1 user, single pass, hotspot Wi-Fi, app in dev mode; NOT baselines):
- read-only, qa-loadtest-4 (old Admin-screens flow, before the rewrite): login 6.6 s, dashboard/clients/employees/payroll/reports landed on `/403` except dashboard + projects (1.7 / 2.7 s). That run is what exposed the role problem.
- read-only (new flow): all 8 screens open, no `/403`: projects 1.3-2.6 s, project home 1.3 s, tabs employees 1.3-2.7 s, payroll 1.4 s, payments 1.4 s, budget 1.4 s, Pay master 1.7 s; login 6.2-6.6 s.
- admin-browse, admin@payday.com: dashboard 1.2 s, clients 1.4 s, projects 1.8 s, employees 1.4 s, payroll 1.6 s, reports 1.7 s; login 5.7 s.
- Mixed dry run 1 user per flow (13:34, users qa-loadtest-4/5/admin@payday.com/qa-loadtest-7), `results/20261219-133441-mixed-check-local03`: page_ok 14 of 14, payroll re-calculate 8.2 s OK, timecard entry 2 days saved (4.8 s) and cleaned, read-only 8 of 8 screens OK (project home 4.4 s), reports page opened, **4 of 5 reports ready; "Outstanding checks (as of)" NOT ready after 120 s** (the other four 3.8 s - 2 min, median 7.3 s). Same behaviour as 11 Dec (queued under load) = app-side finding, limit not changed. Login 7.7 s (median, 4 users) crossed the 5 s placeholder (exit code 99). 5 of 13,671 browser requests failed (not looked into). Side effect: 5 stored report runs (expire after 30 days).
- Earlier first mixed dry run (13:05, before the fix): page_ok 61.5 %, 4 pages `/403` + reports timeout = the role problem above.

Not done / next:
1. Server evidence for the "Outstanding checks" report (was the Reports Worker running, what did it log 08:04-08:11 UTC = 13:34-13:41 IST) - asked of the main PC's user, answer pending.
2. 5-user mixed run (`$env:STAGGER="40"; .\run.ps1 -Profile load -Flow mixed -Vus 5 -UsersFile users-10.local.json`), then 10 users; user OK needed, RAM must be free; 8 h / 4 h soaks are skipped for now (user decision 19 Dec).
3. 1-user baseline x3 for the rewritten read-only and reports flows (`baseline.ps1` includes lock-invoice -> ask first); `config/thresholds.js` stays placeholders until then. Login time (5.7-7.7 s) is over the 5 s placeholder in every run.
4. Seed: add admin load users for the new environment (`seed_a.py --admins`, role code PAYDAY_ADMIN, needs the team's OK); `setup/l03_*.py` only run on the main PC.
5. Doc clash: README line 172 says the load users are qa-loadtest-1..10; the users file and CLAUDE.md say qa-loadtest-4..13 (the files are right).

## 5-user mixed load run (19 Dec 2026, LOCAL_03 data on main PC 10.195.117.34, robot = second PC over hotspot Wi-Fi)
Command: `$env:STAGGER="40"; .\run.ps1 -Profile load -Flow mixed -Vus 5 -UsersFile users-10.local.json` (user OK 19 Dec). Started 13:45, ended 14:11 IST (25.5 min). Results: `results/20261219-134446-mixed-load-local03` (report.html, summary.json, 1 screenshot of a report that was not ready). Precheck before: 0 FAIL (free RAM 6.8 GB, CPU 4 %; WARN for leftover Chrome/node/python processes).
Users (mix 5): payroll-calc x2 (qa-loadtest-4, 5, own runs), timecard-entry x1 (qa-loadtest-6), reports x1 (admin@payday.com, Admin login), read-only x1 (qa-loadtest-8, project tabs). Exit code 99 = two placeholder thresholds crossed.
Numbers (these are NOT a baseline; limits are still placeholders):
- page_ok 245 of 245 (100 %); checks 356 of 357; browser requests failed 80 of 220,173 (0.03 %).
- Login: median 7.1 s, p95 10.3 s (limit 5 s) - crossed; 1-user runs were 5.7-6.6 s, so login grows with 5 users.
- payroll_run page: median 2.0 s, p95 5.5 s, max 8.9 s (limit 5 s) - crossed.
- Payroll re-calculate: 70 passes, 100 % OK, median 8.3 s, p95 15.3 s, slowest 66 s.
- Timecard entry: 14 of 14 saved, 6 of 6 cleanups OK; median 4.9 s, p95 34.8 s.
- Reports: 21 of 22 ready (95 %), median 3.8 s, p95 42 s. Failed: "General-ledger payroll journal" not ready after 120 s (a different report than the 13:34 dry run, where "Outstanding checks" failed); once a click on "Invoice register" timed out after 30 s (that report finished later). Same slow-report behaviour as 11 Dec (queue under load): app-side finding, limit not changed, per-report times are not in the summary.
- Read-only user (project screens): projects 1.3 s, project home 1.3 s, employees 1.5 s, payroll 1.3 s, payments 1.3 s, budget 1.4 s, Pay master 1.3 s (medians; p95 1.7-2.5 s, slowest 7.2 s on payments).
- k6 log had about 120 "dropping metric sample: context deadline exceeded" warnings and 4 iterations interrupted at the end of the profile; looks like k6 browser noise at the end of the run, not checked further.
Caveats for this note: main PC CPU/RAM/DB and the Reports Worker were not seen (server evidence still pending, see above); app in dev mode (Vite + uvicorn --reload); hotspot Wi-Fi adds delay to every time; one robot PC with 5 Chrome windows (free RAM was enough).
Side effects: about 22 stored report runs (expire after 30 days); timecard weeks left clean.
Conclusion for the setup question (user's aim: does the load-test setup work): yes for 5 users - all 5 users stayed logged in for the whole run, all flows ran end to end, no `/403`, errors well under 1 %. Not yet proven: 10 users (needs about 9.5 GB free RAM, this PC had 6.8 GB), soaks (skipped by user decision), big-project steps (no flow yet), real thresholds (need the 1-user baseline x3 of the rewritten flows; `baseline.ps1` leaves Voided runs, ask first). For another environment: new URL in `config/environments.js` + `seed/seed_a.py`, dev approval, re-seed and new `data/*.local.json` (all ids change), 2 admin logins for the reports flow, and the `setup/l03_*.py` timecard targets only run on the main PC.

## 1-hour soak trial + token expiry + reports flow fix (19 Dec 2026, LOCAL_03 data, 5 users, mix 5, STAGGER 40)
Purpose (user): check that the load-test SETUP works for a long run, not to judge the local app.
Token expiry (read-only API login, only the time claims decoded): access token lasts about 30 min (expiry minus login time), refresh token 7 days; same for the admin and the load users. The 25-min run on 19 Dec never crossed 30 min.
Soak trial 1 (`$env:STAGGER="40"; .\run.ps1 -Profile soak -Flow mixed -Vus 5 -Duration 1h -UsersFile users-10.local.json`, 14:20-15:20 IST, `results/20261219-142001-mixed-soak-local03`): exit code 99 (placeholder limits on login and payroll_run page).
- page_ok 100 %; checks 927 of 931; payroll re-calculate 100 % OK (median 8.3 s, p95 14.3 s, max 65.8 s); timecard entry 100 % saved + cleaned (median 4.9 s, p95 33.4 s); reports 59 of 63 ready (93.7 %); browser requests failed 209 of 578,459 (0.036 %); project screens medians 1.5-1.6 s.
- Login median 10.2 s, p95 17.9 s, max 22.9 s (limit 5 s); payroll_run page p95 7.4 s (limit 5 s). Login is slow partly because of the extra re-logins below.
- No `/login` redirects, no "landed on" warnings, no login failures: users on one session for 50-60 min passed the 30-min token expiry without trouble, so the app refreshes the session (refresh token 7 days) - 8 h should not hit the token limit.
- Free RAM after the run 7.1 GB (4.8 GB during, with 5 Chrome users), log 1.2 MB, report 0.2 MB: no problem visible in 1 h (a trend over 8 h cannot be read from 1 h).
- App-side finding: reports stay "Queued" (screenshots in the run folder: Status "Queued" after 120 s) - margin report failed 3 of 16, check register 1 of 11.
- Test-side weakness found: after a report not ready in 120 s the dialog stayed open because its button is "Close (runs in background)" and the flow looked for exactly "Close" / "Cancel"; the next click timed out after 30 s, the error ended the user's session and the user logged in again (4 times for the reports user, once for the timecard user at 14:25). The corrected number of stored reports is about 63 per hour (about 500 per 8 h with 1 reports user; about 1,000 with 2), not thousands.
Fix (`flows/reports.js`, user OK): the close button also matches "Close (runs in background)"; new `ensureClosed` (Escape, then reload of the Reports page) after each report; a report that cannot be run counts as failed (report_ok) but no longer ends the session. Checked: `k6 inspect` + 1-user single pass (`results/20261219-152421-reports-check-local03`): margin report not ready after 120 s (queued) and the next 4 reports still ran and were ready, no click timeout, no re-login; report_ok 4 of 5. The Escape/reload fallbacks did not trigger in that pass (not tested).
Still open: full 8 h run (needs user OK; main PC and this PC awake/plugged in 8 h), real thresholds (1-user baseline x3 of the rewritten flows), server evidence from the main PC (Reports Worker, CPU/RAM).

## Soak trial 2 (1 h, 5 users, with reports fix) - 19 Dec 2026
Run `results/20261219-155657-mixed-soak-local03`, 15:57-16:57 IST, STAGGER 40, app on main PC (dev mode, LAN over hotspot). Exit 99 (threshold crossed; the test ran to the end).
- page_ok 612/612 (100 %); payroll calc 169/169 OK; checks 885/891; timecard entry and read-only users 100 %.
- Reports user (admin) stayed in ONE session for the whole hour (u04_reports 100 % to the end; no /login redirect, no click timeout, no "login FAILED"). The fix works: slow reports no longer end the session. Not-ready reports are still counted as failed: report_ok 59/65 (90.8 %), 4 warnings seen in the log: Outstanding checks x2, margin x1, check register x1 (Status "Queued" after 120 s). This is an app-side finding (Queued reports), not loosened.
- Login p95 20.9 s (median 9.7 s) crosses the 5 s placeholder; payroll_run page p95 4.5 s (under 5 s placeholder). Requests failed 203/545,265 (0.04 %).
- The 30 min token expiry was crossed twice without errors.
- Not proven: a full 8 h run (1 h only), real pass/fail limits (placeholders until the 1-user baseline x3).

## Hourly-split script + login failure on the main PC (19 Dec 2026, evening, no result for the app)
Added (robot side only): `run.ps1 -Series` saves every sample gzip-compressed (`series.json.gz`, about 65 KB for a 40 s 1-user pass); `hourly.py <result folder> [--bucket-min 60]` reads it (or `samples.json`) and writes `hourly.txt`: n, median and p95 per bucket for every metric/tag, ok-share per bucket, and the first-vs-last bucket check (20 % rule from the plan, buckets with fewer than 10 samples are not judged). The existing 1 h runs have no per-page samples (only `report.html` totals), so they cannot be split.
Test of the script: only the file reading and the one-bucket output worked. The multi-bucket comparison is NOT tested, because both 1-user `read-only` check runs (`results/20261219-195857-...` and `20261219-200122-read-only-check-local03`) failed at login: the sign-in screen stayed on the login page, "login opened" failed after 36-38 s, exit 99, screenshot saved. Not the login limit (second try after 90 s waiting).
Evidence (read-only HTTP calls from this PC): the backend answers (`:8000/docs` HTTP 200) and sends `Access-Control-Allow-Origin` for `http://localhost:8080` but NOT for `http://10.195.117.34:8080`. So the main PC's backend `CORS_ORIGINS` does not contain the LAN address of the frontend (after a restart or a changed setting). Needs the main PC user (MAIN-PC-START-FOR-LAN.md). Not changed from here.
Next: fix CORS on the main PC, then repeat `.\run.ps1 -Profile check -Flow mixed -Vus 1 -Series -UsersFile users-10.local.json` and `python hourly.py <folder> --bucket-min 1` to test the multi-bucket output; the 8 h soak should use `-Series`.

## Hourly split tested (19 Dec 2026, 20:17-20:21 IST)
CORS fixed on the main PC (backend now sends allow-origin for `http://10.195.117.34:8080`). 1-user `mixed` check with `-Series` (`results/20261219-201754-mixed-check-local03`, 4 flows x 1 user, 3.5 min): page_ok 14/14, payroll calc 1/1 (20.3 s), reports 5/5 ready, exit 99 only for the placeholder login limit (median 7.5 s). `series.json.gz` 1 MB for 3.5 min of 4 users (about 17 MB per hour of this mix, so roughly 140 MB for 8 h - an estimate from this one run).
`hourly.py` checked: reads the real file, buckets by time, per page/report/day tags, ok-share. The first-vs-last rule was checked on a made-up file (3 h, payroll calc +30 % built in, a page flat, ok-rate dropping to 90 %): it flagged +31 % OVER and -2 % ok correctly. Not yet seen on a real multi-hour run. Added `--min-n` (default 10) and a verdict that says NOT JUDGED when no metric has enough samples in both the first and last bucket.
The 8 h soak command should include `-Series`: `$env:STAGGER="40"; .\run.ps1 -Profile soak -Flow mixed -Vus 5 -Duration 8h -Series -UsersFile users-10.local.json`, then `python hourly.py results\<folder>`.

## 1-user baseline x3, rewritten flows (19 Dec 2026, 20:33-21:27 IST, LOCAL_03, main PC dev mode, user OK)
Lists: `results/baseline-20261219-203324.txt` (all flows) + `results/baseline-20261219-212006.txt` (search + banking again). `data/baseline.local.json` is built from the merged good runs (the merged list is not kept in this folder). Machine not fully quiet (about 15 Chrome processes of the user's own on the robot PC).
Test-setup problems found and fixed (not app results):
- `baseline.ps1` did not pass a users file, so flows would have used admin / qa-loadtest-1..3. It now has `-UsersFile` (default `users-10.local.json`, the LT- load users). `search`, `banking` and `lock-invoice` use `users.local.json` (admin): in the first pass with the load users the Clients and Employees search pages and the Banking page failed 0 of 3 each (Paymaster load users cannot open them, same as the 19 Dec `/403` finding). Checked: 1 pass each as admin = all OK, then re-measured 3 passes each. The failed first-run samples are not in the baseline.
- `timecard-copy`: all 3 passes failed with "could not reach week 2026-12-06": `goToWeek` only clicks "Next Week" (max 12) from the week the page opens on (14 Dec on 19 Dec), so a past target week cannot be reached. The data is date-bound (CLAUDE.md section 9). **No timecard-copy baseline exists**; flow needs a fix (step back) or new week data. Not changed yet.
Numbers (1 user, medians, slowest in brackets; seconds): login 8.3 (11.8, n=23); project screens 1.3-2.1 (max 2.4); projects 1.5 (2.2); Clients 2.0 (2.5), Employees 1.6 (1.7), Banking 2.0 (2.6); timecard page 3.0 (3.7); reports page 2.4 (3.7); payroll calc 6.2 (6.3, 3 of 3 OK); searches 0.27 (0.27); banking tabs 1.2-2.4 (2.7); reports 3.8 each; timecard entry MON 34.9 (34.9, always the first day) / TUE 4.9; lock-invoice (2 passes, admin): create run 19.1, open payroll 5.6, calculate 7.6 (9.0), lock 3.3, invoice 1.2, void 3.4.
App findings (not hidden): margin report not ready after 120 s in 1 of 3 passes (Queued, screenshot in `results/20261219-204213-reports-check-local03`); GL payroll journal took 98 s in 1 of 3 passes (others 3.8 s) - it is inside the baseline max, so a limit built from it would be about 294 s; timecard entry first day is 7x slower than the second (34.9 s vs 4.9 s in all 3 passes).
Side effects: 2 Voided runs + 2 draft invoices on QA LFresh 911 (cannot be deleted); about 15 stored report runs (expire after 30 days).
NOT done: `config/thresholds.js` unchanged (needs user's OK + reason; open question: whether the 98 s GL journal outlier and the margin failure should set a limit). Previous baseline file kept only in the session scratchpad.

## timecard-copy: step back a week (19 Dec 2026, 21:33-21:37 IST, 1 user, LOCAL_03)
Changed `flows/timecard-copy.js`: `goToWeek` now reads the end date + year of the week label, steps back with `[title="Previous Week"]` when the page is ahead of the target week (forward as before otherwise), max 20 steps, and logs the titles of the buttons on the page if the button is missing. After a failed copy the flow also logs whether the Copy Previous button is disabled and saves `timecard-copy-failed-*.png`. `k6 inspect` OK. `goToWeek` is shared with `timecard-entry` (its weeks are ahead of the page, so its behaviour is unchanged; not re-run).
Result: the target week 06 Dec 2026 is now reached (no more "could not reach week"); `Previous Week` is the right button title.
Still failing, cause found (screenshot `results/20261219-213646-timecard-copy-check-local03`): the Copy dialog shows the source week 29 Nov - 05 Dec 2026 with "No time entries found for this week" and the Copy button is greyed out. So the DATA is wrong: `week_start` 2026-12-06 in `data/timecards.local.json` has no earlier week with entries to copy from (the 10 LT workers have entries only around 20/27 Dec and 3-9 Jan). The first pass (21:33) failed differently (the first click on Copy Previous Timecard timed out after 30 s); not diagnosed, may be a timing issue.
Not done: fix of the data (needs your OK: either point the copy flow at a target week whose previous week has entries, e.g. 3 Jan 2027 copying 27 Dec - but the timecard-entry flow uses that week too, so they must not run together - or new target weeks from `setup/l03_timecard_targets.py` on the main PC). No timecard-copy baseline yet.

## timecard-copy data: three target weeks tried, none works yet (19 Dec 2026, 21:44-21:48 IST, 1 user)
User chose option 1 (copy into 3 Jan 2027). Result `results/20261219-214459-timecard-copy-check-local03`: the Copy dialog's source week 27 Dec - 02 Jan 2027 shows "No time entries found", Copy greyed out. My assumption that 27 Dec has entries was wrong (it was not checked). Then tried target 13 Dec (source 6-12 Dec, the week `seed_runs.py` fills with the worked days): `results/20261219-214805-timecard-copy-check-local03`: the source week 06 - 12 Dec also shows "No time entries found" for worker LT W001-01 (LT-Proj-0001).
Possible side effect of my runs, NOT verified: the copy flow's cleanup (`deleteCopiedDays`) deletes every day of its target week. The runs at 21:33 and 21:36 (target 6 Dec, after the step-back fix) ended with "week empty again after cleanup" = OK, so they may have deleted the seeded days of LT W001-01 for 6-12 Dec. If so, qa-loadtest-4's payroll run (period 6-12 Dec) has no timecard days for that worker. To check: open LT-Proj-0001 > worker LT W001-01 > All Timecards > week 06 Dec - 12 Dec 2026. Re-creating the days needs the seed script (creates data, user OK).
`data/timecards.local.json` is back to the original (week_start 2026-12-06); backup copies are only in the session scratchpad.
Lesson for the flow: its cleanup must only delete the days it copied, not all days of the week. Not changed yet.

## timecard-copy cleanup made safe; seeded days of LT W001-01 confirmed missing (19 Dec 2026, ~22:00 IST)
User checked the app: LT W001-01 (LT-Proj-0001) has NO entries on any day of 06-12 Dec 2026. `seed_runs.py` writes Mon-Fri 08:00-17:00 (7-11 Dec) for every seeded worker, so these days existed; the only runs that cleaned that week are the two step-back checks of 21:33 and 21:36 (target 6 Dec). Very likely cause (not proven): `deleteCopiedDays` deletes every saved day of the week, and the old "week is empty" test (Copy Previous button visible) is true even when the week has days. Only worker 1 of LT-Proj-0001 can be affected (check profile = first item; the 3 baseline passes failed before the cleanup step). Workers of the other 9 projects and workers 2-5 were not touched by any run.
Fix in `flows/timecard-copy.js` (checked with `k6 inspect` only, flow not re-run): new `filledDays()` (same count as timecard-entry); the flow refuses to copy into a week that already has filled days (warns, deletes nothing); "week empty after cleanup" now means 0 filled days (was: button visible). 
Open: re-create the 5 days of LT W001-01 for 7-11 Dec (needs user OK; same API call as seed_runs.py, `POST /timecards/days`); then a payroll-calc check of qa-loadtest-4's run; then pick a copy target week that is empty AND whose previous week has days (6-12 Dec holds the days, so target 13-19 Dec works once 6-12 Dec is restored). Until then qa-loadtest-4's payroll-calc numbers are not comparable with earlier runs.

## Restore of LT W001-01's days (19 Dec 2026, 22:15-22:19 IST, user OK)
Added `seed/restore_days.py` (one worker only, dry run unless `--go`, engagement id from the `path` in `data/timecards.local.json`, same values as `seed_runs.py`). Installed Python `requests` 2.34.2 (`python -m pip install requests`; plain `pip` printed only a notice and the module was still missing at first). Ran `--go --worker "LT W001-01" --api http://10.195.117.34:8000/api/v1`: 5 days created (7-11 Dec 2026, 08:00-17:00, meal 12:00-12:30), no server error.
Check after: payroll-calc 1 user (qa-loadtest-4, own run) `results/20261219-221825-payroll-calc-check-local03`: 100 % OK, calculate 6.25 s (baseline 6.25 s, measured before the days were deleted). Same time on any data, so this is NOT proof the days are back: the week must be looked at on screen (06 Dec - 12 Dec 2026, 5 filled days, no double rows) - pending the user's check.
Next: after the user's check, set the copy flow's target to 2026-12-13 (copies 6-12 Dec; data file edit, user OK needed), 1 pass, then 3 passes for the baseline.

## timecard-copy works; baseline complete (19 Dec 2026, 22:20-22:28 IST, 1 user, LOCAL_03)
Restored week confirmed on screen (user) and in the Copy dialog: 06-12 Dec 2026 has Mon-Fri 08:00 am-05:00 pm, meal 12:00-12:30, no doubles.
`data/timecards.local.json`: `week_start` of all 10 items is now **2026-12-13** (label "13 Dec - 19 Dec 2026"): the copy flow copies 6-12 Dec into the empty 13-19 Dec week (user OK). `entry_week_start` unchanged (3 Jan 2027). Note: `seed/seed_runs.py` still writes 2026-12-06 as `week_start` if it is run again. Backups only in the session scratchpad.
Last blocker was the window size: the Copy dialog with 7 day rows is taller than the default 1280x720 browser window, so its Copy button was off screen and the click timed out after 30 s. `flows/timecard-copy.js` now sets a 1440x1000 window at the start of this flow only (other flows keep the default).
Result: 1 check pass copy 2.9 s, cleanup OK (now judged by counting filled days); 3 baseline passes `results/20261219-222443/222611/222740-timecard-copy-check-local03`: all OK, copy median 2.28 s (max 2.34 s). (11 Dec check: 6.7-7.1 s on another worker.)
`data/baseline.local.json` rebuilt from `results/baseline-merged-20261219.txt` (23 good passes: read-only 3, search 3, reports 3, banking 3, payroll-calc 3, timecard-copy 3, timecard-entry 3, lock-invoice 2). The failed first-run search/banking/copy passes are not in it. Every flow now has a 1-user baseline. Still true: payroll-calc was measured before the days of LT W001-01 were deleted and restored (6.25 s before and after, so no sign of a change).
Outstanding: `config/thresholds.js` still placeholders (needs user's OK and the decision on the GL-journal 98 s outlier and the margin report that stayed Queued once); `timecard-entry` not re-run after the `goToWeek` change.

## New thresholds applied (19 Dec 2026, 22:30 IST, user OK)
`config/thresholds.js` rewritten from the 1-user baseline (`data/baseline.local.json`, merged list `results/baseline-merged-20261219.txt`): limit = slowest of the 3 baseline passes x 3, floor 2 s, rounded up to 0.1 s, judged on p(95); OK-rate over 0.99 for page_ok, payroll_calc_ok, timecard_entry_ok, timecard_copy_ok. 48 thresholds (page screens, payroll calculate 18.8 s, timecard copy 7.1 s, entry MON 104.6 s / TUE 14.7 s, 5 reports, 3 searches, 7 banking tabs, 7 lock-invoice steps). Old file: only in the session scratchpad (git has the placeholder version).
Decisions (user): the GL-journal report's 98 s pass is left out of its baseline (app finding), its limit is 11.3 s from its other two passes (3.77 s); reports have NO ok-rate limit yet (they stay Queued 5-10 % of the time; decision open). Login limit 35.8 s (rule applied as written, loose). Placeholders kept at 5 s for `dashboard`, `timecards`, `payroll`, `reports` (admin-browse pages, no baseline).
First test, 1-user `mixed` check (4 flows at the same time) `results/20261219-223222-mixed-check-local03`: 47 of 48 thresholds OK; **crossed: `page_load_ms{page:timecard_page}` 11.5 s (limit 11.0 s, baseline slowest 3.7 s, median 3.1 s)**, 1 sample, taken while 4 users were active. Not changed, not explained: could be the app being slower when 4 users work at once, or one slow sample; needs the 5-user run. Other numbers in that run: login median ~10.6 s (limit 35.8), payroll calc 9.3 s (limit 18.8), reports 3.8-4.3 s, page_ok 14 of 14.
Note: in `summary.json`, `thresholds: {expr: true}` means CROSSED (false = within the limit).

## 5-user mixed run with the real limits (19 Dec 2026, 22:39-23:05 IST, LOCAL_03 data, main PC dev mode, robot PC over LAN)
`$env:STAGGER="40"; .\run.ps1 -Profile load -Flow mixed -Vus 5 -Series -UsersFile users-10.local.json` (user OK), `results/20261219-223950-mixed-load-local03`. Precheck before: 0 FAIL, WARN free RAM 5.1 GB (5.5 wanted) + user's own Chrome (closed before the run). Exit 99: only the 5 report limits crossed; the other 43 limits held.
Mix 5: payroll-calc x2, timecard-entry x1, reports x1 (admin), read-only x1. All 5 users stayed on their session to the end (4 iterations "interrupted" at the end of the profile, same k6 end-of-run noise as before).
Numbers (medians / p95 / slowest, s; limit in brackets): login 8.6 / 9.6 (35.8); payroll_run page 2.4 / 3.4 / 7.0 (7.3); project screens medians 1.8-2.0, p95 2.3-3.4 (5.1-7.2); proj_employees slowest 6.6 (limit 6.7); reports page 2.7 (11.1); timecard page 2.9 / 3.2 (11.0); payroll calculate 76 of 76 OK, 6.3 / 9.3 / 64.8 (18.8); timecard entry 14 of 14 saved, MON 4.8 median, slowest 34.9 (104.6), TUE 4.9 (14.7). page_ok 243 of 243; browser requests failed 86 of 218,693 (0.04 %).
Reports (the failing part): 18 of 21 ready (85.7 %). Median 3.8-4.0 s like the 1-user baseline, but 5 reports were slow: margin, check register and invoice register each ONCE not ready after 120 s (Queued; screenshots `report-not-ready-*.png`), GL journal once 63.6 s and outstanding checks once 48.4 s (both ready). These 5 samples alone cross the five p95 limits. App finding (reports queue), same behaviour as 11 Dec, the 13:34/13:45 runs and the soak trials: limits NOT changed. Cause on the server side (Reports Worker, CPU) not seen - evidence still pending from the main PC.
Not shown by this run: the first-vs-last-bucket rule (25 min is too short; `hourly.py --bucket-min 5` printed NOT JUDGED, fewer than 10 samples per bucket); the 11.5 s timecard-page value of the 22:32 mixed check did not come back (3.2 s here, 1 sample).
Result for the plan: S1 (5 users) holds on screens, payroll calculate and timecard entry within the 1-user baseline x3; reports under 5 users fail the limits because of Queued reports.
Not done / next: server evidence for the Queued reports; 10-user run (needs about 9.5 GB free RAM, user OK); 2 h trial, then soaks.

## timecard-entry re-check after the goToWeek change (20 Dec 2026, 1 user, LOCAL_03, main PC dev mode)
`.\run.ps1 -Profile check -Flow timecard-entry -Vus 1 -UsersFile users-10.local.json`, `results/20261220-114524-timecard-entry-check-local03`. Precheck: 0 FAIL, 1 WARN (user's own Chrome windows). 1 iteration (3 m 46 s): entry saved 2 of 2 (MON 35.0 s, TUE 4.9 s; limits 104.6 / 14.7), cleanup ok 1 of 1, page_ok 2 of 2, timecard page 5.6 s (limit 11.0), browser requests failed 1 of 3,503. Flow works after the change. 1 sample only, not a new baseline.
Next: server evidence for the Queued reports; 10-user run (user OK, ~9.5 GB free RAM); 2 h trial with -Series; commit the pending changes.

## Server evidence for the Queued reports (20 Dec 2026, read-only check by Claude Code on the main PC, pasted by the user)
Source: report records in the app database (reporting.tbl_report_runs, read-only query), start-payday.ps1, live process list. No saved Celery/uvicorn/beat logs for 19 Dec (console windows only), no CPU/RAM history, Windows Application/System logs had no errors, low-memory or crash events 22:25-23:20.
Setup running during the 19 Dec test (dev mode): payroll worker `--pool=solo` on payroll, payroll_priority, docs; reports worker `--pool=solo` on reports, reports_ledger, maintenance (ONE task at a time, no concurrency); beat. Reports and payroll do not share a worker.
Report records 22:40-23:05 (IST), wait / run: margin 22:44:04 243.6 s / 2.7 s; GL journal 22:47:10 59.9 s / 1.5 s; invoice register 22:58:13 294.5 s / 2.1 s; payment register (assumed = "check register") 23:00:19 169.9 s / 0.7 s; outstanding checks 23:02:25 45.4 s / 0.7 s. The other 21 runs waited 0-0.1 s and ran 2-3 s. All 26 DONE on attempt 1, no errors or retries. So the reports are NOT slow (0.7-3.3 s); they wait.
Most likely cause (timing + code match, NOT proven, no log shows it): scheduled task `maintenance.hot_cost_sweep` (every 900 s, budget 300 s) occupies the single reports slot for about 308 s. Blocked periods ended 22:48:07 and 23:03:07, both 900 s apart from sweep starts 22:42:59 / 22:57:59 (beat start 20:12:59 + n x 900 s). Same pattern fits the 11 Dec Queued reports (not verified).
My reading: this is an app/deployment finding, not a test-setup problem and not the robot PC. Real cause is one shared worker slot for user reports and long scheduled jobs. Dev questions: is the reports worker in the target environment also single-slot, and do hot_cost_sweep / sync tasks run on the same queue/worker as user reports? Limits NOT changed.
Open / not known: sweep start/end times (no log), CPU/RAM that night, beat schedule file not read, what Redis db 1 (292 reports + 1,605 reports_ledger old messages) belongs to. My count: test saw 21 reports, DB shows 26 runs in the window; not reconciled (5 runs of other origin or a different window).
To confirm: next run, start the reports worker window logging to a file (user to set up on the main PC) so the sweep start/end is on record. A 5-user run lasting longer than 15 min always hits a sweep, so this will repeat.

## 5-user mixed run with reports-worker logging (20 Dec 2026, 12:23:37-12:49:08 IST, LOCAL_03, main PC dev mode, robot PC over LAN)
`$env:STAGGER="40"; .\run.ps1 -Profile load -Flow mixed -Vus 5 -UsersFile users-10.local.json` (user OK, user's Chrome closed, precheck 0 FAIL), `results/20261220-122337-mixed-load-local03`. Reports worker restarted by the user with `--loglevel=INFO --logfile=D:\payday-logs\reports-worker.log` (extract of the run window saved as `reports-worker-log-extract.txt` in the result folder; log timestamps are UTC, +5:30 = IST).
Exit 99: only 3 report limits crossed (margin, GL journal, invoice register p95 1m37s-1m43s; one report each not ready after 120 s). Check register p95 4.2 s, outstanding checks 6.8 s held. Everything else held: pages 252/252, payroll calculate 73/73 (median 6.3, p95 10.1, slowest 11.3 s; limit 18.8), timecard entry 14/14 (MON p95 26.0 s, TUE 4.9 s), browser requests failed 80 of 226,973.
SERVER EVIDENCE (now from the log, not only inferred): `maintenance.hot_cost_sweep` took the single reports slot 12:26:03-12:30:35 (272.4 s) and 12:41:04-12:45:52 (287.8 s), 15 min apart. No report task ran in these windows; at the end of each, queued `reports.run_report` tasks ran at once, each 0.9-6.4 s. The 3 stuck reports were requested about 12:27:54, 12:41:54 and 12:44:01 (screenshot time minus 120 s; timezone conversion done by me) - all three inside a sweep window. This confirms the 20 Dec finding: reports wait behind the sweep, they are not slow. (My earlier sweep-mark estimate of :27:59/:42:59 was wrong; real starts were :26:03 and :41:04.)
Two things to tell dev: (1) the sweep logged 958 WARNINGs "[HOT_COST] timecard ... could not be priced: WH_CERTIFICATES_ENGINE NO_EMPLOYER: no employer of record for the engagement on 2026-12-12". CORRECTION (20 Dec, after counting): 489 distinct timecards, each warned once per sweep (469 + 489 warnings, spread evenly over both sweeps, about 1.7 per second), so the same timecards fail and are retried every 15 min. Their dates run 17 Oct to 12 Dec (mostly 14 Nov and 12 Dec), so my first guess 'seeded LT- week 6-12 Dec' is NOT supported; whose timecards they are is unknown. Successful pricing is not logged, so the share of the 272-288 s spent on them is unknown. Not verified: ask dev which projects these belong to, why failed ones are retried each sweep, and sweep length without them. A real environment with proper data might have a short sweep. (2) One Celery warning at 12:30:35 "drift 271 s, clocks may be out of sync": same moment the sweep ended, most likely the worker heartbeat delayed by the blocked slot, not a real clock problem (not verified).
Limits NOT changed. No other WARNING/ERROR in the window.
Open: ask dev whether sweep length is due to the unpriceable seeded timecards (and if yes, whether we should give those timecards an employer or exclude them - data change, user OK needed); whether real environment runs the sweep on the same single-slot worker; 10-user run; 2 h trial.

## Re-run after the employer-of-record date was changed (20 Dec 2026, 13:14:30-13:40:00 IST, 5 users, mix 5, LOCAL_03, main PC dev mode)
User changed the employer-of-record start date on the main PC to 1 Jan 2026 (was 20 Dec 2026; I did not see the setting, taken from the user). Same command as the 12:23 run (STAGGER 40, user's Chrome closed, precheck 0 FAIL), `results/20261220-131430-mixed-load-local03` (log extract with the sweep lines saved there as `reports-worker-log-extract.txt`; log times UTC, +5:30 = IST).
Exit 99, 2 report limits crossed (was 3 at 12:23 and 5 on 19 Dec): invoice register 1 of 6 not ready after 120 s (p95 1m32s), check register p95 27.0 s (limit 11.4; ready but slow). Margin 5.0 s, GL journal 4.1 s, outstanding checks 4.1 s held. Rest held: pages 246/246, payroll calculate 73/73 (p95 11.3 s), timecard entry 14/14 (MON p95 4.9, TUE 5.4 s), browser requests failed 79 of 220,217.
Server log: hot_cost_sweep still blocks the single reports slot: ended 13:16:04 after 300.5 s (started about 13:11, before the run); 13:26:03-13:29:28 = 205.7 s (earlier run: 272 / 288 s); third started 13:41:05 (after the run). Reports requested during 13:26-13:29 waited and ran together right after (13:29:29-13:29:34, 0.7-3.8 s each); no report ran inside the sweep. Reports themselves 0.7-3.8 s.
HOT_COST warnings: 533 in this window, 267 distinct timecards (earlier run: 958 / 489). All 2026-12-12 warnings are gone; the rest are dated 17 Oct-28 Nov (344 of them 14 Nov). So the date change cleared the Dec timecards; the Oct/Nov ones still fail (not verified why or whose they are).
Conclusion so far: the employer-of-record date was part of the sweep's work (about half of the failing timecards, sweep 272-288 s -> 206 s in the one complete sweep seen), but it is not the whole cause: the sweep still takes 3-5 min and still blocks user reports. One complete sweep only, so the 206 s is a single sample. Limits NOT changed.
Open: ask dev why the sweep takes minutes with the remaining 267 failing timecards (and why failed ones are retried every sweep), whether the sweep should run on a separate worker from user reports; the Oct/Nov timecards' owner; then the 10-user run.

## Seed rebuilt as one plan-driven script (20 Dec 2026, scripts written and tested OFFLINE only, nothing created in any app)
Written for the day a real environment is approved: `seed/seed_all.py --plan seed/plan.<env>.json` builds everything from a plan file (copy `seed/plan.example.json`). Steps: users > runs > big > lock > files. Each step calls the old script and resumes, so a stopped run is started again.
- New: `seed_all.py` (orchestrator), `seed_lock.py` (extra worked week per project for lock-invoice, writes `data/lockruns.local.json`, original saved in `data/backup-lock/`), `capture_template.py` (ids of another database), `plan.example.json`.
- Changed: `seed_a.py` (API addresses from `seed/envs.local.json`, per-env template, dates from `LT_*` env vars, `LT_LOAD_PASSWORD` override), `seed_runs.py` and `seed_big.py` (same dates; `seed_big --index 1..4` for a 2nd..5th project of the same size, for R-steps made of many projects). Old command lines behave as before.
- Safety: without `--yes` or `--dry-run` it refuses. `--check-plan` reads only the plan (no network). Plan checks: Sunday..Saturday periods, pay date after the period, entry / copy / lock weeks all different, never more per-user projects than logins.
- Found while reading: `seed_runs.py` writes `week_start` = the worked week into `data/timecards.local.json`; the copy flow needs the empty week after it (13 Dec, decision of 19 Dec). Re-running seed_runs alone would undo that. `seed_all.py` step `files` re-applies copy week = period start + 7 days. The "copy-flow data for 5+ users" item in the older notes looks already covered (10 projects, own worker and empty 13 Dec week each); not re-verified in the app.
- Tested: plan check (good plan + 5 bad plans), command building, the files step on a COPY of the real timecards file. NOT tested: any step against an app, `capture_template.py` (the GET address is assumed), a second environment. Lock period 20-26 Dec in the example is a placeholder: confirm no timecards exist there before use (the lock step cannot see existing days).
- R-steps are not in the example plan: add `{"workers": W, "projects": P}` under `big` once the client says if the 400+ paycheck run is one project or many.
- Not covered: banking "Build file" data (needs locked run + Issue payments + Settle now + second-role approval), cleanup of workers / runs (untested), year-of-data (skipped by decision).

## Preflight and verify commands, more plan files, one bug fixed (20 Dec 2026, tested against a MOCK API only; nothing created in any app)
- `python seed/seed_all.py --plan <plan> --preflight` (read-only, BEFORE seeding): plan check, API reachable, admin login (1 login call), then the app's own `/openapi.json` is read and every call the seed makes is checked against it (address + method exists, every field we send is known, no required field missing). Also: load users vs manifest (a manifest that does not match the database is a FAIL: wrong folder), employer of record, engagement template, data-file targets, dates. Each line PASS / WARN / FAIL / SKIP; exit 1 on any FAIL.
- `--verify` (read-only, AFTER seeding): manifest and `data/*.local.json` against the plan (counts, names, copy / entry / lock weeks, run ids), load users exist and are active, every run answers on `/payroll-runs/<id>/status`, one sample engagement has the intended terms and template ids (only if `GET /engagements/<id>` is in the API description).
- Not checked on purpose: load-user passwords (5 wrong = 60 min lock), template ids inside the database and an empty lock week (cannot be read without creating data). The canary run covers them.
- New plan files: `plan.canary.example.json` (smallest plan touching every step, for the first real seed on a new environment), `plan.bigsteps.example.json` (B1-B3 + R1-R3 as one project each; many-project R-steps still depend on the client's answer). Plan check now also rejects the same big size listed twice.
- Bug fixed: `seed_a.py --projects N` created N MORE projects on every rerun; it now means total wanted and creates only the missing ones. `seed_big --index` SSN offset changed to 9 per index (0..9) so projects of the same size never share an SSN; two sizes with the same `workers % 99` are rejected (SSN area clash).
- Tested with a mock API (good case, app requires an extra field, endpoint missing, users exist but manifest empty, past pay date, SSN clash, six tampered items in verify): all reported as expected. NOT tested against a real app. Mock files were kept out of the project folder.
- Banking "Build file" seed is NOT built: it needs a locked run, Issue payments, Settle now and a second-role approval, and I do not know those API addresses. Not guessed.

## R-steps decided: many projects; lock week confirmed empty (20 Dec 2026, user answers)
- Client's 400+ paychecks were spread over DIFFERENT projects (user's answer). In PayDay a payroll run belongs to one project (`POST /payroll-runs` takes `project_id`), so an R-step is N runs calculated around the same time, not one big run. B-steps (175 / 250 / 300 workers, one project) stay as they are.
- `seed/plan.bigsteps.example.json` now seeds a pool of 32 projects x 25 workers (`LT-Big-0025`, `LT-Big-0025-1` ... `-31`): R1 450 paychecks = first 18 projects, R2 600 = first 24, R3 800 = all 32. 25 = the client's average workers per project; the project counts are OUR division of the paycheck numbers, not client figures. About 60 min to seed on local03 timing (4.6 s per worker).
- `seed_big.py --index` limit now depends on the size (SSN group digits: up to 90 projects of 25 workers, 6 of 175, 4 of 800); `seed_all.py` rejects a plan that does not fit.
- Lock week 20-26 Dec: user checked on screen, it is empty (so the placeholder warning in the earlier entry is cleared for that week).
- Open: no flow yet that starts many runs at once; the robot PC cannot run 18-32 browsers (7 Chrome users crashed the main PC earlier), so the trigger design needs the user's decision.

## B-step flow `big-run` built (20 Dec 2026; checked with `k6 inspect` only, NOT run against the app)
- `flows/big-run.js`, flow name `big-run`, uses `data/bigprojects.local.json` (made by `seed/seed_big.py`). Default pass, repeatable and locks nothing: open the big run page (`big_run_<workers>` page time) > Calculate timed until the run shows Calculated (`big_step_ms{step:calculate, kind:first|re, workers:<n>}`, `big_step_ok`) > reload the calculated run (`big_run_<workers>_calculated`). `kind` is read from the button text before the click: "Calculate" = first calculation of a new run, "Re-Calculate" = later ones. They are reported separately because the first one is much slower (91 s vs 9 s seen on a small run; 150 s for 175 workers once).
- `-BigLock` (run.ps1) / `-e BIG_LOCK=1`: the lock-invoice cycle on the big project (Draft run for the period or create one > Calculate > Lock > Generate Invoice > Void), metrics `biglock_step_ms{step}`, `biglock_step_ok`, `biglock_cycle_ok`. Each pass leaves a Voided run + a draft invoice that cannot be deleted: ask first, about 5 passes per step. `lock-invoice.js` now takes an optional metric set (default unchanged), so big-project times are not judged by the small-project `lockinv_*` limits.
- Pick the size with `-BigWorkers 175` (or `-e BIG_WORKERS=175`); without it every project in the file is used, user k takes project k. Give-up time for a calculation: `-e BIG_CALC_LIMIT_MIN` (default 15 min).
- Example (1 pass, 1 user): `.\run.ps1 -Profile check -Flow big-run -BigWorkers 175 -UsersFile users-10.local.json`. Run it 3 times before anything else (CLAUDE.md rule for new flows).
- NO limits yet: `config/thresholds.js` is untouched. The B1 "within 10 min" is still only a proposal, and limits need the 3 one-user passes first (and the user's OK). The first run of a freshly seeded run is `first`, every later pass is `re`: seed fresh runs when a `first` number is wanted.
- Not in the flow: reports on the big run (no selectors known; the reports flow works per month), banking. The big projects are open to the PAYMASTER roles, so the `users-10.local.json` logins can open them (assumed from seed_big.py, not checked on screen).
- Not done: `baseline.py` / `hourly.py` do not list the new metrics yet (add `big_step_ms: step` when a baseline is made).

## Seed tested end to end against a MOCK API; four faults found and fixed (20 Dec 2026; nothing created in any real app)
Test = a scratch copy of the seed folder, a mock API that accepts every create call and refuses what a real app would (duplicate SSN, duplicate timecard day, second run for a period, wrong field set), and the real `seed_all.py --yes` run as a subprocess (script kept outside the project folder). Plan: 3 users, 4 projects, 3 per-user projects x 2 workers, big 5 x 1 and 25 x 3, lock 2 x 1 = 86 workers, 440 timecard days, 7 runs.
- First seed: exactly the planned counts. Rerun: no write call at all, counts unchanged, `--verify` exit 0. Seed bodies match the preflight contract (no field differences).
- FOUND AND FIXED: (1) a project left half-built by a stopped run was never finished, yet got its run (project short of workers, only `--verify` noticed); (2) a worker whose timecard days failed never got them back, and `--verify` still passed; (3) a rerun with `calculate: true` calculated the big run again every time (now once, recorded as `calculated` in the manifest); (4) a stop between creating a big project and opening it to the roles lost the project's record (now `roles_set`).
- How: `seed_a.build_worker()` (one worker = worker > engagement > 5 days) writes every step to the manifest at once; engagement records now carry `days: [1..5]`. Manifests of the older seed (no `days`) are taken as complete: the new code does not re-create them, `--verify` says SKIP for their days. `seed_runs.py` and `seed_big.py` use it. `--verify` now FAILs when a worker misses days.
- Crash cases checked (server error on worker 4, on timecard days after 12 and after 200): each resumes to the exact planned counts, verify exit 0. A lost day record is caught by verify.
- Still NOT proven: anything about the real app (field acceptance, ids, the real error codes). A stop that kills the process (power loss) between the API call and the manifest write can still leave one worker, engagement or day that the manifest does not know: a rerun then fails loudly on the duplicate (never silently).
- New note for dev / ops: `DEV-NOTE-load-environment-request.md` (environment, monitoring, login limit, permission to create data, clean-up, API docs, employer of record, banking calls). Footprint of the full plan in it: 11 users, 1 client, 55 projects, 1,575 workers, about 7,900 timecard days, 45 runs; figures computed from the plan files.

## R-step flow `r-step` built and tested against a MOCK web page (20 Dec 2026; the real app was not involved)
- `flows/r-step.js`, flow name `r-step`, summary script `rstep.py`. N small projects (25 workers each, the many-project pool of `seed/plan.bigsteps.example.json`) are calculated around the same time. A few users (browsers) share the N runs (user k takes runs k, k+users, ...). At one wall-clock moment (`-RSync` seconds after the start, default 60, so all logins are done): FIRE = open each own run and click Calculate, one after the other, without waiting; COLLECT = go round the own runs until each shows Calculated, timing every run from its click.
- Command (one pass; repeat the command for more passes, the clicks are aligned only on the first pass): `.\run.ps1 -Profile check -Flow r-step -Vus 3 -RRuns 18 -UsersFile users-10.local.json -Samples`, then `python rstep.py results\<folder>`. R1 = `-RRuns 18`, R2 = 24, R3 = 32. 3 browsers is a suggestion (5 users ran on the robot PC; each user must have its own login).
- Metrics, all tagged `runs:<N>`: `r_calc_ms{kind=first|re}` (one run, click until Calculated, resolution = one polling round), `r_calc_ok`, `r_fire_ms` (first to last click of a user), `r_batch_ms` (per user, first click to last run done). `rstep.py` gives per size: runs ok, median / p95 / slowest per kind, and the time of the WHOLE STEP (earliest first click to latest last-run-done, derived from the batch samples). Pages are timed as `page_load_ms{page:r_run_page}`.
- `first` needs runs never calculated: freshly seeded runs give `first` on the first pass, `re` after. Nothing is locked or invoiced. On the dev setup the payroll worker is `--pool=solo` (one task at a time), so the runs queue: the queue is what the step shows; a real environment may run them in parallel.
- Mock test (headless Chrome, k6 browser, local mock page with login, run page and a one-at-a-time calculation queue of 2 s): 2 users, 6 runs: all 6 ok, fire 2 s per user, per-run median 7.1 s / slowest 12.3 s, whole step 13 s (6 x 2 s = 12 s expected). `big-run` on the mock: first pass tagged `first`, second `re`. The mock page does not refresh itself, so `big-run` measured 31.7 s for a 2 s calculation (its 30 s reload); the real page refreshes itself (real calculates read 6-10 s), `r-step` reloads every round and is not affected.
- NO limits (`config/thresholds.js` untouched; the R1 / B1 "10 min" is still only a proposal). Not proven on the real app: that leaving a run page right after the click does not cancel the calculation (the click is only left after "Queued / Calculating" was seen, i.e. after the server answered), the button texts, the `users-10` logins' access to the pool projects.
- Also fixed on the way: a `data/bigprojects.local.json` without projects of the wanted size now stops the run with a clear message instead of running with nothing.

## Tests kept in the repo, run-day checklist, summary scripts know the new metrics (20 Dec 2026)
- `tests/test_seed_mock.py` (19 checks, about 30 s) and `tests/test_flows_mock_web.py` (8 checks, about 2 min, headless Chrome, skipped without k6): the two mock tests that found the four seed faults, now with pass / fail assertions, temp folders and no hard-coded paths; they never touch PayDay or `data/*.local.json`. `tests/README.md` says what they prove and what not. Mutation check: putting the old "`--projects` creates N more every run" line back makes 6 checks fail; file restored (no diff to the commit). Rerun both after every change to `seed/`, `main.js`, `flows/`, `lib/`.
- `RUN-DAY-CHECKLIST.md`: the ordered list for the first run on the real environment (what dev must give, config, template + preflight, canary, full seed with `--only` steps and `--verify`, baseline, every run command with the ask-first points, after each run). Found while writing it: the seed does NOT write `data/users-10.local.json` / `data/approver.local.json`; on a new environment the user makes them.
- `baseline.py` and `hourly.py` now group by several tags (a metric can name a tuple of tags) and know `big_step_ms` (step/kind/workers), `biglock_*`, `r_calc_ms` (runs/kind), `r_fire_ms`, `r_batch_ms`, and the matching ok-rates. Tested on the mock samples from a scratch copy (the real `data/baseline.local.json` was not touched).

## Code review of the last three commits, fixes (20 Dec 2026)
Review (medium, diff only) gave 10 findings; each was checked against the code before acting. Fixed, each with a test that FAILS on the old code (old files swapped back in for one run, then restored):
- `timecard-copy` early exits (week already has days, no Copy button, week not reached, page not opened) added NO sample, and k6 passes a rate threshold over zero samples (tested: `rate>0.99` with 0 samples = pass). They now record a failed pass. Same gap closed in `payroll-calc` (page does not open) and `big-run`. NOT covered by a test: no mock screen for the timecard page; `timecard-copy` was only code-read.
- `r-step` / `big-run` counted a run as calculated at once when no Queued / Calculating was seen after the click (the old r-step recorded `r_calc_ok = 1` for a swallowed click). Now not timed, counted as failed, with a warning. NOT changed: the existing `payroll-calc` flow has the same pattern; its 1-user baseline was built on it, so changing it needs a new baseline and the user's OK.
- `r-step`: step clock now starts at the first click (was: before opening the first page); `r_fire_ms` = first to last click. New `r_sync_ok`: a user logged in more than 5 s after the sync moment is recorded as not aligned, `rstep.py` prints a WARNING. (The STAGGER-in-R-step claim of the review is not true for `-Flow r-step`: STAGGER only applies to mixed runs; the mock test lined up.)
- Preflight `find_op` matched any path that merely ENDED with the wanted address (`/clients/{id}/projects` for `/projects`); now nested routes are skipped, shortest prefix wins. The mock API description lists a decoy nested route first.
- `seed_big` recorded `calculated` for any finished status (also FAILED / errors); now only a clean finish. A paged `/users` answer `{items, total}` is unwrapped in `seed_a.py` and `seed_check.py` (first page only).
- Left as they are: (9) a stop between a created timecard day and its manifest write can repeat that day on resume; the real app's reaction to a duplicate day is unknown (loud error or a second row), see "Still NOT proven" above. (6) Python 3.12 here parses timestamps ending in `Z`; only older Python would not. (8) the p95 formulas of `hourly.py`, `rstep.py` and k6 differ slightly for small samples.
- Tests: `tests/test_seed_mock.py` 24 checks, `tests/test_flows_mock_web.py` 12 checks, all pass.

## Two checks added to the run-day checklist; duplicate-day probe script (20 Dec 2026, user OK)
- `RUN-DAY-CHECKLIST.md` step 4: duplicate-day probe on the canary (STOP-AND-ASK): `seed/probe_duplicate_day.py --plan <plan> [--yes]` posts the first worker's Monday a second time and says what the app answered; then the screen shows if the day is stored once or twice. Needed because a seed stopped at the wrong moment can repeat a day on resume and we do not know if the real app refuses it (loud) or stores it twice (silent). Without `--yes` it posts nothing. Tested on the mock only (dry run posts nothing; `--yes` against a refusing mock says REFUSED); `tests/test_seed_mock.py` now 26 checks.
- Step 8: after every run with `payroll-calc`, read `payroll_calc_ms` min from `summary.json`: on LOCAL_03 the smallest of 14 summaries was 3,214 ms; under 1,000 ms would suspect an instant false OK (the flow's pattern "Queued never seen" is kept because its baseline was built on it).

## Audit of the older flows for silent passes (20 Dec 2026)
Follow-up to the code review: every flow was read for early exits that record no sample (k6 passes a rate threshold over zero samples, tested). `read-only` and `admin-browse` only open pages through `timed()`, which records every open: nothing to fix. Fixed (each exit now records a FAILED sample, so the ok-rate means something):
- `timecard-entry` (IN the mix, threshold `timecard_entry_ok` rate>0.99): no entry week, page not opened, week not reached, week already has days -> failed sample tagged `day:not_tried`.
- `reports`: reports page does not open -> a failed `report_ok` for each report. `search`: list does not open, or no row to take a search word from -> failed `search_ok`. `banking`: page does not open -> failed `banking_tab_ok` for each tab. (These three have no ok-rate threshold yet; the sample makes the future limit and the baseline rates honest.) `lock-invoice`: early exits now count in `lockinv_cycle_ok`.
- Test: `tests/test_flows_mock_web.py` section "pages that do not open": six flows in parallel against a mock where the page is missing or empty; each must leave only failed samples. Against the pre-fix flows all six left NO sample at all. Whole test 18 checks, all pass (about 5 min). `timecard-copy`, which was only code-read before, is now covered too. NOT covered: the `lock-invoice` cycle-rate change.

## Hand-over files refreshed (20 Dec 2026)
- `CLAUDE.md` section 5 rewritten as "Status at 20 Dec 2026" (done / not done), big-project line, `seed/envs.local.json` note, file-list pointers (commit 80379be).
- `LOAD-TEST-PLAN-v2.md`: section 5 now records the client's answer (400+ paychecks = different projects; R = many runs, pool 32 x 25; R1/R2/R3 = 18/24/32 runs), section 8 has a status line, section 7 notes the open report ok-rate limit. Numbers and limits themselves unchanged.
- `SETUP-NEW-DEVICE.md`: notes on `seed/envs.local.json`, no manifest on a fresh clone (do not seed from there), the `big-run` / `r-step` commands, the mock tests, and a pointer to `RUN-DAY-CHECKLIST.md`.
- State at end of day: nothing new has run against a real app; seed orchestrator, `big-run`, `r-step` are mock-tested only; main PC was unreachable. Next: when the main PC is up, follow `RUN-DAY-CHECKLIST.md` (preflight, canary, duplicate-day probe), then seed 250/300 + pool with the user's OK.

## Measure-only default and the HTML report (21 Dec 2026)
- `run.ps1` is now **measure-only**: it records every step time (samples.json, or series.json.gz for soak) and does NOT judge pass/fail. Add `-Judge` to get the old pass/fail against `config\thresholds.js`. `-NoThresholds` / `-Samples` still work (no-ops).
- At the end of every run `report.py` writes `<result folder>\LOAD-TEST-REPORT.html` (per-step n/min/median/p95/max, ok share, top-10 slowest, hourly view for runs over 1.5 h). The old limits show only as a reference column.
- One report for a whole test session: `python report.py --all` (writes `results\LOAD-TEST-REPORT.html`, with a run comparison), or list the folders: `python report.py <folder1> <folder2> ...`.
- Server CPU/memory/DB numbers are not measured by the test: type them into the notes box at the end of the report (from dev/ops monitor).
- Step-timer check 21 Dec 2026: every step time now carries an `ok` tag (true/false). `report.py` keeps failed attempts (timeouts, error pages) out of the step times and lists them in their own column. Timecard-entry time now stops when the save is seen (before our fixed 3 s pause), so it reads about 3 s lower than the 19 Dec baseline. Search times are split match / nomatch in the report.
