# Codebase QA report: Cash Management (Till Management, Undeposited Funds and connected features)

**Date:** 6 December 2026 · **Scope:** the uncommitted Cash Management work on `main`, plus the features it connects to · **Database:** local development Postgres. Every test runs in a transaction that is always rolled back; no production data was used.

## Verdict: READY AFTER FIXES

The defects found were fixed and retested, and the accounting checks pass: no double counting, revenue recorded once, ledger balanced. Before production:

1. **Browser walkthrough.** Click through the 9 Cash Management screens in a browser as owner, branch manager, cashier and finance. No browser end-to-end tests exist in the project, and the screens have only been checked by type checks, lint, the design check and logic tests.
2. **Migrations.** Apply `a9c4e2f7b1d3`, `d2e8f4a6b9c1` and `e5b1c7d3a9f2` on staging first (`./deploy.sh backend`), then production.
3. **Two attribution limits.** Decide on OPEN-01 (refund attribution) and OPEN-02 (expense attribution), or accept them as documented (BUGS-AND-FIXES.md).

## Architecture found

| Layer | What exists |
|---|---|
| Backend | FastAPI with async SQLAlchemy on Postgres. Cash Management lives under `app/modules/accounting` (`models/cash_control.py`, `service/cash_control.py`, `service/cash_tills.py`, `routes/cash_control.py`) at `/api/v1/tenants/accounting/cash-control/*`. Behind the business's Accounting feature, the module write gate (`app/core/access.py`) and service-level permission checks. |
| Ledger | The existing journal engine (`operations.journal`, `transaction.post_journal`, `reverse_journal`). Sales debit Cash on Hand (1000) for cash and Bank/MoMo for other methods; cash refunds and cash expenses credit 1000. Cash Management posts only confirmed deposits (Dr Bank / Cr Cash, type `cash_transfer`) and their reversals. |
| Subledger | Collections are the cash rows of `sales_order_payments` (no copies). Deposits are allocated to them. Retention cases cover a fixed stretch of a batch's cash. Till sessions work out expected cash from existing records. Movements record cash changing hands. |
| Frontend | Next.js 16 / React 19 at `/cash-management/*`, with components in `src/components/cash`, API and hooks in `src/lib/api/cashControl.ts` and pure logic in `src/lib/cashPlan.ts`. |
| Permissions | `cash_deposits:{read,create,approve,update}` and `banking:approve`, branch scope from the user's branches, tenant scope on every query. |

## Feature status

| Feature | Status | Notes |
|---|---|---|
| Till sessions (open, expected cash, close, difference, review) | Implemented, tested | |
| Cash in, drops, handover, acknowledgement and disputes | Implemented, tested | |
| Cash collections register and batches | Implemented, tested | |
| Deposits (partial, full, from a handover, idempotent, over-deposit blocked, pending confirmation, reversal) | Implemented, tested | BUG-002 fixed |
| Retained cash (reasons, review, clarification, independent approval, escalation, overdue, new cash → new case) | Implemented, tested | |
| Approvals inbox (cases, tills, acknowledgements, deposits, counts) | Implemented, tested (server) | |
| Reconciliation (till closings, handovers, cash counts) | Implemented, tested | |
| Bank statement reconciliation (importing and matching statement lines) | NOT IMPLEMENTED | OPEN-06 |
| Reports (9 cash reports) and CSV export | Implemented, tested | Print not tested (BLOCKED) |
| General Ledger and Trial Balance after cash flows | Existing, tested | Balanced |
| Notifications for cash events | NOT IMPLEMENTED | Activity feed and approvals badge only; no email or push |
| Audit log | Implemented, tested | |
| Duplicated functionality | None found | Deposits reuse the existing cash-transfer journal; no second cash account |
| Disconnected or dead UI | None found | Every `<Button>` in the cash screens has a handler; no placeholders, mocks or hard-coded figures |

## Tests executed

| Suite | Count | Result |
|---|---|---|
| Backend cash tests (`test_cash_control.py` 15, `test_cash_tills.py` 4, `test_cash_qa.py` 18) | 37 | 37 passed |
| Backend full regression suite | 1,105 | 1,098 passed, 7 skipped (live AI tests that need an API key), 0 failed |
| Frontend unit tests (`node --test tests/*.test.cjs`), including 4 new consistency tests | 114 | 114 passed |
| Frontend type check (`tsc --noEmit`), lint (ESLint on changed code), design check | 3 | Clean; lint shows one older warning in `hooks.ts` |
| Browser end-to-end tests | 0 | BLOCKED: no Playwright or Cypress setup in the project |
| Frontend component tests | 0 | BLOCKED: no component test runner (jsdom / Testing Library) in the project; the screen logic was moved into `src/lib/cashPlan.ts` and tested there |

## Defects

3 found and fixed (BUG-001 to BUG-003), 0 open defects, 6 open limitations (OPEN-01 to OPEN-06). See BUGS-AND-FIXES.md.

## Documents

- API-TEST-RESULTS.md: endpoints, validation, roles, tenants, idempotency
- DATABASE-VALIDATION.md: schema, constraints, precision, rollback, audit
- ACCOUNTING-VALIDATION.md: ledger entries and balances
- REPORT-VALIDATION.md: report totals against source records
- BUGS-AND-FIXES.md: defects, root causes, fixes, open items
- REGRESSION-TEST-RESULTS.md: full-suite results
