# DQ & Reconciliation Alert — Run `57e71f7c`
- **Timestamp (UTC):** 2026-12-30T06:56:04.044392+00:00
- **Overall Status:** FAIL
- **Row Counts:** source `8,025` vs target `7,898`
- **Sums:** source `7,489,562.42` vs target `7,429,957.96`
- **Reconciliation Diffs:** missing `122`, extra `20`, amount mismatches `233`

## Failed Checks
- **null_amount** (HIGH): 41 failed rows
- **duplicate_txn_id** (HIGH): 25 failed rows
- **negative_completed_amount** (CRITICAL): 15 failed rows
- **future_txn_ts** (MEDIUM): 10 failed rows
