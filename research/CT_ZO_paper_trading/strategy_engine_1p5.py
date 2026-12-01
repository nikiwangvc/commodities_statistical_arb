"""CT/ZO unified decision engine.
Historical decision replay only. No broker execution or fills.
"""

from pathlib import Path
import json
import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parent

df = pd.read_csv(
    BASE / "signal_diagnostics.csv",
    parse_dates=["date"]
).sort_values("date").reset_index(drop=True)

sizing = json.loads(
    (BASE / "sizing_scenario_1p5.json").read_text()
)

EXIT_Z = 0.5
STOP_Z = 4.0
MAX_HOLD_DAYS = 40

# Sizing restrictions must be satisfied before entry.
sizing_ok = bool(sizing["eligible_combinations"])

position = 0
entry_date = None
pending = None
records = []

for i, r in df.iterrows():
    date = r["date"]
    z = float(r["zscore"]) if pd.notna(r["zscore"]) else np.nan
    signal = str(r["filtered_signal"])

    # A previous day's decision takes effect as a
    # hypothetical state transition at today's close.
    # This is NOT a confirmed market fill.
    executed = "NONE"

    if pending is not None:
        action, side, reason = pending

        if action == "EXIT" and position != 0:
            position = 0
            entry_date = None
            executed = "HYPOTHETICAL_EXIT_" + reason

        elif action == "ENTRY" and position == 0:
            position = side
            entry_date = date
            executed = "HYPOTHETICAL_ENTRY"

        pending = None

    decision = "HOLD" if position else "NO_ENTRY"
    reason = ""

    valid = np.isfinite(z)

    if not valid:
        decision = "INVALID_SIGNAL"
        reason = "MISSING_ZSCORE"

    elif position != 0:
        held = (date - entry_date).days

        if abs(z) >= STOP_Z:
            pending = ("EXIT", 0, "STOP_Z")
            decision = "EXIT_NEXT_CLOSE"
            reason = "STOP_Z"

        elif held >= MAX_HOLD_DAYS:
            pending = ("EXIT", 0, "MAX_HOLD")
            decision = "EXIT_NEXT_CLOSE"
            reason = "MAX_HOLD"

        elif position * z >= -EXIT_Z:
            pending = ("EXIT", 0, "MEAN_REVERSION")
            decision = "EXIT_NEXT_CLOSE"
            reason = "MEAN_REVERSION"

    elif signal in ("LONG_CANDIDATE", "SHORT_CANDIDATE"):
        if not sizing_ok:
            decision = "ENTRY_BLOCKED"
            reason = "SIZING_RISK_LIMIT"
        else:
            side = 1 if signal == "LONG_CANDIDATE" else -1
            pending = ("ENTRY", side, "SIGNAL")
            decision = "ENTRY_NEXT_CLOSE"
            reason = signal

    elif signal == "BLOCKED_JUMP":
        decision = "ENTRY_BLOCKED"
        reason = "JUMP_FILTER"

    records.append({
        "date": date.strftime("%Y-%m-%d"),
        "zscore": z,
        "filtered_signal": signal,
        "position_state": position,
        "hypothetical_transition": executed,
        "decision": decision,
        "reason": reason,
        "jump_filter": bool(r["jump_filter"]),
    })

out = pd.DataFrame(records)

out.to_csv(
    BASE / "strategy_decisions_1p5.csv",
    index=False
)

latest = out.iloc[-1].to_dict()

report = {
    "latest_market_date": latest["date"],
    "latest_zscore": (
        float(latest["zscore"])
        if pd.notna(latest["zscore"]) else None
    ),
    "signal": latest["filtered_signal"],
    "decision": latest["decision"],
    "reason": latest["reason"],
    "position_state": int(latest["position_state"]),
    "sizing_eligible": sizing_ok,
    "pending_hypothetical_action": (
        pending[0] if pending else None
    ),
    "broker_order_ready": False,
    "orders_submitted": 0
}

(BASE / "strategy_status_1p5.json").write_text(
    json.dumps(report, indent=2)
)

print("\n=== CT/ZO UNIFIED STRATEGY ENGINE ===")
print(json.dumps(report, indent=2))

print("\n=== DECISION COUNTS ===")
print(out["decision"].value_counts().to_string())

print("\nSaved:")
print("strategy_decisions_1p5.csv")
print("strategy_status_1p5.json")
print("\nDecision replay only. No broker orders or real fills.")
