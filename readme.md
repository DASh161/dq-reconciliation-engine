orders_source / orders_target (CSV / DuckDB)
        │
        ├──► checks_dq.py (nulls, duplicates, business rules)
        ├──► reconcile.py (row/sum diffs, missing/orphan keys, amount drift)
        │
        ▼
run_pipeline.py (drift metrics + overall PASS/WARN/FAIL)
        │
        ├──► DuckDB: dq_run_history & dq_check_results
        ├──► reports/latest_alert.md
        └──► dashboard.py (Streamlit KPIs, check breakdown, trend chart)


## Dashboard Preview
![Streamlit DQ Dashboard](reports/dashboard.png)