# API test results: Cash Management

All tests were executed through the FastAPI application (`httpx.AsyncClient` over `ASGITransport`) or by calling the services directly. Each runs in a database transaction that is rolled back afterwards (`backend/tests/conftest.py`). No production data was used.

Base path: `/api/v1/tenants/accounting/cash-control`. Test files: `backend/tests/test_cash_qa.py` (QA-*), `test_cash_control.py`, `test_cash_tills.py`.

Executed on 6 December 2026 (local). Result for every row: **PASS**.

| ID | Module | Scenario | Expected | Actual | Result | Evidence |
|---|---|---|---|---|---|---|
| QA-API-001 | Auth | 11 GET endpoints and POST /deposits called without a token | 401/403 on every one | 401/403 on every one | PASS | `test_qa_api_001_every_cash_endpoint_needs_a_signed_in_user` |
| QA-API-002 | Validation | Negative amount, 3 decimal places, short client key, negative opening cash, empty till name, unknown report | 422 (schema) | 422 | PASS | `test_qa_api_002_requests_are_validated` |
| QA-API-002 | Validation | Unknown batch key, no cash chosen, start date after end date | 422 with a business message | 422 with "Unknown collection batch", "Choose the cash collections", "start date" | PASS | same |
| QA-API-003 | Response shape | `/collections`, `/dashboard`, `/tills/overview` | `success`, `data.items/total/page/page_size/summary`; money as 2-decimal strings | As expected (`"5000.00"`) | PASS | `test_qa_api_003_responses_have_the_documented_shape` |
| QA-API-004 | Roles | Cashier lists collections | Only their own cash (4,000) | 4,000 | PASS | `test_qa_api_004_roles_and_branches_are_enforced_by_the_server` |
| QA-API-004 | Roles | Cashier changes the retention policy | 403 | 403 | PASS | same |
| QA-API-004 | Roles | Cashier posts a manual journal (`/accounting/transactions`) | 403: banking own cash opens only the cash endpoints | 403 | PASS | same |
| QA-API-004 | Branches | Musanze cashier opens or deposits Kigali cash | 404 / 403 | 404 / 403 | PASS | same |
| QA-API-004 | Branches | Kigali manager sees Kigali only; finance (no branch) sees all | 4,000 / 11,000 | 4,000 / 11,000 | PASS | same |
| QA-API-005 | Tenants | Another business reads collections, a deposit and a till, and closes the till | Empty list, 404, 404, 404 | As expected | PASS | `test_qa_api_005_another_business_sees_nothing` |
| QA-API-006 | Tills | Open (201); a second open till for the same cashier | 409 | 409 | PASS | `test_qa_api_006_till_open_sell_close_review_acknowledge_over_http` |
| QA-API-006 | Tills | Close short by 500 without a reason, then with one | 422 "short by 500.00", then 200 with variance −500 and pending review | As expected | PASS | same |
| QA-API-006 | Approvals | Cashier approves their own till; manager rejects without a comment; manager approves | 403; 422; 200 approved | As expected | PASS | same |
| QA-API-006 | Handover | Manager acknowledges cash addressed to finance; finance acknowledges | 403; 200 acknowledged | As expected | PASS | same |
| QA-API-007 | Idempotency | Same deposit POSTed twice | Same id; one deposit row; one journal | As expected | PASS | `test_qa_api_007_double_submits_record_once` |
| CC-01..15 | Undeposited funds | Partial and full deposits, retention, review, clarification and rejection, self-approval 403, escalation, overdue, reversal and reopen, new cash after a closed case, pending counts, comment threshold, picker deduplication, finance confirmation, branch limits, cash counts | See test names | All passed | PASS | `test_cash_control.py` (15 tests) |
| TL-01..04 | Tills | Full chain from till to bank, closing difference and review, cash-in and drops with disputes, one open till per cashier, retries, branch limits | See test names | All passed | PASS | `test_cash_tills.py` (4 tests) |

## Not executed

| ID | Area | Status | Why |
|---|---|---|---|
| QA-API-X1 | Truly concurrent requests (two deposits racing for the same cash in separate transactions) | BLOCKED | The test harness keeps every test inside one rolled-back transaction, so two real parallel transactions can't run without writing to the development database. The protection is a per-business advisory lock plus row locks (`ReportingRepository.lock_tenant`, `SELECT … FOR UPDATE`), and sequential retries are tested (QA-API-007). |
| QA-API-X2 | Network failure part-way through a deposit with a slip and evidence | BLOCKED | Not simulated. The deposit itself is one database transaction; the slip and evidence uploads are separate requests made inside the same frontend save, so a failed upload leaves the deposit recorded without its file (it can be attached later). |
