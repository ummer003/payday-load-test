# Reports wait behind `maintenance.hot_cost_sweep` on the single reports worker

From QA load test, LOCAL_03, 19-20 Dec 2026. Numbers are from `README.md` of the load-test folder.

## What we saw
During 5-user load runs, some reports stayed "Queued" for 2+ minutes. The reports themselves run in 0.7-3.8 s (6.4 s at most). They wait for the worker.

## Evidence
- The reports worker runs `--pool=solo` on the queues `reports`, `reports_ledger` and `maintenance`, so it handles one task at a time.
- `maintenance.hot_cost_sweep` runs every 15 minutes and holds that worker for 3-5 minutes. The worker log shows these sweeps:
  - 12:26:03-12:30:35, 272 s
  - 12:41:04-12:45:52, 288 s
  - 13:11-13:16:04, 300 s
  - 13:26:03-13:29:28, 206 s
- No report task ran inside a sweep. Everything queued ran within seconds after it ended. Every report that missed its 120 s limit was requested inside a sweep window.
- Results: 5 report limits crossed on 19 Dec, 3 on the first 20 Dec run, 2 on the rerun. The longest wait was 294 s.
- Everything else held: pages, payroll calculate (p95 about 10 s), timecard entry.

## A second finding in the same sweep
The sweep logs `[HOT_COST] ... could not be priced: WH_CERTIFICATES_ENGINE NO_EMPLOYER: no employer of record for the engagement on <date>`.
- First run: 958 warnings for 489 distinct timecards, so each failing timecard is retried on every sweep.
- We changed the employer-of-record start date to 1 Jan 2026. Warnings dropped to 533 for 267 timecards: all the December ones are gone, only Oct-Nov dated ones are left. The sweep got shorter but still takes minutes.
- We do not know whose timecards these are, or what share of the sweep time they use.

## Questions for dev
1. Why does the sweep take minutes? Is it the failing timecards, or the volume?
2. Why are timecards that fail pricing retried on every sweep?
3. Should `hot_cost_sweep` run on its own worker or queue, away from user reports?
4. Does the target load environment run the reports worker with one slot, and the sweep on the same worker?
5. Does the client's real peak (about 2 users viewing reports while others calculate) hit this? Any report requested during a sweep waits for it.

## Caveats
- All measured on a dev-mode main PC: uvicorn `--reload`, one process, app, DB and workers on one 8 GB machine. A production setup may differ, which is why questions 1 and 4 matter.
- No test limits were changed to hide this.
- Logs: `results/20261220-122337-mixed-load-local03` and `results/20261220-131430-mixed-load-local03` (`reports-worker-log-extract.txt`). Log times are UTC, +5:30 for IST.
- Not verified against the raw logs when this note was written (taken from the README entries).
