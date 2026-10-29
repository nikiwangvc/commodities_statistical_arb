"""Utility functions for the monitoring dashboard."""
from __future__ import annotations
import sys
from pathlib import Path
from typing import Any

import pandas as pd

from .config import ROOT

def add_project_root() -> None:
    """Ensure project root is in sys.path."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

def get_universe_type() -> str:
    """Parse --type argument from Streamlit argv, or fall back to env var."""
    # Try CLI args first (Streamlit passes args after --)
    try:
        idx = sys.argv.index("--type")
        return sys.argv[idx + 1]
    except (ValueError, IndexError):
        pass
    # Fall back to environment variable
    import os
    return os.getenv("DASHBOARD_TYPE", "crypto")

def label(sid: str, assets_map: dict[str, str]) -> str:
    """Create display label like 'Lag10 (GC/GC2)'."""
    assets = assets_map.get(sid, "")
    return f"{sid} ({assets})" if assets else sid

def strategy_ids(monitor_dir: Path) -> list[str]:
    """Infer strategy IDs from monitor CSV filenames."""
    if not monitor_dir.exists():
        return []
    return sorted(
        p.stem.replace("monitor_", "")
        for p in monitor_dir.glob("monitor_*.csv")
    )

def load_backtest_params(universe: str, root: Path) -> dict[str, Any]:
    """Load backtest_params_<universe>.json if available."""
    bp_path = root / "src" / "config" / f"backtest_params_{universe}.json"
    if not bp_path.exists():
        return {}
    try:
        import json as _json
        with open(bp_path, encoding="utf-8") as fh:
            return _json.load(fh)
    except Exception:
        return {}

def load_lags_config(universe: str, root: Path) -> dict[str, Any]:
    """Load lags_<universe>.json to map strategy IDs to asset pairs."""
    lags_path = root / "src" / "config" / f"lags_{universe}.json"
    if not lags_path.exists():
        return {}
    try:
        import json as _json
        with open(lags_path, encoding="utf-8") as fh:
            return _json.load(fh)
    except Exception:
        return {}

def safe_float(value: Any, default: float = 0.0) -> float:
    """Safely convert a value to float."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return default
