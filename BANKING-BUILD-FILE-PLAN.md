# Banking "Build file" step: plan (14 Dec 2026, nothing built or run yet)

Source: the 8 Dec Phase C/D script `pw/tests/recheck_old/test_zz_l03_bank_phaseC_1208.py` and my notes of what was seen on screen (LOCAL_03 and TEST).

## The chain the flow must follow (one pass)
| # | Step (screen) | Who | Timed as | Notes from 8 Dec |
|---|---|---|---|---|
| 1 | Run is LOCKED (payroll run > Lock Run) | admin | not timed here | The direct-deposit method is fixed at lock time. |
| 2 | Run > Payments tab > Disbursement account > **Issue payments** | admin / paymaster | `bank_step_ms{issue}` | Payments are then "screened in the background" (fraud review). |
| 3 | Banking > Held payments: **Release** the held ones | a DIFFERENT person than the one who changed the bank account | `bank_step_ms{release}` | Only if the screening holds an entry (FS2 / FS10 seen). |
| 4 | Banking > Today > **Build file** | admin | `bank_step_ms{build}` | Greyed out ("0 entries ready") until step 2/3 are done. Status "Built, awaiting approval". |
| 5 | File page > **Approve** | a SECOND person (Paymaster Admin) | `bank_step_ms{approve}` | The app refuses approval by the builder. |
| 6 | File page > **Download** (+ Mark transmitted) | admin | `bank_step_ms{download}` | Gives a .ach file (NACHA). |
| 7 | Banking > Today > **Settle now** | admin | `bank_step_ms{settle}` | Toast "Settled: N files ..." in about 3.5 s with 1 user. |

Result after step 7: the run shows "Paid" and "No Actions Available". **A pass uses up one locked run and cannot be repeated on it.**

## What it needs before it can run
1. **Locked runs with direct-deposit workers**, one per pass (2 for the baseline, more for a real run). They come from the same pool as the lock-invoice flow, and every pass uses them up for good.
2. **Bank setup on the target environment:** a bank profile and **sender profile with ACH on**, a funded client (funding account), and a bank account on each worker. On LOCAL_03 on 8 Dec there was no sender profile and ACH was off; check before relying on it.
3. **Two logins with the right rights:** one to build, a different one to approve (Paymaster Admin worked on 8 Dec). The 3 new Paymaster users may not be allowed to approve; this is not verified.
4. **A data window:** the app shows a file cut-off ("Direct-deposit file due ... 2:00 PM PT"). Pick runs whose pay date is still ahead.

## How to add it to the load test
- New flow `flows/banking-build.js`, named `banking-build` in `run.ps1` and `main.js`. It is **not** part of the 5-user mix (the client makes one direct-deposit file a day, so it never runs in parallel).
- It reads its runs from `data/bankruns.local.json` (run link + worker), like lockruns.
- A second login for the approval is passed in the data file (`approver`).
- Self-checks: stop with a clear message if "Build file" is greyed out (0 entries), if the run is not locked, or if the approver is refused.
- Metrics: `bank_step_ms{step}`, `bank_step_ok{step}`, `bank_cycle_ok`.
- Baseline: 1 user, 2 passes (uses 2 runs). Real run: once, on its own, after the 5-user tests.

## Risks
- Each pass spends a locked run for good (no unlock), so the number of passes is limited by the runs prepared.
- Steps 3 and 5 depend on a second person; if the same account is used the app refuses it.
- The fraud screening runs in the background: step 4 may need a wait before entries appear.

## Questions for the user
1. OK to use up 2 to 3 locked runs for the baseline and the run?
2. Does LOCAL_03 need the sender profile and ACH setup again (a settings change), or is it still there?
3. Which login approves the file? Can a qa-loadtest Paymaster approve, or only Paymaster Admin?

## Answers checked 14 Dec (code + 8 Dec logs, no screen check yet)
- **Approver:** the approve call needs `ach:approve`. Only PAYDAY_ADMIN and PAYMASTER_ADMIN have it (`core/permissions.py`); PAYMASTER does not (it has `ach:generate` only, no approve, no transmit). The approver must be a different user than the builder (`ach_files.py`). So: builder = admin, approver = Paymaster Admin. The qa-loadtest Paymaster users can build but not approve or transmit.
- **Bank setup:** on 8 Dec Phase B set up the bank profile, a PAYDAY sender profile and a funding account for client CLT001774 (QA Larelocs Fresh one); the full chain then ran (built, approved, downloaded, settled). The load-test data client is CLT001775 (QA Larelocs Fresh five): at 10:45 on 8 Dec it had NO funding account. So a client-level setting (funding account, plus worker bank accounts) is probably needed there; the global bank and sender setup is probably still in place. Verify on screen when the PC is free.
