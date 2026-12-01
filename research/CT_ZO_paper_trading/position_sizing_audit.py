"""CT/ZO futures position sizing audit.
Research only. No orders.
"""

from pathlib import Path
import json
import math
import pandas as pd

BASE = Path(__file__).resolve().parent

df = pd.read_csv(
    BASE / "signal_diagnostics.csv",
    parse_dates=["date"]
).sort_values("date")

r = df.iloc[-1]

beta = float(r["hedge_ratio"])
ct = float(r["ct_close"])
zo = float(r["zo_close"])

CT_MULT = 50000
ZO_MULT = 5000
EQUITY = 100000.0

if not all(math.isfinite(v) and v > 0
           for v in (beta, ct, zo)):
    raise ValueError("Invalid prices or hedge ratio")

# Prices supplied in cents per pound / cents per bushel.
ct_contract_value = ct / 100 * CT_MULT
zo_contract_value = zo / 100 * ZO_MULT

target_ratio = beta * CT_MULT / ZO_MULT

results = []

for n_ct in range(1, 11):
    for n_zo in range(1, 11):
        actual_ratio = n_zo / n_ct
        ratio_error = abs(
            actual_ratio - target_ratio
        ) / target_ratio

        gross_notional = (
            n_ct * ct_contract_value +
            n_zo * zo_contract_value
        )

        results.append({
            "CT_contracts": n_ct,
            "ZO_contracts": n_zo,
            "ratio_error_pct": round(
                ratio_error * 100, 2
            ),
            "gross_notional_usd": round(
                gross_notional, 2
            ),
            "gross_notional_to_equity": round(
                gross_notional / EQUITY, 3
            ),
        })

results.sort(
    key=lambda x: (
        x["ratio_error_pct"],
        x["gross_notional_usd"]
    )
)

report = {
    "market_date": str(r["date"].date()),
    "hedge_ratio": beta,
    "target_zo_per_ct": target_ratio,
    "ct_contract_value_usd": ct_contract_value,
    "zo_contract_value_usd": zo_contract_value,
    "candidate_sizing": results[:10],
    "note": (
        "Research-only sizing audit. "
        "No positions approved or orders submitted. "
        "Requires specific-contract prices, margin, "
        "rollover and risk validation."
    )
}

output = BASE / "position_sizing_audit.json"
output.write_text(json.dumps(report, indent=2))

print("\n=== CT/ZO POSITION SIZING AUDIT ===")
print("Market date:", report["market_date"])
print("Hedge ratio:", round(beta, 6))
print("Target ZO contracts per CT:",
      round(target_ratio, 4))
print("CT contract value: $",
      round(ct_contract_value, 2))
print("ZO contract value: $",
      round(zo_contract_value, 2))

print("\n=== CANDIDATE CONTRACT COMBINATIONS ===")
print(
    pd.DataFrame(results[:10]).to_string(index=False)
)

print("\nSaved:", output)
print("Research only. Orders submitted: 0")
