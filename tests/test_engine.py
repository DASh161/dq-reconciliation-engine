import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from checks_dq import run_dq_checks
from reconcile import run_reconciliation

DB_PATH = ROOT / "data" / "warehouse.duckdb"


def test_dq_catches_injected_defects():
    df = run_dq_checks(DB_PATH, "orders_source")
    assert not df.empty
    failed = set(df.loc[df["status"] == "FAIL", "check_name"])
    assert {"null_amount", "duplicate_txn_id", "negative_completed_amount"}.issubset(failed)


def test_reconciliation_detects_diffs():
    res = run_reconciliation(DB_PATH, "orders_source", "orders_target")
    summary = res["summary"].iloc[0]
    assert int(summary["missing_in_target"]) > 0
    assert int(summary["extra_in_target"]) > 0
    assert int(summary["amount_mismatches"]) > 0