"""Persistent CT/ZO forward strategy state.

Records signals and proposed actions only.
Never assumes fills, changes positions, or submits orders.
"""

from pathlib import Path
from datetime import datetime, timezone
import json
import math
import os
import pandas as pd

BASE = Path(__file__).resolve().parent
SIGNALS = BASE / "signal_diagnostics.csv"
STATE_FILE = BASE / "forward_state.json"
LOG_FILE = BASE / "forward_state_log.csv"

VERSION = "CT_ZO_V3_RESEARCH"
EXIT_Z = 0.5
STOP_Z = 4.0
MAX_HOLD_DAYS = 40
MAX_DATA_AGE = 5

def save_json(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2))
    os.replace(temp, path)

def clean_number(value):
    try:
        value = float(value)
        return value if math.isfinite(value) else None
    except (TypeError, ValueError):
        return None

df = pd.read_csv(
    SIGNALS, parse_dates=["date"]
).sort_values("date")

if df.empty:
    raise RuntimeError("Signal file is empty")

latest = df.iloc[-1]
market_date = latest["date"].date()
now = datetime.now(timezone.utc)
today = now.date()

if market_date > today:
    raise RuntimeError("Future market date detected")

if (today - market_date).days > MAX_DATA_AGE:
    raise RuntimeError("Market data is stale")

if STATE_FILE.exists():
    state = json.loads(STATE_FILE.read_text())
else:
    state = {
        "strategy_version": VERSION,
        "last_market_date": None,
        "position": {
            "side": "FLAT",
            "ct_contracts": 0,
            "zo_contracts": 0,
            "entry_date": None,
            "entry_prices": None,
            "source": "NO_CONFIRMED_FILLS"
        },
        "pending_intent": None,
        "processed_days": 0
    }

if state["strategy_version"] != VERSION:
    raise RuntimeError("Strategy version mismatch")

date_str = market_date.isoformat()
last_date = state["last_market_date"]

if last_date:
    if date_str == last_date:
        print("Already processed:", date_str)
        print("No duplicate state update.")
        raise SystemExit(0)

    if date_str < last_date:
        raise RuntimeError("Cannot process older market data")

position = state["position"]
side = position["side"]

if side not in ("FLAT", "LONG_SPREAD", "SHORT_SPREAD"):
    raise RuntimeError("Invalid position state")

# Do not assume an earlier proposed order was filled.
previous_intent = state.get("pending_intent")
if previous_intent:
    previous_intent["status"] = "EXPIRED_UNEXECUTED"

state["pending_intent"] = None

z = clean_number(latest["zscore"])
signal = str(latest["filtered_signal"])
jump = str(latest["jump_filter"]).lower() == "true"
large_jump = str(latest["large_jump"]).lower() == "true"

decision = "NO_ENTRY"
reason = "NO_SIGNAL"
proposed = None

if z is None:
    decision = "BLOCKED"
    reason = "INVALID_ZSCORE"

elif side == "FLAT":
    if signal in ("LONG_CANDIDATE", "SHORT_CANDIDATE"):
        if jump or large_jump:
            decision = "BLOCKED"
            reason = "JUMP_FILTER"
        else:
            decision = "ENTRY_PROPOSED"
            reason = signal
            proposed = {
                "action": "ENTRY",
                "side": (
                    "LONG_SPREAD"
                    if signal == "LONG_CANDIDATE"
                    else "SHORT_SPREAD"
                ),
                "signal_date": date_str,
                "status": "RESEARCH_ONLY",
                "contracts": None,
                "broker_order_id": None
            }

    elif signal == "BLOCKED_JUMP":
        decision = "BLOCKED"
        reason = "JUMP_FILTER"

else:
    entry_date = position.get("entry_date")

    if not entry_date:
        raise RuntimeError(
            "Open position lacks confirmed entry date"
        )

    held_days = (
        market_date - pd.Timestamp(entry_date).date()
    ).days

    direction = 1 if side == "LONG_SPREAD" else -1

    if large_jump:
        reason = "UNVERIFIED_PRICE_JUMP"
    elif abs(z) >= STOP_Z:
        reason = "STOP_Z"
    elif held_days >= MAX_HOLD_DAYS:
        reason = "MAX_HOLD"
    elif direction * z >= -EXIT_Z:
        reason = "MEAN_REVERSION"
    else:
        reason = "HOLD"

    if reason != "HOLD":
        decision = "EXIT_PROPOSED"
        proposed = {
            "action": "EXIT",
            "side": side,
            "signal_date": date_str,
            "status": "RESEARCH_ONLY",
            "contracts": None,
            "broker_order_id": None
        }
    else:
        decision = "HOLD"

# Proposed actions are not fills or approved orders.
# The position is only changed by a separate verified
# execution-reconciliation process (not implemented yet).
state["last_market_date"] = date_str
state["processed_days"] += 1
state["pending_intent"] = proposed
state["updated_at_utc"] = now.isoformat()

record = {
    "recorded_at_utc": now.isoformat(),
    "market_date": date_str,
    "version": VERSION,
    "zscore": z,
    "signal": signal,
    "decision": decision,
    "reason": reason,
    "position": side,
    "intent_status": (
        "RESEARCH_ONLY" if proposed else "NONE"
    ),
    "execution_status": "NOT_EXECUTED"
}

# Save a historical forward record without duplicating a date.
if LOG_FILE.exists():
    logs = pd.read_csv(LOG_FILE)
    if date_str in logs["market_date"].astype(str).values:
        raise RuntimeError(
            "Existing log date conflicts with state"
        )
    logs = pd.concat(
        [logs, pd.DataFrame([record])],
        ignore_index=True
    )
else:
    logs = pd.DataFrame([record])

logs.to_csv(LOG_FILE, index=False)
save_json(STATE_FILE, state)

print("\n=== CT/ZO PERSISTENT FORWARD STATE ===")
print(json.dumps(record, indent=2))

print("\nCurrent position:", side)
print("Processed days:", state["processed_days"])
print("Orders submitted: 0")
print("No fills assumed.")

print("\nSaved:")
print(STATE_FILE.name)
print(LOG_FILE.name)
