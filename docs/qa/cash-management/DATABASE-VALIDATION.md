# Database validation: Cash Management

Executed against the development Postgres schema at head (`e5b1c7d3a9f2`) inside a rolled-back transaction.

| ID | Check | Expected | Actual | Result | Evidence |
|---|---|---|---|---|---|
| QA-DB-001a | Money columns on the 9 cash tables | `numeric(14,2)` | All `numeric(14,2)` | PASS | `test_qa_db_001_schema_constraints_and_precision` (reads `information_schema.columns`) |
| QA-DB-001b | `tenant_id` on every cash table | NOT NULL | No nullable `tenant_id` | PASS | same |
| QA-DB-001c | Foreign keys: allocation→payment and →deposit, deposit→journal and →handover, movement→session, session→cashier, review→case | Present | All present | PASS | same (`information_schema.key_column_usage`) |
| QA-DB-001d | Duplicate prevention | Unique client key per business on deposits and movements; unique (deposit, payment) allocation; one open till per cashier | All 4 indexes present | PASS | same (`pg_indexes`) |
| QA-DB-002 | Rollback on refusal (over-deposit, missing retention, too-short "Other" explanation) | No deposit, allocation or journal written | 0 deposits, 0 allocations, bank balance 0 | PASS | `test_qa_db_002_a_refused_deposit_writes_nothing` |
| QA-DB-003 | Audit history | `cash.till_open`, `cash.deposit`, `cash.case_approve`, `cash.till_close`, `transaction.post` rows | All present | PASS | `test_qa_db_003_every_action_leaves_an_audit_record` |
| QA-DB-004 | Append-only case history (events and reviews kept; original explanation unchanged) | Kept | Kept | PASS | `test_b_c_d_partial_deposit_independent_review_and_closing`, `test_k_new_cash_after_a_case_needs_its_own_explanation` |
| QA-DB-005 | Reversal link | The reversing journal's `reversal_of_id` points to the original | Set | PASS | `test_e_f_g_i_retries_overdeposits_overdue_and_traceable_reversal`, `test_qa_acc_002_…` |
| QA-DB-006 | Business-day dates for tills (Africa/Kigali on a UTC database) | 01:30 local belongs to the local day | Correct after fix BUG-001 | PASS (after fix) | `test_qa_bug_001_till_date_filters_use_the_business_day_not_utc` |

## Migrations

- `a9c4e2f7b1d3` (undeposited funds), `d2e8f4a6b9c1` (case coverage, review and deposit progress, reversal link) and `e5b1c7d3a9f2` (tills and movements) all applied cleanly on the development database.
- The test harness re-applies any pending migration inside each test transaction, and the full suite ran on that schema.
- Every migration has a downgrade. The downgrades were read but **not executed** (BLOCKED: running them would change the shared development database).
