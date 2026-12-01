"""CT/ZO daily workflow.
Research decisions only; no broker orders or assumed fills.
"""

from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import subprocess
import argparse
import json
import pandas as pd

BASE = Path(__file__).resolve().parent
NY = ZoneInfo("America/New_York")

def now():
    return datetime.now(NY)

def write_report(name, payload):
    folder = BASE / "daily_reports"
    folder.mkdir(exist_ok=True)
    path = folder / f"{now():%Y-%m-%d}_{name}.json"
    path.write_text(json.dumps(payload, indent=2))
    print(json.dumps(payload, indent=2))
    print("Saved:", path)

def preopen():
    print("=== PREOPEN: UPDATE PREVIOUS DAY DATA ===")
    subprocess.run(
        ["bash", str(BASE / "run_daily_v3.sh")],
        check=True
    )

def preclose():
    print("=== PRECLOSE: STRATEGY DECISION ===")

    state_file = BASE / "forward_state.json"
    if not state_file.exists():
        raise RuntimeError("Run preopen first")

    state = json.loads(state_file.read_text())
    data = pd.read_csv(BASE / "signal_diagnostics.csv")
    latest = data.iloc[-1]

    market_date = str(latest["date"])[:10]
    today = now().date().isoformat()

    if market_date >= today:
        raise RuntimeError(
            "Cannot use today's complete close before market close"
        )

    if state["last_market_date"] != market_date:
        raise RuntimeError("State and signal dates do not match")

    intent = state.get("pending_intent")
    signal = str(latest["filtered_signal"])

    if intent and intent.get("action") == "ENTRY":
        decision = "ENTRY_REVIEW_REQUIRED"
    elif intent and intent.get("action") == "EXIT":
        decision = "EXIT_REVIEW_REQUIRED"
    elif state["position"]["side"] != "FLAT":
        decision = "POSITION_RECONCILIATION_REQUIRED"
    else:
        decision = "SKIP_NO_CONFIRMED_TRADE"

    report = {
        "run_at_ny": now().isoformat(),
        "signal_market_date": market_date,
        "strategy": "CT_ZO_V3_RESEARCH",
        "signal": signal,
        "zscore": float(latest["zscore"]),
        "decision": decision,
        "position": state["position"]["side"],
        "proposed_intent": intent,
        "execution_status": "NOT_CONNECTED",
        "can_submit_order": False,
        "reason": (
            "Contract quotes, position sizing and "
            "broker execution not yet verified"
        )
    }
    write_report("preclose", report)

def postclose():
    print("=== POSTCLOSE: DAILY SUMMARY ===")

    state_file = BASE / "forward_state.json"
    if not state_file.exists():
        raise RuntimeError("Forward state missing")

    state = json.loads(state_file.read_text())

    report = {
        "run_at_ny": now().isoformat(),
        "last_signal_date": state["last_market_date"],
        "strategy": "CT_ZO_V3_RESEARCH",
        "recorded_position": state["position"],
        "pending_intent": state.get("pending_intent"),
        "broker_execution_records": "NOT_CONNECTED",
        "confirmed_fills": "NOT_VERIFIED",
        "daily_pnl": None,
        "notes": (
            "Signal-only summary. No broker execution "
            "or actual futures P&L is claimed."
        )
    }
    write_report("postclose", report)

parser = argparse.ArgumentParser()
parser.add_argument(
    "stage",
    choices=["preopen", "preclose", "postclose"]
)
args = parser.parse_args()

if args.stage == "preopen":
    preopen()
elif args.stage == "preclose":
    preclose()
else:
    postclose()
