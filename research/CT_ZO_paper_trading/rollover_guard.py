"""CT/ZO rollover and execution-readiness guard.
Research only. Never submits orders.
"""

from pathlib import Path
from datetime import datetime, timezone
import json
import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parent
df = pd.read_csv(
    BASE / "signal_diagnostics.csv",
    parse_dates=["date"]
).sort_values("date").reset_index(drop=True)

JUMP_LIMIT = 0.10
COOLDOWN = 5
MAX_DATA_AGE_DAYS = 5

df["ct_change"] = df["ct_close"].pct_change()
df["zo_change"] = df["zo_close"].pct_change()

jump = (
    df["ct_change"].abs().gt(JUMP_LIMIT)
    | df["zo_change"].abs().gt(JUMP_LIMIT)
)

# Mark suspected discontinuities and subsequent cooldown days.
review = np.zeros(len(df), dtype=bool)

for idx in np.flatnonzero(jump.to_numpy()):
    review[idx:min(idx + COOLDOWN + 1, len(df))] = True

df["rollover_review"] = review

df["risk_status"] = np.where(
    review,
    "ROLLOVER_REVIEW",
    "NORMAL"
)

events = df.loc[jump, [
    "date", "ct_close", "zo_close",
    "ct_change", "zo_change"
]].copy()

events["date"] = events["date"].dt.strftime("%Y-%m-%d")

events.to_csv(
    BASE / "rollover_audit.csv",
    index=False
)

latest = df.iloc[-1]
latest_date = latest["date"]
now = datetime.now(timezone.utc)

data_age = (
    now.date() - latest_date.date()
).days

signal = str(latest["candidate_signal"])
risk = str(latest["risk_status"])

valid_z = pd.notna(latest["zscore"]) and np.isfinite(
    latest["zscore"]
)

reasons = []

if data_age < 0 or data_age > MAX_DATA_AGE_DAYS:
    reasons.append("STALE_OR_INVALID_DATA_DATE")

if not valid_z:
    reasons.append("INVALID_ZSCORE")

if risk != "NORMAL":
    reasons.append("ROLLOVER_REVIEW")

if signal == "NO_ENTRY":
    reasons.append("NO_ENTRY_SIGNAL")

# Executable specific-contract quotes are not yet verified.
reasons.append("CONTRACT_QUOTES_NOT_VERIFIED")

# Contract mapping, quantity, exit and roll execution
# must be independently validated before any orders.
reasons.append("EXECUTION_MODEL_NOT_VALIDATED")

report = {
    "generated_at_utc": now.isoformat(),
    "latest_market_date": latest_date.date().isoformat(),
    "candidate_signal": signal,
    "zscore": float(latest["zscore"]) if valid_z else None,
    "risk_status": risk,
    "historical_jump_events": int(jump.sum()),
    "strategy_execution_ready": False,
    "ibkr_orders_submitted": 0,
    "blocking_reasons": reasons
}

(BASE / "strategy_readiness.json").write_text(
    json.dumps(report, indent=2)
)

print("\n=== CT/ZO ROLLOVER AUDIT ===")
print(events.to_string(index=False))

print("\n=== STRATEGY READINESS ===")
print(json.dumps(report, indent=2))

print("\nSaved:")
print("rollover_audit.csv")
print("strategy_readiness.json")
print("\nNo orders submitted.")
