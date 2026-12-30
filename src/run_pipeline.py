from datetime import datetime, timezone
from pathlib import Path
import json
import uuid
import duckdb
import pandas as pd

from checks_dq import run_dq_checks
from reconcile import run_reconciliation

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "warehouse.duckdb"


def compute_drift_metrics(con: duckdb.DuckDBPyConnection, source_table: str = "orders_source") -> dict:
    stats = con.execute(f"""
        SELECT
            COUNT(*) AS row_count,
            AVG(amount) AS avg_amount,
            MEDIAN(amount) AS median_amount,
            SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END)::DOUBLE / NULLIF(COUNT(*), 0) AS completed_ratio
        FROM {source_table}
    """).fetchdf().iloc[0].to_dict()

    prev = con.execute("""
        SELECT src_rows, src_sum
        FROM dq_run_history
        ORDER BY run_ts DESC
        LIMIT 1
    """).fetchdf()

    if prev.empty:
        row_delta_pct = 0.0
        sum_delta_pct = 0.0
    else:
        prev_rows = float(prev.loc[0, "src_rows"] or 0)
        prev_sum = float(prev.loc[0, "src_sum"] or 0)
        cur_sum = float(
            con.execute(f"SELECT COALESCE(SUM(amount), 0) FROM {source_table}").fetchone()[0]
        )
        row_delta_pct = ((stats["row_count"] - prev_rows) / prev_rows * 100.0) if prev_rows else 0.0
        sum_delta_pct = ((cur_sum - prev_sum) / prev_sum * 100.0) if prev_sum else 0.0

    return {
        "row_count": int(stats["row_count"]),
        "avg_amount": round(float(stats["avg_amount"] or 0), 2),
        "median_amount": round(float(stats["median_amount"] or 0), 2),
        "completed_ratio": round(float(stats["completed_ratio"] or 0), 4),
        "row_delta_pct_vs_prev": round(row_delta_pct, 2),
        "sum_delta_pct_vs_prev": round(sum_delta_pct, 2),
    }


def main() -> None:
    run_id = str(uuid.uuid4())[:8]
    run_ts = datetime.now(timezone.utc).isoformat()

    dq_df = run_dq_checks(DB_PATH, "orders_source")
    rec = run_reconciliation(DB_PATH, "orders_source", "orders_target")
    summary = rec["summary"].iloc[0].to_dict()

    with duckdb.connect(str(DB_PATH)) as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS dq_run_history (
                run_id VARCHAR,
                run_ts VARCHAR,
                source_table VARCHAR,
                target_table VARCHAR,
                src_rows BIGINT,
                tgt_rows BIGINT,
                src_sum DOUBLE,
                tgt_sum DOUBLE,
                missing_in_target BIGINT,
                extra_in_target BIGINT,
                amount_mismatches BIGINT,
                failed_checks BIGINT,
                overall_status VARCHAR,
                drift_json VARCHAR
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS dq_check_results (
                run_id VARCHAR,
                run_ts VARCHAR,
                check_name VARCHAR,
                table_name VARCHAR,
                severity VARCHAR,
                failed_rows BIGINT,
                status VARCHAR
            )
        """)

        drift = compute_drift_metrics(con, "orders_source")
        failed_checks = int((dq_df["status"] == "FAIL").sum())

        if any(
            (r["status"] == "FAIL" and r["severity"] == "CRITICAL") for _, r in dq_df.iterrows()
        ):
            overall_status = "FAIL"
        elif failed_checks > 0 or int(summary["amount_mismatches"]) > 0:
            overall_status = "WARN"
        else:
            overall_status = "PASS"

        run_row = pd.DataFrame([{
            "run_id": run_id,
            "run_ts": run_ts,
            "source_table": "orders_source",
            "target_table": "orders_target",
            "src_rows": int(summary["src_rows"]),
            "tgt_rows": int(summary["tgt_rows"]),
            "src_sum": float(summary["src_sum"]),
            "tgt_sum": float(summary["tgt_sum"]),
            "missing_in_target": int(summary["missing_in_target"]),
            "extra_in_target": int(summary["extra_in_target"]),
            "amount_mismatches": int(summary["amount_mismatches"]),
            "failed_checks": failed_checks,
            "overall_status": overall_status,
            "drift_json": json.dumps(drift),
        }])
        con.execute("INSERT INTO dq_run_history SELECT * FROM run_row")

        checks_to_save = dq_df[["check_name", "table_name", "severity", "failed_rows", "status"]].copy()
        checks_to_save.insert(0, "run_ts", run_ts)
        checks_to_save.insert(0, "run_id", run_id)
        con.execute("INSERT INTO dq_check_results SELECT * FROM checks_to_save")

        history_preview = con.execute("""
            SELECT run_id, overall_status, failed_checks, missing_in_target, amount_mismatches, drift_json
            FROM dq_run_history
            ORDER BY run_ts DESC
            LIMIT 3
        """).fetchdf()
        print(history_preview.to_string(index=False))


if __name__ == "__main__":
    main()