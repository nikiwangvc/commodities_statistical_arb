"""CT/ZO historical execution-proxy simulation.
Research only. No IBKR orders. Not actual futures P&L.
"""

from pathlib import Path
import pandas as pd

BASE = Path(__file__).resolve().parent
df = pd.read_csv(BASE / "signal_diagnostics.csv", parse_dates=["date"])
df = df.sort_values("date").reset_index(drop=True)

INITIAL_CASH = 100000.0
LEG_NOTIONAL = 10000.0
COST_BPS = 5.0
EXIT_Z = 0.5
STOP_Z = 4.0
MAX_HOLD_DAYS = 40

cash = INITIAL_CASH
direction = 0
entry_date = None
entry_index = None
pending = None
trades = []
daily = []
contaminated = False

def cost():
    # Two legs, each with fixed illustrative notional
    return 2 * LEG_NOTIONAL * COST_BPS / 10000

for i, r in df.iterrows():
    date = r["date"]
    ct = float(r["ct_close"])
    zo = float(r["zo_close"])
    z = float(r["zscore"]) if pd.notna(r["zscore"]) else None

    jump = str(r["jump_filter"]).lower() == "true"
    daily_pnl = 0.0
    event = "HOLD" if direction else "FLAT"

    # Mark existing position using close-to-close returns.
    if i > 0 and direction != 0:
        prev = df.iloc[i - 1]
        ct_return = ct / float(prev["ct_close"]) - 1
        zo_return = zo / float(prev["zo_close"]) - 1

        daily_pnl = direction * LEG_NOTIONAL * (
            ct_return - zo_return
        )
        cash += daily_pnl

        if bool(r["large_jump"]):
            contaminated = True

    # Execute yesterday's decision at today's close.
    if pending is not None:
        action, side, reason = pending

        if action == "EXIT" and direction != 0:
            cash -= cost()
            trade = trades[-1]
            trade["exit_date"] = date.date().isoformat()
            trade["exit_reason"] = reason
            trade["exit_equity"] = round(cash, 2)
            trade["pnl"] = round(
                cash - trade["equity_before_entry"], 2
            )
            direction = 0
            entry_date = None
            entry_index = None
            event = "EXIT_" + reason

        elif action == "ENTRY" and direction == 0:
            # Entry was decided using the previous day signal.
            # Do not use today z-score or jump filter.
            if ct > 0 and zo > 0:
                before = cash
                cash -= cost()
                direction = side
                entry_date = date
                entry_index = i

                trades.append({
                    "entry_date": date.date().isoformat(),
                    "side": "LONG_SPREAD" if side == 1
                            else "SHORT_SPREAD",
                    "equity_before_entry": round(before, 2),
                    "exit_date": "",
                    "exit_reason": "",
                    "exit_equity": "",
                    "pnl": "",
                })
                event = "ENTER"
            else:
                event = "ENTRY_BLOCKED"

        pending = None

    # Generate a decision for the NEXT trading day's close.
    if z is not None and i < len(df) - 1:
        if direction != 0:
            held_days = (date - entry_date).days

            if abs(z) >= STOP_Z:
                pending = ("EXIT", 0, "STOP_Z")
            elif held_days >= MAX_HOLD_DAYS:
                pending = ("EXIT", 0, "MAX_HOLD")
            elif direction * z >= -EXIT_Z:
                pending = ("EXIT", 0, "MEAN_REVERSION")

        elif not jump:
            signal = str(r["candidate_signal"])

            if signal == "LONG_CANDIDATE":
                pending = ("ENTRY", 1, "SIGNAL")
            elif signal == "SHORT_CANDIDATE":
                pending = ("ENTRY", -1, "SIGNAL")

    daily.append({
        "date": date.date().isoformat(),
        "ct_close": ct,
        "zo_close": zo,
        "zscore": z,
        "position": direction,
        "event": event,
        "daily_pnl_proxy": round(daily_pnl, 2),
        "equity_proxy": round(cash, 2),
        "jump_filter": jump,
    })

pd.DataFrame(daily).to_csv(
    BASE / "simulation_daily_v2.csv", index=False
)
pd.DataFrame(trades).to_csv(
    BASE / "simulation_trades_v2.csv", index=False
)

closed = [t for t in trades if t["exit_date"]]

print("\n=== CT/ZO HISTORICAL SIMULATION ===")
print("Observations:", len(daily))
print("Entered trades:", len(trades))
print("Closed trades:", len(closed))
print("Open position:", direction)
print("Final proxy equity:", round(cash, 2))
print("Proxy net P&L:", round(cash - INITIAL_CASH, 2))
print("Jump during held position:", contaminated)

print("\n=== LAST 10 DAYS ===")
print(pd.DataFrame(daily).tail(10).to_string(index=False))

print("\nFiles saved:")
print("simulation_daily_v2.csv")
print("simulation_trades_v2.csv")

print("\nIMPORTANT:")
print("Equal-notional continuous-futures return proxy.")
print("Not the original WFA strategy or executable futures P&L.")
print("Close-based fills are hypothetical, with assumed costs.")
print("Rollover and contract-specific prices are not verified.")
print("IBKR orders submitted: 0")
