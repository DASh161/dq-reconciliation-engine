from pathlib import Path
import json
import duckdb
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "warehouse.duckdb"
REPORT_PATH = ROOT / "reports" / "latest_alert.md"

st.set_page_config(page_title="DQ & Reconciliation Engine", layout="wide")
st.title("Automated Data Quality & Reconciliation Engine")

if not DB_PATH.exists():
    st.error(f"Database not found at {DB_PATH}. Run generate_data.py and run_pipeline.py first.")
    st.stop()

with duckdb.connect(str(DB_PATH), read_only=True) as con:
    tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
    if "dq_run_history" not in tables or "dq_check_results" not in tables:
        st.warning("No pipeline runs found yet. Run `python src\\run_pipeline.py` first.")
        st.stop()

    runs = con.execute("SELECT * FROM dq_run_history ORDER BY run_ts DESC").fetchdf()
    checks = con.execute("SELECT * FROM dq_check_results ORDER BY run_ts DESC").fetchdf()

latest = runs.iloc[0]
latest_checks = checks[checks["run_id"] == latest["run_id"]]

# KPI row
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Latest Status", str(latest["overall_status"]))
c2.metric("Source Rows", f"{int(latest['src_rows']):,}")
c3.metric("Target Rows", f"{int(latest['tgt_rows']):,}")
c4.metric("Missing in Target", f"{int(latest['missing_in_target']):,}")
c5.metric("Amount Mismatches", f"{int(latest['amount_mismatches']):,}")

# Drift summary
drift = json.loads(latest["drift_json"]) if latest.get("drift_json") else {}
if drift:
    st.subheader("Latest Drift Signals")
    st.json(drift)

# Latest DQ checks
st.subheader(f"Check Breakdown (Run `{latest['run_id']}`)")
st.dataframe(
    latest_checks[["check_name", "severity", "failed_rows", "status"]],
    use_container_width=True,
    hide_index=True,
)

# Run history chart
st.subheader("Reconciliation Trend Across Runs")
trend_df = runs.sort_values("run_ts")[["run_id", "missing_in_target", "extra_in_target", "amount_mismatches"]].set_index("run_id")
st.line_chart(trend_df)

# Alert report export
REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
failed_lines = "\n".join(
    f"- **{r['check_name']}** ({r['severity']}): {int(r['failed_rows'])} failed rows"
    for _, r in latest_checks[latest_checks["status"] == "FAIL"].iterrows()
) or "- None"

alert_md = f"""# DQ & Reconciliation Alert — Run `{latest['run_id']}`
- **Timestamp (UTC):** {latest['run_ts']}
- **Overall Status:** {latest['overall_status']}
- **Row Counts:** source `{int(latest['src_rows']):,}` vs target `{int(latest['tgt_rows']):,}`
- **Sums:** source `{float(latest['src_sum']):,.2f}` vs target `{float(latest['tgt_sum']):,.2f}`
- **Reconciliation Diffs:** missing `{int(latest['missing_in_target'])}`, extra `{int(latest['extra_in_target'])}`, amount mismatches `{int(latest['amount_mismatches'])}`

## Failed Checks
{failed_lines}
"""
REPORT_PATH.write_text(alert_md, encoding="utf-8")

st.subheader("Generated Alert Digest")
st.code(alert_md, language="markdown")