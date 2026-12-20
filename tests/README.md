# Tests that need no app

Both tests use a MOCK (a small server on 127.0.0.1 started by the test itself). They never touch PayDay, never read `data/*.local.json`, and
clean up their temp folder. Exit code 0 = passed, 1 = failed. Rerun them after every change to the files they cover.

| Test | Covers | Run |
|---|---|---|
| `test_seed_mock.py` | `seed/*.py`: preflight (incl. a decoy nested route), first seed (exact counts), rerun (no write), verify, data files, paged user list, failed calculation, three kinds of stopped run, older manifests | `python tests/test_seed_mock.py` (24 checks, about 30 s) |
| `test_flows_mock_web.py` | `main.js`, `flows/r-step.js`, `flows/big-run.js`, `lib/`, `rstep.py`, and the early exits of `payroll-calc`, `timecard-copy`, `timecard-entry`, `reports`, `banking`, `search` in headless Chrome against a mock web page | `python tests/test_flows_mock_web.py` (18 checks, about 5 min; skipped if k6 is missing; `ONLY=silent` runs just the 'pages that do not open' section, about 2 min) |

Add `--keep` to keep the temp folder for a look.

What they prove: the code does what we meant (counts, resume, tags, metrics). What they cannot prove: that the REAL app accepts the data or has the
same screens and texts. For that: `seed_all.py --preflight`, the canary plan, `--verify`, and 1-user flow checks on the real environment.

A bug found by a test or a review gets a check here so it cannot come back (four seed faults and the code-review findings of 20 Dec 2026 are covered; `lock-invoice`'s cycle-rate change is not, it needs the full lock screens).
