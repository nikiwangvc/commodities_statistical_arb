import csv
import json
import logging
import os
import threading
from datetime import datetime, timezone
from typing import Any

# Project root (three levels up from this file: src/runners/common -> src/runners -> src -> project root)
_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))

log = logging.getLogger("live_multi")


def _load_json(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _resolve(path: str | None, default_rel: str) -> str:
    if path:
        return path if os.path.isabs(path) else os.path.join(_PROJECT_ROOT, path)
    return os.path.join(_PROJECT_ROOT, default_rel)


class PortfolioNavMonitor:
    """Thread-safe CSV NAV monitor used by crypto and future runners."""

    def __init__(
        self,
        nav_csv_path: str,
        strategies: list,
    ) -> None:
        self._path = nav_csv_path
        self._strategies = strategies
        self._rows: list[dict] = []
        self._lock = threading.Lock()
        self._last_nav: float | None = None
        self._last_open_tranches: int | None = None
        os.makedirs(os.path.dirname(os.path.abspath(nav_csv_path)), exist_ok=True)
        _csv_empty = not os.path.exists(nav_csv_path)
        if _csv_empty:
            with open(nav_csv_path, "w", newline="") as f:
                writer = csv.DictWriter(
                    f, fieldnames=["timestamp_utc", "nav", "open_tranches"]
                )
                writer.writeheader()
        else:
            # Check if the existing file has any data rows (beyond the header).
            try:
                with open(nav_csv_path, newline="") as f:
                    _csv_empty = sum(1 for _ in f) <= 1  # header only
            except Exception:
                _csv_empty = False
        # When the CSV is empty, force the first record regardless of dedup.
        self._nav_csv_empty: bool = _csv_empty
        log.info("PortfolioNavMonitor active → %s", nav_csv_path)

    def record(self) -> None:
        nav: float | None = None
        open_tranches = 0
        for strat in self._strategies:
            try:
                nav = strat._get_nav()
                open_tranches = sum(len(s._tranches) for s in self._strategies)
                break
            except Exception:
                continue

        if nav is None:
            return

        nav_rounded = round(nav, 2)
        # Skip write when nothing has changed — unless the CSV was empty at
        # startup, in which case we always record at least one row so the
        # dashboard has a baseline NAV entry from the very first 5-min bar.
        if not self._nav_csv_empty:
            if nav_rounded == self._last_nav and open_tranches == self._last_open_tranches:
                return

        self._last_nav = nav_rounded
        self._last_open_tranches = open_tranches
        self._nav_csv_empty = False   # first row written; revert to normal dedup
        row = {
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "nav": nav_rounded,
            "open_tranches": open_tranches,
        }
        with self._lock:
            self._rows.append(row)
            # Flush immediately so the dashboard always sees fresh data.
            # Buffering until flush_every rows would leave the CSV empty for
            # too long when NAV is stable (dedup skips most calls).
            self._flush_locked()

    def close(self) -> None:
        with self._lock:
            self._flush_locked()
        log.info("PortfolioNavMonitor flushed and closed.")

    def _flush_locked(self) -> None:
        if not self._rows:
            return
        with open(self._path, "a", newline="") as f:
            writer = csv.DictWriter(
                f, fieldnames=["timestamp_utc", "nav", "open_tranches"]
            )
            writer.writerows(self._rows)
        self._rows.clear()


def _build_strategy_config(
    lag_name: str,
    lag_data: dict,
    params: dict,
    live_cfg: dict,
    universe_type: str,
):
    from src.strategies.base.strategy import WFAStrategyConfig

    assets = lag_data.get("Assets", [])
    if len(assets) != 2:
        raise ValueError(
            f"[{lag_name}] 'Assets' must have exactly 2 elements, got {assets!r}"
        )
    multipliers = lag_data.get("multiple", [1.0, 1.0])
    while len(multipliers) < 2:
        multipliers.append(1.0)

    integer_qty = universe_type == "future"
    twap = live_cfg.get("twap", {})

    if universe_type == "crypto":
        venue = live_cfg.get("venue", "HYPERLIQUID")
        # NautilusTrader Hyperliquid adapter uses hyphen-separated format:
        # {SYMBOL}-USD-PERP.HYPERLIQUID  (perpetual futures)
        iid_a = f"{assets[0]}-USD-PERP.{venue}"
        iid_b = f"{assets[1]}-USD-PERP.{venue}"
    else:
        exchange_a = lag_data.get("exchange_a", live_cfg.get("default_exchange", "CME"))
        exchange_b = lag_data.get("exchange_b", live_cfg.get("default_exchange", "CME"))
        iid_a = f"{assets[0]}.{exchange_a}"
        iid_b = f"{assets[1]}.{exchange_b}"

    return WFAStrategyConfig(
        instrument_id_a= iid_a,
        instrument_id_b= iid_b,
        mult_a=float(multipliers[0]),
        mult_b=float(multipliers[1]),
        in_sample=int(params.get("in_sample", 500)),
        out_of_sample=int(params.get("out_of_sample", 50)),
        entry_z=float(params.get("entry_z", 2.0)),
        exit_z=float(params.get("exit_z", 0.0)),
        stop_loss_z=float(params.get("stop_loss_z", 6.0)),
        risk_pct=float(params.get("risk_pct", 0.03)),
        initial_cash=float(live_cfg.get("initial_cash", params.get("initial_cash", 100_000.0))),
        johansen_filter=bool(params.get("johansen_filter", True)),
        johansen_cv=int(params.get("johansen_cv", 95)),
        integer_qty=integer_qty,
        max_holding_period_days=int(params.get("max_holding_period_days", 0)),
        twap_notional_per_slice=float(twap.get("notional_per_slice", 10_000.0)),
        twap_n_slices=int(twap.get("n_slices", 3 if universe_type == "crypto" else 5)),
        twap_interval_sec=int(twap.get("interval_sec", 60)),
        # Half-life filtering parameters
        halflife_filter_enabled=bool(params.get("halflife_filter_enabled", True)),
        rolling_window_days=int(params.get("rolling_window_days", 20)),
        max_halflife_days=int(params.get("max_halflife_days", 15)),
        # Audit switches shared with the backtest (off unless the parameter file turns them on).
        # The live strategy already pairs both legs on the same date (on_external_bar), so the
        # timing switch is a backtest matter only.
        size_on_entry_z=bool(params.get("size_on_entry_z", False)),
        max_gross_leverage=float(params.get("max_gross_leverage", 0.0)),
        beta_policy=str(params.get("beta_policy", "abs")),
        beta_min=float(params.get("beta_min", 0.2)),
        beta_max=float(params.get("beta_max", 5.0)),
        fixed_beta=float(lag_data.get("fixed_beta", params.get("fixed_beta", 0.0))),
    )
