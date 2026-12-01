"""Research sizing risk check. No broker orders."""

from pathlib import Path
import json
import pandas as pd

BASE = Path(__file__).resolve().parent

audit = json.loads(
    (BASE / "position_sizing_audit.json").read_text()
)

EQUITY = 100000.0
MAX_GROSS_MULTIPLE = 1.0
MAX_HEDGE_ERROR_PCT = 10.0

beta = audit["hedge_ratio"]
target = abs(beta) * 10

ct_value = audit["ct_contract_value_usd"]
zo_value = audit["zo_contract_value_usd"]

rows = []

for n_ct in range(1, 11):
    for n_zo in range(1, 11):
        actual = n_zo / n_ct
        error = abs(actual - target) / target * 100
        gross = n_ct * ct_value + n_zo * zo_value

        if (
            error <= MAX_HEDGE_ERROR_PCT
            and gross <= EQUITY * MAX_GROSS_MULTIPLE
        ):
            rows.append({
                "CT": n_ct,
                "ZO": n_zo,
                "hedge_error_pct": round(error, 2),
                "gross_notional": round(gross, 2)
            })

rows.sort(
    key=lambda x: (
        x["hedge_error_pct"],
        x["gross_notional"]
    )
)

report = {
    "equity": EQUITY,
    "max_gross_multiple": MAX_GROSS_MULTIPLE,
    "max_hedge_error_pct": MAX_HEDGE_ERROR_PCT,
    "eligible_combinations": rows,
    "execution_approved": False
}

(BASE / "sizing_risk_report.json").write_text(
    json.dumps(report, indent=2)
)

print("\n=== CT/ZO SIZING RISK CHECK ===")
print("Maximum gross notional:", EQUITY)
print("Maximum hedge ratio error: 10%")

if rows:
    print(pd.DataFrame(rows).to_string(index=False))
else:
    print("NO ELIGIBLE CONTRACT COMBINATION")

print("\nExecution approved: False")
print("Research only. No orders submitted.")
