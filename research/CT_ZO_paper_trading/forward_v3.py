"""Append-only CT/ZO V3 forward decision log.
No broker orders or assumed fills.
"""

from pathlib import Path
from datetime import datetime, timezone
import json
import pandas as pd

BASE = Path(__file__).resolve().parent

df = pd.read_csv(
    BASE / "strategy_decisions_v3.csv"
)

latest = df.iloc[-1]

LOG = BASE / "forward_v3_log.csv"

record = {
    "recorded_at_utc": datetime.now(
        timezone.utc
    ).isoformat(),
    "market_date": str(latest["date"]),
    "strategy_version": "CT_ZO_V3_RESEARCH",
    "zscore": latest["zscore"],
    "signal": latest["signal"],
    "decision": latest["decision"],
    "reason": latest["reason"],
    "hypothetical_position": latest["position_state"],
    "execution_status": "NOT_EXECUTED",
}

today = datetime.now(timezone.utc).date()
market_date = pd.to_datetime(
    record["market_date"]
).date()

if market_date > today:
    raise RuntimeError("Future market date detected")

# A forward observation must be recorded no later than
# the next calendar day after its market date.
if (today - market_date).days > 1:
    raise RuntimeError(
        "Market data too old for a new forward observation"
    )

if LOG.exists():
    old = pd.read_csv(LOG)

    if record["market_date"] in old["market_date"].astype(str).values:
        print("Market date already recorded. No duplicate added.")
        print(old.tail(1).to_string(index=False))
        raise SystemExit(0)

    updated = pd.concat(
        [old, pd.DataFrame([record])],
        ignore_index=True
    )
else:
    updated = pd.DataFrame([record])

updated.to_csv(LOG, index=False)

print("\n=== CT/ZO FORWARD V3 ===")
print(json.dumps(record, indent=2, default=str))
print("\nSaved:", LOG)
print("No broker orders or simulated fills.")
