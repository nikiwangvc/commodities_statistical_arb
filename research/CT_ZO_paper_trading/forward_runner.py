"""CT/ZO forward signal monitoring. No IBKR orders."""

from pathlib import Path
from datetime import datetime, timezone
import subprocess
import sys
import json
import pandas as pd

BASE = Path(__file__).resolve().parent
LOG_DIR = BASE / "forward_logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

# Run existing data and signal programs
for script in [
    "download_market_data.py",
    "analyze_signals.py",
    "daily_monitor.py",
]:
    print(f"\nRunning {script}...", flush=True)
    subprocess.run(
        [sys.executable, str(BASE / script)],
        check=True
    )

# Read latest signal
df = pd.read_csv(
    BASE / "signal_diagnostics.csv",
    parse_dates=["date"]
).sort_values("date")

latest = df.iloc[-1]
now = datetime.now(timezone.utc)
run_id = now.strftime("%Y%m%dT%H%M%S_%fZ")

record = {
    "run_id": run_id,
    "recorded_at_utc": now.isoformat(),
    "data_date": latest["date"].date().isoformat(),
    "ct_close": float(latest["ct_close"]),
    "zo_close": float(latest["zo_close"]),
    "hedge_ratio": float(latest["hedge_ratio"]),
    "zscore": float(latest["zscore"]),
    "signal": str(latest["candidate_signal"]),
    "jump_filter": bool(latest["jump_filter"]),
    "execution": "NONE",
    "data_source": "Yahoo Finance continuous futures",
}

output = LOG_DIR / f"{run_id}.json"

with output.open("x") as f:
    json.dump(record, f, indent=2)

print("\n=== FORWARD PAPER MONITOR ===")
for key, value in record.items():
    print(f"{key}: {value}")

print("\nSaved:", output)
print("No IBKR orders submitted.")
