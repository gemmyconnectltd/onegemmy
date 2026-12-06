# Report validation: Cash Management

Each report's figures were compared with sums taken directly from the source tables (`sales_order_payments`, `cash_deposits`) and with ledger balances.

| ID | Report | Check | Expected | Actual | Result | Evidence |
|---|---|---|---|---|---|---|
| QA-REP-001a | Cash collections by branch | Σ collected = Σ cash payments | 15,000 = 15,000 | Equal | PASS | `test_qa_rep_001_report_totals_match_the_source_records` |
| QA-REP-001b | Cash collections by branch | Σ deposited = Σ confirmed deposits | 11,000 | 11,000 | PASS | same |
| QA-REP-001c | Cash collections by branch | Σ undeposited = collected − deposited = Cash on Hand | 4,000 | 4,000 | PASS | same |
| QA-REP-001d | Cashier accountability | Per cashier undeposited | 2,000 / 2,000 | As expected | PASS | same |
| QA-REP-001e | Undeposited funds by reason & aging | Total held; reason filter; branch filter | 4,000; 2,000 (security); 0 (Musanze) | As expected | PASS | same |
| QA-REP-001f | Deposit history | Row count, amount, branch filter | 2 rows, 11,000; 1 row for Musanze | As expected | PASS | same |
| QA-REP-001g | Retention approval history | Latest decision | "submitted" | As expected | PASS | same |
| QA-REP-002a | Till sessions | 2 sessions; cashier filter | 2; 1 | As expected | PASS | `test_qa_rep_002_till_and_handover_reports_and_pagination` |
| QA-REP-002b | Till closing variances | Only the session with a difference | T2 | T2 | PASS | same |
| QA-REP-002c | Cash handover history | 2 handovers to the safe, both waiting | As expected | As expected | PASS | same |
| QA-REP-002d | Cash collections register | Pagination (page size 1 → total 2, page 2 has 1 row); future start date → 0 | As expected | As expected | PASS | same |
| QA-REP-003 | Cash reconciliation | System balance = branch Cash on Hand; variance = counted − books (−200); report lists it; books unchanged | As expected | As expected | PASS | `test_qa_rep_003_cash_reconciliation_report_matches_the_count` |
| QA-REP-004 | General Ledger | Posted debits = credits | Balanced | Balanced | PASS | `test_qa_acc_003_…` |
| QA-REP-005 | Trial Balance | Debits = credits | Balanced | Balanced | PASS | `test_qa_acc_001_…`, `test_qa_acc_002_…`, `test_qa_acc_003_…` |
| QA-REP-006 | Overdue in aging | Overdue amount 1,000; escalated after 2 days | As expected | As expected | PASS | `test_e_f_g_i_…` |
| QA-REP-007 | Export (CSV) | Commas, quotes and line breaks escaped; every row kept | As expected | As expected | PASS | `frontend/tests/cash-plan.test.cjs` (QA-FE-004) |

## Not executed

| ID | Report | Status | Why |
|---|---|---|---|
| QA-REP-X1 | Print layout of every report | BLOCKED | Printing opens a browser window; there is no browser test infrastructure (see the QA report). |
| QA-REP-X2 | Bank deposit reconciliation against a bank statement | NOT IMPLEMENTED | Deposits are confirmed by finance one by one, and Accounting has its own balance reconciliation. There is no import or matching of bank statement lines. |
| QA-REP-X3 | Server-side export files for cash reports | NOT IMPLEMENTED | Cash reports export as CSV generated in the browser from the rows on screen (tested in QA-FE-004); there is no server-generated XLSX or PDF. |
