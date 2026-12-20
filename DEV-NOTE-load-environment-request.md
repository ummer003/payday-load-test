# Request to dev / ops: an environment for the PayDay load test

From QA. We have prepared and run the load test on a developer PC (LOCAL_03 data, dev mode). To produce numbers the client can rely on, we need a proper environment and some answers. Nothing will be run against the shared TEST environment, and nothing will be created anywhere, until you approve.

## What the test is
- Real Chrome windows drive the screens (k6 browser mode), logging in as test users. The load itself uses screens only; a seed script creates the test data through the API.
- Client numbers we model: about 150 active clients, 500 workers paid per period, average 25 / maximum 175 workers per project, one payroll run and one direct-deposit file per day, peak mix 3 users calculating or entering timecards and 2 viewing reports.
- Steps: 5 users (today's usage), 10 users (headroom), 15 users (optional stress); soaks of 8 h at 5 users and 4 h at 10 users; one big project of 175 / 250 / 300 workers; and 18 / 24 / 32 projects calculated around the same time (the client's 400+ paychecks are spread over different projects).
- Pass/fail per screen: 1-user baseline x 3 (floor 2 s), errors under 1 %.
- Results we give back: numbers per step, slow screens, app defects found, and a server-size view. You record CPU / memory / DB on the server side; we record test results.

## What we need from you
1. **An environment for the load test**, and approval to load it. Its frontend and API addresses, and confirmation that our test PC may reach it and that load traffic from it is allowed (no WAF or rate limit blocking it).
2. **Same version as production?** Is it the production build and production-like configuration (workers, queues, database size)? Our numbers so far come from a dev-mode PC (Vite dev server, uvicorn `--reload`, one process, app + database + workers on one 8 GB machine).
3. **Monitoring.** CPU, memory and database metrics during our runs, and who reads them. Which time windows suit you (a 5-user run is about 25 minutes; soaks are hours)?
4. **Login limit.** The server allows 5 logins per minute per account. What is this setting on that environment, and can it be raised for the test accounts? (One account per virtual user is the rule we follow.)
5. **Permission to create test data there**, and an admin account to do it with. Everything we create is tagged (`LT-` for clients, projects and workers; `qa-loadtest-` for users, created without welcome mail).
6. **Clean-up.** How can runs and invoices be deleted, if at all? Is the load database disposable or resettable? Each lock-invoice pass leaves one Voided run and one draft invoice (about 5 passes per step); we cannot remove them. Our clean-up script removes `LT-` projects and clients and inactivates the users; deleting workers and runs is untested.
7. **API docs.** Is `/openapi.json` (or `/docs`) switched on there? Our pre-check reads it to confirm the seed's calls match that version before we create anything.
8. **Employer of record.** The seed needs exactly one active payroll-company employer whose name starts with "PayDay", and employer-of-record dates that cover the pay periods we use. Which employer should we use?
9. **Banking "Build file".** We cannot test it yet: it needs a locked run, Issue payments, Settle now and a second-role approval, and we do not know the API calls behind those steps. Can you share them, or tell us which user roles and which settings we need?
10. **The `hot_cost_sweep` finding** (see `DEV-NOTE-hot-cost-sweep.md`): does that environment run the reports worker with one slot, and the sweep on the same worker?

## What we will create (full plan)
Roughly, in one environment, built by the seed script with a plan file (it can be reviewed first):

| Item | Count |
|---|---|
| Load users (+ one approver) | 10 (+1) |
| Client | 1 |
| Projects (20 per-user / test, 3 big, 32 small "many-project" pool) | 55 |
| Workers (50 per-user, 175 + 250 + 300 big, 800 pool) | 1,575 |
| Timecard days | about 7,900 |
| Payroll runs (unlocked, pay date 30 Dec 2026) | 45 |

Seeding takes about two hours (about 4.6 s per worker on the developer PC; yours may differ). We would first create a small canary set (1 user, 1 project, 2 workers, one 5-worker project, 1 calculated run), check it on screen, and only then the rest.

## Caveats
- The test dates (pay periods in Dec 2026 / Jan 2027) are settings in the plan; tell us if the environment has date restrictions or closed periods.
- We have not tested the seed against any environment other than the developer PC; the first run on yours is the canary.
- Test logins and passwords are not in this note and are not shared outside the test folder.
