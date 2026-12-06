# Regression test results

All results below are from actual runs on 6 December 2026 against the local development database. Each database test runs in a rolled-back transaction.

## Backend (pytest)

| Run | Command | Result |
|---|---|---|
| Full suite, after the fixes | `pytest -q -p no:warnings -rs` | **1,098 passed, 7 skipped** in 9 min 05 s |
| Cash Management suites, final code | `pytest tests/test_cash_control.py tests/test_cash_tills.py tests/test_cash_qa.py` | **37 passed** |
| Lint on changed backend code | `ruff check app/modules/accounting tests/test_cash_*.py` | Clean |

The 7 skipped tests are `tests/test_ai_live.py`, live AI provider tests that only run when `AI_PROVIDER` and its API key are set. They have nothing to do with cash.

The full suite started before one test edit: forcing a UTC session in `test_qa_bug_001` and asserting the root cause. The 37 cash tests were rerun after that edit, and all passed.

### Proof that the regression tests catch the defects

| Test | Old behaviour | Fixed behaviour |
|---|---|---|
| `test_qa_bug_001_till_date_filters_use_the_business_day_not_utc` | **Failed** with the old filter temporarily restored | Passed |
| `test_qa_bug_002_cash_cannot_be_deposited_before_it_was_collected` | **Failed** before the fix ("DID NOT RAISE") | Passed |
| `test_qa_acc_001_…`, `test_qa_db_003_…` (clock hardening, BUG-003) | Failed before the fix (deposit missing from the till's expected cash) | Passed |

### Related modules confirmed unaffected (all in the full suite)

POS and sales (checkout, split payments, returns), expenses, debts, accounting statements, trial balance and general ledger exports, branch pricing, inventory, access control, feature management, billing, reporting dashboards, and route coverage (`test_feature_route_coverage.py`).

## Frontend

| Run | Command | Result |
|---|---|---|
| Unit tests | `node --test tests/*.test.cjs` | **114 passed, 0 failed** (includes 4 new: QA-FE-001 to 004) |
| Type check | `tsc --noEmit -p .` | Clean |
| Lint | `eslint src/components/cash src/app/(erp)/cash-management src/lib/cashPlan.ts` | Clean (one older warning elsewhere in `src/lib/api/hooks.ts`) |
| Design system | `npm run design:check` | Passed |

## Not run

| Area | Status | Reason |
|---|---|---|
| Browser end-to-end tests | BLOCKED | No Playwright or Cypress setup in the repository; the dev server's demo sign-in did not work in this session |
| Frontend component tests | BLOCKED | No component test runner (jsdom / Testing Library) |
| Truly concurrent database transactions | BLOCKED | The test harness is one rolled-back transaction per test; protection is by advisory and row locks (see API-TEST-RESULTS.md) |
| Migration downgrades | BLOCKED | Would alter the shared development database |
