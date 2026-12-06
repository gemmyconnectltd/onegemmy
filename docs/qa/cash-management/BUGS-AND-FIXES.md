# Bugs and fixes: Cash Management QA

Every defect below was reproduced by an automated test, fixed, and retested.

| ID | Severity | Module | Problem | Root cause | Fix | Regression test | Retest |
|---|---|---|---|---|---|---|---|
| BUG-001 | Medium | Till Management: lists, reports, overview | A till opened between 00:00 and 02:00 in Kigali was filtered and reported under the previous day. The "differences this month" figure could also miss or include the wrong sessions. | Session and movement date filters used `date(opened_at)` / `date(created_at)`, which is the date in the **database's** time zone (UTC in production), not the business's own time zone. | Filters now use `date(timezone(<business zone>, …))`, the same rule as the rest of Cash Management (`cash_tills.sessions`, `cash_tills.movements`). | `test_qa_bug_001_till_date_filters_use_the_business_day_not_utc`. It forces a UTC database session and also asserts the old expression returns the wrong day. | Fails with the old filter restored, passes with the fix (both executed) |
| BUG-002 | Medium | Deposits | A deposit could be dated before the cash it banks was collected. The ledger then showed the bank up and Cash on Hand down on days before the sale. | The deposit date was checked only against the future, never against the collection dates. | A deposit date earlier than the earliest business day of the chosen collections is refused, with a message naming both dates (`cash_control.create_deposit`). | `test_qa_bug_002_cash_cannot_be_deposited_before_it_was_collected` | Failed before the fix ("DID NOT RAISE"); passes after |
| BUG-003 | Low (hardening) | Tills × Deposits | A deposit's time came from the database clock while till sessions use the application clock. Any skew between the two could leave a deposit made during a shift out of the till's expected cash. | Mixed clocks: the deposit's `created_at` was the database default `now()`. | Deposits and cash movements are stamped with the application clock, the same as till open and close times. | `test_qa_acc_001_…`, `test_qa_db_003_…` (the cashier deposits during an open till; the till's expected cash agrees with Cash on Hand) | Pass |

## Test mistakes found and corrected (not product defects)

| Test | What was wrong | Correction |
|---|---|---|
| QA-API-002, QA-API-006 | Expected HTTP 400 for business-rule refusals | This application returns 422 for all validation errors (`app/core/exceptions.py: ValidationError`). The tests now assert 422 plus the message. |
| QA-ACC-002 | Posted only the cash payout of a refund, so revenue was never reversed | Uses the real `create_return_transaction` (revenue reversed, then cash paid out). |
| `test_cash_tills.py` fixture | The fixture's finance user lacked "record deposits", which the built-in Finance Manager role has | Fixture matches the real role. |

## Unresolved items

These are limits, not failing tests.

| ID | Severity | Item | Recommendation |
|---|---|---|---|
| OPEN-01 | Medium | **Refund attribution:** a cash refund counts against the till of the person recorded as processing the return (`processed_by`). If a manager approves the refund of cash the cashier paid out, it lands in the manager's till, not the cashier's. | Record who paid the refund at the till, or attribute approved cash refunds to the sale's branch till. |
| OPEN-02 | Medium | **Expense attribution:** cash expenses count against a till only when the cashier recorded them in Expenses. Cash paid from a till but recorded by someone else is not attributed to that till. | Let a till "cash out" link to the expense it paid. |
| OPEN-03 | Medium (scale) | **Slow lists at volume:** retention-case lists and batch lists run one query per case or batch. Fine at current volumes, but slow with thousands of open cases. | Batch the per-case totals into one grouped query. |
| OPEN-04 | Low | **Colleague emails:** the till people picker shows the email addresses of colleagues in the cashier's branches. | Show names only to cashiers. |
| OPEN-05 | Low | **Drafts counted as pending:** "Pending approval" includes cases still in draft (waiting for evidence). | Decide whether drafts should count. |
| OPEN-06 | — | **Bank statement reconciliation:** there is no import or matching of bank statement lines (NOT IMPLEMENTED). | Separate feature. |
