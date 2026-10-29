"""Configuration and constants for the monitoring dashboard."""
from __future__ import annotations
from pathlib import Path

# Project root (two levels up from this file's parent)
ROOT = Path(__file__).resolve().parents[2]

# Data directory patterns
def get_data_dir(universe: str) -> Path:
    return ROOT / "data" / universe / "live"

def get_monitor_dir(universe: str) -> Path:
    return get_data_dir(universe) / "monitor"

def get_db_path(universe: str) -> Path:
    return get_data_dir(universe) / "state.db"

# Cache TTL values (seconds)
CACHE_TTL_FAST = 10   # For signals, positions, monitor CSVs
CACHE_TTL_MEDIUM = 30  # For roll history
CACHE_TTL_SLOW = 60    # For assets_map

# Chart defaults
DEFAULT_ENTRY_Z = 2.0
DEFAULT_EXIT_Z = 0.0
DEFAULT_STOP_Z = 6.0
CHART_HEIGHT_ZSCORE = 280
CHART_HEIGHT_PRICE = 150
MAX_BARS_DISPLAY = 120

# UI defaults
DEFAULT_REFRESH_SEC = 30
NAV_CHART_HEIGHT = 220
