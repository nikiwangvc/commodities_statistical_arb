"""Daily CT/ZO research signal monitor. No order execution."""

from pathlib import Path
from datetime import datetime, timezone
import csv
import pandas as pd

BASE = Path(__file__).resolve().parent
SOURCE = BASE / "signal_diagnostics.csv"
OUTPUT = BASE / "daily_signal_log.csv"

df = pd.read_csv(SOURCE, parse_dates=["date"])
df = df.sort_values("date")
latest = df.iloc[-1]

today = datetime.now(timezone.utc)
data_date = latest["date"]
age = (today.date() - data_date.date()).days

if age < 0 or age > 5:
    raise RuntimeError(
        f"Market data is not current: {data_date.date()}. "
        "Update data before recording a signal."
    )

z = float(latest["zscore"])

if not pd.notna(z):
    raise RuntimeError("Latest Z-score is missing")

candidate = str(latest["candidate_signal"])
blocked = str(latest["jump_filter"]).lower() == "true"

status = (
    "BLOCKED"
    if candidate != "NO_ENTRY" and blocked
    else candidate
)

record = {
    "data_date": str(data_date.date()),
    "recorded_at_utc": today.isoformat(),
    "ct_close": latest["ct_close"],
    "zo_close": latest["zo_close"],
    "hedge_ratio": latest["hedge_ratio"],
    "zscore": z,
    "candidate_signal": candidate,
    "jump_filter": blocked,
    "status": status,
    "data_source": "Yahoo Finance continuous futures",
    "execution": "NONE",
}

rows = []
if OUTPUT.exists():
    with OUTPUT.open(newline="") as f:
        rows = list(csv.DictReader(f))

# Replace same-date snapshot, keeping one record per data date.
rows = [r for r in rows if r["data_date"] != record["data_date"]]
rows.append(record)
rows.sort(key=lambda r: r["data_date"])

with OUTPUT.open("w", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=list(record))
    writer.writeheader()
    writer.writerows(rows)

print("\n=== DAILY CT/ZO MONITOR ===")
for key, value in record.items():
    print(f"{key}: {value}")

print("\nSaved:", OUTPUT)
print("Research signal only. No paper orders submitted.")
