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
