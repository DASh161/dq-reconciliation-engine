from pathlib import Path
import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
DB_PATH = ROOT / "data" / "warehouse.duckdb"


def build_data(n_rows: int = 8000, seed: int = 42) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(seed)

    base_time = pd.Timestamp("2026-11-01 00:00:00")
    offsets_min = rng.integers(0, 60 * 24 * 30, size=n_rows)
    txn_ts = [base_time + pd.Timedelta(minutes=int(m)) for m in offsets_min]

    clean = pd.DataFrame({
        "txn_id": [f"TXN-{i:06d}" for i in range(1, n_rows + 1)],
        "customer_id": [f"CUST-{c:04d}" for c in rng.integers(1, 1200, size=n_rows)],
        "txn_ts": pd.to_datetime(txn_ts),
        "currency": rng.choice(["INR", "USD"], size=n_rows, p=[0.8, 0.2]),
        "amount": np.round(rng.lognormal(mean=6.5, sigma=0.8, size=n_rows), 2),
        "status": rng.choice(["COMPLETED", "PENDING", "FAILED"], size=n_rows, p=[0.85, 0.1, 0.05]),
    })

    # --- Dirty SOURCE (data quality defects) ---
    source = clean.copy()
    null_idx = rng.choice(n_rows, size=40, replace=False)
    source.loc[null_idx, "amount"] = np.nan

    neg_idx = rng.choice(source.index[source["status"] == "COMPLETED"], size=15, replace=False)
    source.loc[neg_idx, "amount"] *= -1

    bad_ts_idx = rng.choice(n_rows, size=10, replace=False)
    source.loc[bad_ts_idx, "txn_ts"] = pd.Timestamp("2030-01-01 00:00:00")

    dup_rows = source.sample(n=25, random_state=seed)
    source = pd.concat([source, dup_rows], ignore_index=True)

    # --- Drifted TARGET (reconciliation defects) ---
    keep_mask = rng.random(n_rows) > 0.015  # drop ~1.5% missing rows
    target = clean.loc[keep_mask].copy()

    drift_idx = rng.choice(target.index, size=int(len(target) * 0.02), replace=False)
    target.loc[drift_idx, "amount"] = np.round(target.loc[drift_idx, "amount"] * 1.015, 2)

    orphan_rows = pd.DataFrame({
        "txn_id": [f"TXN-ORPH-{i:04d}" for i in range(1, 21)],
        "customer_id": [f"CUST-{c:04d}" for c in rng.integers(1, 1200, size=20)],
        "txn_ts": base_time + pd.Timedelta(days=5),
        "currency": "INR",
        "amount": 999.00,
        "status": "COMPLETED",
    })
    target = pd.concat([target, orphan_rows], ignore_index=True)

    return source, target


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    source, target = build_data()

    source.to_csv(RAW_DIR / "orders_source.csv", index=False)
    target.to_csv(RAW_DIR / "orders_target.csv", index=False)

    with duckdb.connect(str(DB_PATH)) as con:
        con.execute("CREATE OR REPLACE TABLE orders_source AS SELECT * FROM source")
        con.execute("CREATE OR REPLACE TABLE orders_target AS SELECT * FROM target")

        summary = con.execute("""
            SELECT 'orders_source' AS tbl, COUNT(*) AS rows, ROUND(SUM(amount), 2) AS sum_amt FROM orders_source
            UNION ALL
            SELECT 'orders_target' AS tbl, COUNT(*) AS rows, ROUND(SUM(amount), 2) AS sum_amt FROM orders_target
        """).fetchdf()
        print(summary.to_string(index=False))


if __name__ == "__main__":
    main()