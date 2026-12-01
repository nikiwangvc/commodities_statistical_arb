"""CT/ZO historical decision replay with date-specific sizing.
No real or simulated broker orders. No fill or P&L claims.
"""

from pathlib import Path
import json
import math
import pandas as pd

BASE = Path(__file__).resolve().parent

df = pd.read_csv(
    BASE / "signal_diagnostics.csv",
    parse_dates=["date"]
).sort_values("date").reset_index(drop=True)

ENTRY_Z = 2.0
EXIT_Z = 0.5
STOP_Z = 4.0
MAX_HOLD_DAYS = 40

EQUITY = 100000.0
MAX_GROSS = 1.5 * EQUITY
MAX_HEDGE_ERROR = 10.0

CT_MULT = 50000
ZO_MULT = 5000

def choose_size(row):
    """Use only this row's historical information."""
    beta = float(row["hedge_ratio"])
    ct = float(row["ct_close"])
    zo = float(row["zo_close"])

    if not all(math.isfinite(x) for x in (beta, ct, zo)):
        return None

    if beta <= 0 or ct <= 0 or zo <= 0:
        return None

    target = beta * CT_MULT / ZO_MULT
    ct_value = ct * CT_MULT / 100
    zo_value = zo * ZO_MULT / 100

    eligible = []

    for n_ct in range(1, 11):
        for n_zo in range(1, 11):
            error = abs(n_zo / n_ct - target) / target * 100
            gross = n_ct * ct_value + n_zo * zo_value

            if error <= MAX_HEDGE_ERROR and gross <= MAX_GROSS:
                eligible.append((
                    error, gross, n_ct, n_zo
                ))

    if not eligible:
        return None

    error, gross, n_ct, n_zo = min(eligible)

    return {
        "ct_contracts": n_ct,
        "zo_contracts": n_zo,
        "hedge_error_pct": round(error, 3),
        "gross_notional": round(gross, 2),
    }

position = 0
entry_date = None
held_size = None
pending = None
records = []

for _, row in df.iterrows():
    date = row["date"]
    z = row["zscore"]
    signal = str(row["filtered_signal"])
    jump = str(row["jump_filter"]).lower() == "true"
    large_jump = str(row["large_jump"]).lower() == "true"

    transition = "NONE"

    # Historical next-session decision replay.
    # Transitions below are hypothetical, NOT verified fills.
    if pending:
        action, side, size, reason = pending

        if action == "ENTRY" and position == 0:
            # Entry decision was made on the previous date.
            # Do not use today's completed close to reject it.
            position = side
            held_size = size
            entry_date = date
            transition = "HYPOTHETICAL_ENTRY"

        elif action == "EXIT" and position != 0:
            position = 0
            held_size = None
            entry_date = None
            transition = "HYPOTHETICAL_EXIT_" + reason

        pending = None

    decision = "NO_ENTRY" if position == 0 else "HOLD"
    reason = ""
    candidate_size = None

    if position != 0 and large_jump:
        reason = "UNVERIFIED_PRICE_JUMP"
        pending = ("EXIT", 0, None, reason)
        decision = "EXIT_NEXT_SESSION"

    elif pd.isna(z) or not math.isfinite(float(z)):
        decision = (
            "POSITION_REVIEW" if position != 0
            else "INVALID_SIGNAL"
        )
        reason = "INVALID_ZSCORE"

    elif position != 0:
        days_held = (date - entry_date).days

        if abs(z) >= STOP_Z:
            reason = "STOP_Z"
        elif days_held >= MAX_HOLD_DAYS:
            reason = "MAX_HOLD"
        elif position * z >= -EXIT_Z:
            reason = "MEAN_REVERSION"

        if reason:
            pending = ("EXIT", 0, None, reason)
            decision = "EXIT_NEXT_SESSION"

    elif signal in ("LONG_CANDIDATE", "SHORT_CANDIDATE"):
        if jump:
            decision = "ENTRY_BLOCKED"
            reason = "JUMP_FILTER"
        else:
            candidate_size = choose_size(row)

            if candidate_size is None:
                decision = "ENTRY_BLOCKED"
                reason = "NO_ELIGIBLE_SIZE"
            else:
                side = 1 if signal == "LONG_CANDIDATE" else -1
                pending = (
                    "ENTRY", side, candidate_size, "SIGNAL"
                )
                decision = "ENTRY_NEXT_SESSION"

    elif signal == "BLOCKED_JUMP":
        decision = "ENTRY_BLOCKED"
        reason = "JUMP_FILTER"

    records.append({
        "date": date.strftime("%Y-%m-%d"),
        "zscore": z,
        "signal": signal,
        "position_state": position,
        "decision": decision,
        "reason": reason,
        "transition": transition,
        "candidate_ct": (
            candidate_size["ct_contracts"]
            if candidate_size else None
        ),
        "candidate_zo": (
            candidate_size["zo_contracts"]
            if candidate_size else None
        ),
        "held_ct": (
            held_size["ct_contracts"]
            if held_size else 0
        ),
        "held_zo": (
            held_size["zo_contracts"]
            if held_size else 0
        ),
    })

out = pd.DataFrame(records)
out.to_csv(BASE / "strategy_decisions_v3.csv", index=False)

summary = {
    "scenario": "RESEARCH_ONLY_1_5X",
    "historical_entry_decisions": int(
        (out["decision"] == "ENTRY_NEXT_SESSION").sum()
    ),
    "historical_exit_decisions": int(
        (out["decision"] == "EXIT_NEXT_SESSION").sum()
    ),
    "hypothetical_entries": int(
        (out["transition"] == "HYPOTHETICAL_ENTRY").sum()
    ),
    "latest_market_date": out.iloc[-1]["date"],
    "latest_decision": out.iloc[-1]["decision"],
    "latest_position_state": int(position),
    "pending_hypothetical_action": pending[0] if pending else None,
    "broker_orders_submitted": 0,
    "execution_ready": False,
}

(BASE / "strategy_engine_v3_status.json").write_text(
    json.dumps(summary, indent=2)
)

print("\n=== CT/ZO STRATEGY ENGINE V3 ===")
print(json.dumps(summary, indent=2))

print("\n=== DECISION COUNTS ===")
print(out["decision"].value_counts().to_string())

print("\nSaved: strategy_decisions_v3.csv")
print("Historical replay only; no broker fills.")
