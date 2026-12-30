from pathlib import Path
import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "warehouse.duckdb"


def run_dq_checks(db_path: Path = DB_PATH, table: str = "orders_source") -> pd.DataFrame:
    with duckdb.connect(str(db_path), read_only=True) as con:
        checks = []

        def add_check(name: str, severity: str, sql_count: str, sample_sql: str):
            failed_rows = con.execute(sql_count).fetchone()[0]
            sample = con.execute(f"{sample_sql} LIMIT 5").fetchdf().to_dict(orient="records")
            checks.append({
                "check_name": name,
                "table_name": table,
                "severity": severity,
                "failed_rows": int(failed_rows),
                "status": "PASS" if failed_rows == 0 else "FAIL",
                "sample_records": sample,
            })

        add_check(
            "null_amount",
            "HIGH",
            f"SELECT COUNT(*) FROM {table} WHERE amount IS NULL",
            f"SELECT txn_id, customer_id, status, amount FROM {table} WHERE amount IS NULL",
        )
        add_check(
            "duplicate_txn_id",
            "HIGH",
            f"""
            SELECT COALESCE(SUM(cnt - 1), 0) FROM (
                SELECT txn_id, COUNT(*) AS cnt FROM {table} GROUP BY txn_id HAVING COUNT(*) > 1
            )
            """,
            f"""
            SELECT txn_id, COUNT(*) AS cnt FROM {table}
            GROUP BY txn_id HAVING COUNT(*) > 1 ORDER BY cnt DESC
            """,
        )
        add_check(
            "negative_completed_amount",
            "CRITICAL",
            f"SELECT COUNT(*) FROM {table} WHERE status = 'COMPLETED' AND amount <= 0",
            f"SELECT txn_id, status, amount FROM {table} WHERE status = 'COMPLETED' AND amount <= 0",
        )
        add_check(
            "future_txn_ts",
            "MEDIUM",
            f"SELECT COUNT(*) FROM {table} WHERE txn_ts > TIMESTAMP '2026-12-31 23:59:59'",
            f"SELECT txn_id, txn_ts, amount FROM {table} WHERE txn_ts > TIMESTAMP '2026-12-31 23:59:59'",
        )
        add_check(
            "invalid_status_or_currency",
            "HIGH",
            f"""
            SELECT COUNT(*) FROM {table}
            WHERE status NOT IN ('COMPLETED', 'PENDING', 'FAILED')
               OR currency NOT IN ('INR', 'USD')
            """,
            f"""
            SELECT txn_id, currency, status FROM {table}
            WHERE status NOT IN ('COMPLETED', 'PENDING', 'FAILED')
               OR currency NOT IN ('INR', 'USD')
            """,
        )

        return pd.DataFrame(checks)


def main() -> None:
    df = run_dq_checks()
    print(df[["check_name", "severity", "failed_rows", "status"]].to_string(index=False))


if __name__ == "__main__":
    main()