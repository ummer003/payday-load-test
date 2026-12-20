# Setting up the load-test robot on a new computer

Read `CLAUDE.md` first (goal, decisions, rules). This file is the practical checklist for a computer that has never run this test.
Written 19 Dec 2026, refreshed 20 Dec 2026 (new seed, `big-run` / `r-step` flows, tests, run-day checklist). Nothing here has been run on a second computer yet, so treat every step as unverified until it passes, and report what actually happens.

## 0. Ask the user these first (do not guess)
1. Which operating system is this computer? The scripts (`run.ps1`, `precheck.ps1`, `baseline.ps1`) are **Windows PowerShell**. On Mac/Linux they will not run as they are (see section 5).
2. How much RAM and how many CPU cores? Each Chrome user needs about 0.8 GB (the precheck wants 1.5 GB + 0.8 GB per user free). 5 users ~ 5.5 GB free, 10 users ~ 9.5 GB free. The first machine (8 GB RAM, 4 cores) crashed at 7 users.
3. Is it connected to the same network as the main PC (the one running the app)? Wired or Wi-Fi? (Wi-Fi adds delay to every measured time; note it in the results.)
4. What is the main PC's current IP address? (`ipconfig` on the main PC; it was `10.195.117.34` on 19 Dec 2026 and can change.)
5. Can this computer stay on, awake and plugged in for 4-8 hours (soak runs)?

## 1. Software this computer needs
| Needed | Used for | How |
|---|---|---|
| **k6 v2.4.0 or newer** | runs the test. The browser module is built in, no extension needed | Windows: `winget install k6 --source winget`, or the MSI from https://grafana.com/docs/k6/latest/set-up/install-k6/ . Check: `k6 version` |
| **Google Chrome** | the browser k6 drives. k6 finds it by itself; if not: `setx K6_BROWSER_EXECUTABLE_PATH "C:\Program Files\Google\Chrome\Application\chrome.exe"` and open a NEW terminal | https://www.google.com/chrome/ |
| **PowerShell** | the `.ps1` scripts. Windows 10/11 already has Windows PowerShell 5.1 | built in |
| **Python 3.10+** | `baseline.py` (standard library only) and the seed scripts | https://www.python.org/downloads/ (tick "Add to PATH"). Check: `python --version` |
| **Python package `requests`** | the seed scripts only (`seed/seed_a.py`, `seed_runs.py`, `seed_big.py`, `cleanup_a.py`) | `pip install requests` |
| Claude Code | this assistant | already installed if you are reading this |

Not needed: Node.js, Playwright, Git, Docker, the PayDay source code, a database.

If PowerShell says "running scripts is disabled on this system" (execution policy):
- run each script as `powershell -ExecutionPolicy Bypass -File .\run.ps1 -Profile check ...`, or
- in the current window only: `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` (affects nothing after the window closes).
Do not change the machine-wide policy without asking the user.

## 2. What to copy from the main PC (and what not)
**If you got this folder from GitHub (https://github.com/ummer003/payday-load-test):** the repository has everything EXCEPT `data\*.local.json`, `seed\manifest.*.json`, logs and `results\` (real test logins and database ids are kept out of git on purpose). The user must copy the `data\*.local.json` files by hand from the main PC (`D:\Payday_QA\08_Automation\load-test\data\`) into this folder's `data\`; see `data\README.md`. Never commit them.
Copy the whole `D:\Payday_QA\08_Automation\load-test` folder, **including `data\`** (it is not in git and holds the logins and the run/worker links the flows need), but:
- **skip `results\`** (141 MB of old runs; a new one is created on first run) and `__pycache__\`;
- `seed\manifest.local03.json` and `seed\*.log` are optional (they are the seed history; keep them if you may run `cleanup_a.py` from here).
Do NOT expect to find on the new computer, and do not try to recreate:
- `D:\Payday_QA\08_Automation\pw\` (the Playwright automation) and `d:\payday-documentation\.env` (admin login). The four scripts in `setup\` (`l03_*.py`) need both and the app on `localhost`, so they only run on the main PC. They are one-time data builders, already run; ignore them here.
- The main PC's Claude memory. Everything you need is in `CLAUDE.md`, `README.md`, `LOAD-TEST-PLAN-v2.md` and this file.
Also not in git, and needed on a robot PC that will seed or verify: `seed\envs.local.json` (git-ignored; maps the environment name, e.g. `local03`, to the main PC's backend address like `http://<IP>:8000/api/v1`; without it the seed scripts talk to `localhost`) and your own `seed\plan.*.json` copies of the example plans. `config\environments.js` is also edited per computer (section 4) and is deliberately not committed.
A fresh clone has NO `seed\manifest.<env>.json`. Running `seed_all.py --yes` from a PC without the manifest would create the data a second time, so never do it without asking the user.
The passwords in `data\*.local.json` are real test logins: keep the files in this folder only, do not paste them into chat or other files.

## 3. Check the folder after copying (read-only)
```powershell
cd <where you put it>\load-test
dir data            # expect: users.local.json (5 logins, 1st = admin), users-10.local.json, approver.local.json, runs.local.json,
                    #         timecards.local.json, lockruns.local.json, bigprojects.local.json, baseline.local.json, setup-state.local.json
k6 version
python --version
```
If any of those data files is missing, stop and ask the user to copy it. Do not recreate them: they hold ids that exist only in the main PC's database.

## 4. Make the app reachable and point the robot at it
1. The user starts the app on the main PC for network access: see `MAIN-PC-START-FOR-LAN.md`. You cannot do this from here.
2. From this computer, check (replace `<IP>`):
   ```powershell
   Test-NetConnection <IP> -Port 8080
   Test-NetConnection <IP> -Port 8000
   curl.exe -s -o NUL -w "%{http_code}" http://<IP>:8080
   curl.exe -s -o NUL -w "%{http_code}" http://<IP>:8000/docs
   ```
   Both ports must say `TcpTestSucceeded : True` and the pages must answer 200. If not: same network? main PC firewall rule? app started with `--host`? (details in `MAIN-PC-START-FOR-LAN.md`).
3. Open `http://<IP>:8080` in Chrome on this computer and sign in once with one load user (do this once only: 5 sign-ins per minute per account). If the screen loads but sign-in or data fails, check the browser console for CORS errors.
4. **Point `local03` at the main PC (recommended; edit only this computer's copy).** In `config/environments.js` change the address of the existing entry, keep the name `local03`:
   ```js
   local03: { name: 'LOCAL_03 (app on main PC over LAN)', baseUrl: 'http://<IP>:8080', allowed: true },
   ```
   Why keep the name: every data file (`runs.local.json`, `timecards.local.json`, ...) is labelled `target: local03`, and `precheck.ps1` FAILs when the label differs from the target you run. Keeping `local03` means no mismatch and no `-Target` flag is needed. (A new name such as `lan` would trigger that FAIL; only use it if the user prefers, and then ask how to handle the data-file labels. Never edit data files silently.)
   `precheck.ps1` reads that file with a regular expression, so keep the one-line format `key: { name: '...', baseUrl: '...', allowed: true },`.
5. Seeding from this computer (only if the user asks): in `seed/seed_a.py` change the `local03` address in `APIS` to `http://<IP>:8000/api/v1` (same idea, keep the name, so the existing `seed/manifest.local03.json` is still used). Prefer to seed on the main PC.
6. Commands below use the default target, so no `-Target` is needed.

## 5. Running
```powershell
.\precheck.ps1 -Vus 5 -Flow mixed          # read-only ready check
.\run.ps1 -Profile check -Flow mixed -UsersFile users-10.local.json    # 1 user per flow, dry run
$env:STAGGER = "40"; .\run.ps1 -Profile load -Flow mixed -Vus 5 -UsersFile users-10.local.json
```
- Precheck notes: it always WARNs about `node` processes because Claude Code itself runs on node; that one warning is expected. Free-RAM and CPU checks are the robot computer's.
- Reports are in `results\<time>-<flow>-<profile>-<target>\report.html` + `summary.json`.
- Big-project and many-run steps (ask the user first; see `RUN-DAY-CHECKLIST.md` for the order): `.\run.ps1 -Flow big-run -BigWorkers 175 ...` (add `-BigLock` for the lock-invoice cycle, which leaves records) and `.\run.ps1 -Flow r-step -RRuns 18 -RSync 60 ...`; summary with `python rstep.py`. They need the data from `seed\plan.bigsteps.example.json` (250/300 workers and the 32 x 25 pool are not seeded yet).
- After changing anything in `seed\`, `main.js`, `flows\` or `lib\`, run the mock tests (`tests\README.md`): `python tests\test_seed_mock.py` (about 30 s) and `python tests\test_flows_mock_web.py` (about 5 min; needs k6).
- **Mac/Linux:** the `.ps1` files will not run. The equivalent is: set `K6_BROWSER_HEADLESS=true`, `K6_WEB_DASHBOARD=true`, `K6_WEB_DASHBOARD_EXPORT=<out>/report.html`, `K6_BROWSER_EXECUTABLE_PATH=<chrome>`, then
  `k6 run -e PROFILE=check -e TARGET=local03 -e FLOW=mixed -e USERS_FILE=users-10.local.json -e OUT_DIR=<out> --summary-export <out>/summary.json main.js` (see `run.ps1` for the optional `-e VUS`, `-e DURATION`, `-e MIX`, `-e STAGGER`). `baseline.py` works on any OS. Ask the user before building a Mac/Linux runner; it is a change to the folder.

## 6. Things that depend on the date (check before any run)
Today's records were prepared in Dec 2026 and are date-bound:
- Payroll runs in `runs.local.json`: pay date **30 Dec 2026**. After that date, a new run for a past pay date may be refused by the app (QA once logged a "run with a past pay date fails" finding; re-check on screen before trusting). If the test is run after 30 Dec, tell the user: new runs / seed data are needed.
- Timecard flows: copy weeks 20 and 27 Dec 2026, entry week 3-9 Jan 2027 (`timecards.local.json`). The flow refuses to enter if the target week already has days.
- The reports flow uses day 1-10 of the **current** month, so what it finds depends on the month the run happens in.
- Seeded timecards are for 6-12 Dec 2026.

## 7. While a run is on (the main PC is the server)
- The main PC's CPU, memory and database are what the test loads. Ask the user to watch Task Manager there (CPU, memory, `python`, `postgres`, `celery`) or note the values at the start, middle and end; put them in the results note. You cannot see them from here.
- The app needs all of these running on the main PC: API, **PayDay Celery** worker (payroll), **Reports Worker**, **Celery Beat**, frontend. If reports stay "Queued" forever, first ask whether the Reports Worker window is running. If payroll calculation stays "Queued", check the PayDay Celery window.
- Ask the user to paste the main PC's API and worker window output if you need to see server errors.
- Keep this computer awake (sleep/hibernate off, plugged in), close other heavy apps, and do not use its Chrome during a run.
- Don't run two load tests at the same time against the same data.

## 8. Caveats to put in every result note (they affect how far the numbers can be trusted)
- The main PC runs the app in **development mode**: Vite dev server for the frontend (unbundled, not a production build) and `uvicorn` (the start steps use `--reload` and one process). The real server has different settings. Numbers show relative behaviour and the main PC's limit, not production. Ask the user whether to use a production build (`npm run build` + preview) and no `--reload` for the long soaks; do not decide this alone.
- The robot and the app talk over the LAN (Wi-Fi adds delay).
- The main PC runs everything (API, workers, Postgres, Redis): all share its CPU and RAM.
- Backend runs in UTC (`TZ=UTC`), robot results are stamped in the robot's local time.

## 9. First run on a new computer (in this order, stop at the first problem)
1. Section 3 checks pass. 2. Section 4 network checks pass and one manual sign-in works.
3. `.\precheck.ps1 -Vus 5` shows no FAIL.
4. `.\run.ps1 -Profile check -Flow read-only` (1 user, one pass). Compare with the 10 Dec result in README (login ~9 s, other pages 2.7-5.4 s).
5. Then the 1-user mixed dry run, then the 1-user baseline (`.\baseline.ps1`, about 40 min, **includes lock-invoice which leaves Voided runs + draft invoices: ask the user before running it**), then the 5-user run.
After each step, tell the user the result in plain words before going on.
For anything beyond the 5-user run (seeding the big projects, B/R steps, 10 users, soaks) follow `RUN-DAY-CHECKLIST.md`; it has the STOP-AND-ASK points. Current status: `CLAUDE.md` section 5.
