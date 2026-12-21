# Payday Load Test Plan v2 (18 Dec 2026)

Status: PROPOSAL. Every number marked **[decide]** needs your OK (or client/dev input) before we build on it.
Replaces the placeholder "20 users: 8/6/4/2" mix. Based on client answers of 14 Dec and your decision of 18 Dec (5 users, then 10; bigger projects than the client's maximum).

## 1. Goals
1. Capable: normal client day (5 users) and 2x headroom (10 users) work without errors or slow screens.
2. Size the production server: record CPU / memory / DB under each step (dev must monitor).
3. Keeps working: one working day (8 h) without slowing down, on a database that holds a year or more of data.
4. Big projects: biggest project the client has (175 workers, 400+ paychecks) and clearly more than that.

## 2. What the client does today (the baseline for all numbers)
| Item | Client figure | Source |
|---|---|---|
| Active clients | ~150 | 14 Dec answers |
| New projects per year | 751+ | 14 Dec |
| Workers paid per pay period / per day | ~500 / ~100 | 14 Dec |
| Average / max workers per project | 25 / 175 | 14 Dec |
| Payroll runs per day | 1 (largest 400+ paychecks) | 14 Dec |
| Direct deposit files per day | 1 | 14 Dec |
| Timecards per week | ~500 (busiest Mon-Wed, 9-17 PT) | 14 Dec |
| Logins | 5, all online 9-17 PT | 14 Dec |
| Peak mix | 3 calculating / entering timecards, 2 reports / viewing | 14 Dec |

## 3. Users (concurrency)
| Step | Users | Mix (payroll-calc / timecard-entry / reports / browse+search) | Purpose |
|---|---|---|---|
| S1 Normal | 5 | 2 / 1 / 1 / 1 (already in config/mix.js) | what the client does today |
| S2 Headroom | 10 | 3 / 3 / 2 / 2 | the client's request: double the users |
| S3 Stress (optional) | 15 | 5 / 4 / 3 / 3 | find where it starts to slow down; not a pass/fail |

Plus 1 approver login (Paymaster Admin) for the banking flow, and the admin. Total accounts needed: 10 load users + 1 approver + 1 admin = **12**. Today we have 5 -> **7 to create** through the seed script (names qa-loadtest-4 ... qa-loadtest-10, qa-loadtest-approver).
- Rules from the backend: login limit 5/min per account, so 1 login per virtual user and wait 1+ min between reruns on the same logins.
- Each load user needs its own project access (Paymaster is project-scoped) and its **own run / timecard week** so two users never edit the same run. 10 users -> 10 payroll runs + 10 timecard weeks (today we have 5 runs).
- Mode **[decide]**: browser mode for 10 users needs a machine with 16 GB+ RAM (this PC struggled at 7). Options: (a) bigger machine, browser mode, screen only; (b) k6 request-level mode for S2/S3 (needs your OK, breaks screen-only rule); (c) hybrid: request-level load plus 2-3 real browser users timing what a person sees. Recommendation: (a) for S1/S2 if a machine is available, otherwise (c).

## 4. Data volume (the seed)
**DECISION 18 Dec: the year-of-data seed is SKIPPED (not part of this test). The big-project test in section 5 STAYS.** Section 4 below is kept only as a reference for a later round. The small per-user seed (seed_a.py + seed_runs.py) and the big-project seed (to build) are what we use.
Target = one year of the client's data **plus about 30 %**, so the test still holds after the first year.
| Item | Client / year | Seed target | Note |
|---|---|---|---|
| Clients | 150 | **200** | |
| Projects | 751+ | **1,000** | |
| Workers (people in the system) | unknown [ask client] | **2,000** | assumption: ~4x the 500 paid per period |
| Timecards (weeks) | ~26,000 (500 x 52) | **35,000** | |
| Paychecks / payroll runs | ~25,000 / ~250 (1 a day) | **33,000 / 325** | |
| Invoices | follows runs | ~325 | |
| Users | 5 | 12 load accounts | |

Seed in steps, re-measure at each, so we see the effect of data and not only users:
`25 % -> 50 % -> 100 % (year) -> 130 % (target)`. A 1-user baseline after each step; the S1 run on the 100 % and 130 % data.
Seed route (API only, no bulk import in the app): POST /users, /clients, /workers, /projects, /engagements, /timecards + days, /payroll-runs. Schemas not read yet = first task. Seed must be re-runnable and have a cleanup (tag all records "LT-").
Sizes are for a **load environment** that dev agrees to (not the shared TEST data).

## 5. Big-project test (the main risk) - IN SCOPE
Client maximum today: 175 workers on one project, 400+ paychecks in one run. We test the maximum and then beyond.
| Step | Workers on project | Paychecks in the run | Why |
|---|---|---|---|
| B1 | **175** | 175 | client's biggest project |
| B2 | **250** | 250 | ~1.4x biggest project |
| B3 | **300** | 300 | ~1.7x, growth room |
| R1 | many projects | **450** | client's biggest run (400+) rounded up |
| R2 | many projects | **600** | 1.5x biggest run |
| R3 | many projects | **800** | ~2x, stress; not pass/fail |
**DECIDED 20 Dec (client answer): the client's 400+ paychecks are spread over DIFFERENT projects.** A payroll run belongs to one project, so an R-step = many runs (one per project) calculated around the same time by a few browsers. Pool: 32 projects x 25 workers (25 = client average; the split is ours). R1 = 18 runs, R2 = 24 runs, R3 = 32 runs. B-steps = one project with 175 / 250 / 300 workers. Flows: `big-run` (B), `r-step` (R). Seed plan: `seed/plan.bigsteps.example.json`.
Per step measure (1 user alone first): calculate, open the run, lock, generate invoice + PDF, payroll register / journal reports, check print, DD (ACH) file build.
Then repeat B2 and R1 **while S1 users work in the background** (real day: big run + 5 people).
Needs the seed (or a script that builds the big project: workers, engagement, timecards).

## 6. Duration
| Run | Users | Length | Notes |
|---|---|---|---|
| Smoke | 1-2 | 10 min | after any change |
| Soak trial | 5 | 2 h | find leaks before the long one |
| Working-day soak | 5 | **8 h** (9-17 PT shape) | think-time on, no lock-invoice, on 100 % data |
| Headroom | 10 | **4 h** | on 100 % data; then 1 h on 130 % |
| Stress (optional) | 15 | 1 h | |
| Ramp | all steps | ramp up over 5 min, 30 s pause between passes (already in main.js) | |
Banking-build: single user, 2-3 locked runs (you agreed), not in the mix.
Lock-invoice: separate runs only (it leaves voided runs and draft invoices); max ~5 passes per step.

## 7. Pass / fail limits
> **21 Dec 2026 decision:** runs are MEASURE-ONLY by default (`run.ps1`; pass/fail only with `-Judge`). The limits below are the reference and the way to judge later; the deliverable now is the measured step times and `LOAD-TEST-REPORT.html` for dev/ops. See CLAUDE.md section 5.

- Per-flow screen time: 1-user baseline (slowest) x 3, floor 2 s (agreed 11 Dec, `baseline.py`). The 5-user and 10-user steps must stay within it.
- Errors: **< 1 %** failed steps, 0 data errors (wrong totals, duplicate paychecks) **[decide]**.
- Time to calculate big run **[decide, proposal]**: B1 and R1 within 10 min, R2 within 15 min; client to confirm what is acceptable.
- Reports **[decide, proposal]** (also open: the report ok-rate limit): register / journal ready within 60 s at S1; invoice-register report stayed Queued > 120 s on 1 of 3 solo runs on 11 Dec -> app finding to retest.
- Soak: last hour times within 20 % of first hour; no growth in memory (dev monitor).
- Server numbers (CPU %, memory, DB connections) must be recorded for every run; sizing conclusion = the lowest server that holds S2 with 130 % data.

## 8. Order of work
**Status 20 Dec 2026:** steps 2-4 done on LOCAL_03 for the small seed (1-user baseline done, real thresholds applied); 5-user runs done 19-20 Dec. Built but NOT yet run on a real app: the seed orchestrator (`seed/seed_all.py`), flows `big-run` and `r-step` (mock-tested only). Not done: 250/300 + R pool seed, banking build, 10-user run, soaks, B/R steps. The ordered list for the first real run is `RUN-DAY-CHECKLIST.md`; current state is in `CLAUDE.md` section 5.
1. Dev questions (section 9) + environment for the run.
2. Read API schemas; write seed + cleanup scripts; create the 7 accounts; project access.
3. Seed 25 %; precheck; login + Paymaster check for all users; 5-user mixed dry run.
4. Baseline (1 user, per flow) on the seeded data; fill thresholds.js.
5. S1 (5 users) 2 h trial -> 8 h soak.
6. Scale seed 50 % -> 100 % -> 130 % with a baseline at each.
7. S2 (10 users) 4 h; then B1-B3, R1-R3 alone; then B2/R1 with background users.
8. Banking-build (after bank setup check of the client).
9. Report: numbers per step, server sizing, app findings.

## 9. What we need from others
| From | Question |
|---|---|
| Client | Workers in system (total)? What is the 10-user request exactly (peak or headroom)? Acceptable calculate / report waiting times? Is a run ever more than one project? |
| Dev | Load environment + monitoring (CPU/memory/DB); same code and workers as production? Login limit on the load env (RATE_LIMIT_STORAGE_URI)? Bulk user create or password set without mail? OK to seed ~35k timecards there? How to delete runs / invoices (voided ones pile up)? |
| You | Mode (a/b/c), machine with 16 GB+, confirm numbers marked [decide]. |
