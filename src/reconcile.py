from pathlib import Path
import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "warehouse.duckdb"


def run_reconciliation(
    db_path: Path = DB_PATH,
    source_table: str = "orders_source",
    target_table: str = "orders_target",
    tolerance: float = 0.01,
) -> dict[str, pd.DataFrame]:
    with duckdb.connect(str(db_path), read_only=True) as con:
        summary = con.execute(f"""
            WITH src_agg AS (
                SELECT txn_id, SUM(COALESCE(amount, 0)) AS amount
                FROM {source_table}
                GROUP BY txn_id
            ),
            tgt_agg AS (
                SELECT txn_id, SUM(COALESCE(amount, 0)) AS amount
                FROM {target_table}
                GROUP BY txn_id
            )
            SELECT
                (SELECT COUNT(*) FROM {source_table}) AS src_rows,
                (SELECT COUNT(*) FROM {target_table}) AS tgt_rows,
                (SELECT ROUND(COALESCE(SUM(amount), 0), 2) FROM {source_table}) AS src_sum,
                (SELECT ROUND(COALESCE(SUM(amount), 0), 2) FROM {target_table}) AS tgt_sum,
                (SELECT COUNT(*) FROM src_agg s LEFT JOIN tgt_agg t USING (txn_id) WHERE t.txn_id IS NULL) AS missing_in_target,
                (SELECT COUNT(*) FROM tgt_agg t LEFT JOIN src_agg s USING (txn_id) WHERE s.txn_id IS NULL) AS extra_in_target,
                (
                    SELECT COUNT(*) FROM src_agg s
                    INNER JOIN tgt_agg t USING (txn_id)
                    WHERE ABS(s.amount - t.amount) > {tolerance}
                ) AS amount_mismatches
        """).fetchdf()

        missing_samples = con.execute(f"""
            SELECT s.txn_id, s.amount AS src_amount
            FROM (
                SELECT txn_id, SUM(COALESCE(amount, 0)) AS amount
                FROM {source_table} GROUP BY txn_id
            ) s
            LEFT JOIN (
                SELECT txn_id, SUM(COALESCE(amount, 0)) AS amount
                FROM {target_table} GROUP BY txn_id
            ) t USING (txn_id)
            WHERE t.txn_id IS NULL
            LIMIT 5
        """).fetchdf()

        drift_samples = con.execute(f"""
            SELECT
                s.txn_id,
                ROUND(s.amount, 2) AS src_amount,
                ROUND(t.amount, 2) AS tgt_amount,
                ROUND(t.amount - s.amount, 2) AS diff
            FROM (
                SELECT txn_id, SUM(COALESCE(amount, 0)) AS amount
                FROM {source_table} GROUP BY txn_id
            ) s
            INNER JOIN (
                SELECT txn_id, SUM(COALESCE(amount, 0)) AS amount
                FROM {target_table} GROUP BY txn_id
            ) t USING (txn_id)
            WHERE ABS(s.amount - t.amount) > {tolerance}
            ORDER BY ABS(t.amount - s.amount) DESC
            LIMIT 5
        """).fetchdf()

        return {
            "summary": summary,
            "missing_samples": missing_samples,
            "drift_samples": drift_samples,
        }


def main() -> None:
    results = run_reconciliation()
    print("=== SUMMARY ===")
    print(results["summary"].to_string(index=False))
    print("\n=== SAMPLE MISSING IN TARGET ===")
    print(results["missing_samples"].to_string(index=False))
    print("\n=== SAMPLE AMOUNT MISMATCHES ===")
    print(results["drift_samples"].to_string(index=False))


if __name__ == "__main__":
    main()