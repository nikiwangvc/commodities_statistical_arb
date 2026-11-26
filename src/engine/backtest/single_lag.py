"""Main single lag backtest execution."""
from __future__ import annotations

import logging
import os
from decimal import Decimal
from typing import Any

import numpy as np
import pandas as pd

try:
    from nautilus_trader.config import BacktestEngineConfig, LoggingConfig
except ImportError:                        # older layout
    from nautilus_trader.backtest.engine import BacktestEngineConfig  # type: ignore
    LoggingConfig = None                   # type: ignore

from nautilus_trader.backtest.engine import BacktestEngine
from nautilus_trader.backtest.models import MakerTakerFeeModel, PerContractFeeModel
from nautilus_trader.model.currencies import USD
from nautilus_trader.model.enums import AccountType, OmsType
from nautilus_trader.model.identifiers import Venue
from nautilus_trader.model.objects import Money

from src.engine.data.loader import (
    read_price_df,
    align_pair,
    clamp_ohlc,
    create_instrument,
    create_futures_instrument,
    df_to_bars,
    VENUE_NAME,
    SIZE_PREC,
)
from src.strategies import WFAStrategy, WFAStrategyConfig
from src.engine.backtest.single_lag_runner import (
    create_backtest_engine,
    configure_venue_fee_model,
    create_instruments_and_bars,
    save_timeseries,
    generate_chart,
    save_engine_reports,
    save_performance_metrics,
)
from src.engine.backtest.trade_extractor import extract_trades

log = logging.getLogger(__name__)


def run_single_lag(
    lag_name:     str,
    assets:       list[str],
    coint_vec:    list[float],
    multipliers:  list[float],
    params:       dict,
    prices_dir:   str,
    output_dir:   str,
    initial_cash: float = 100_000.0,
    integer_qty:  bool = False,
    log_price:    bool = True,
) -> dict[str, Any]:
    """Run a full WFA backtest for one cointegrated pair.

    Parameters
    ----------
    lag_name    : identifier used for logging / output filenames.
    assets      : [symbol_A, symbol_B].
    coint_vec   : raw Johansen eigenvector [β₀, β₁] (initial hint, re-estimated).
    multipliers : [mult_A, mult_B] contract point values.
    params      : dict from backtest_params.json plus WFA keys.
    prices_dir  : directory containing <symbol>.csv files.
    output_dir  : where CSV / PNG outputs are written for this lag.
    initial_cash: starting account balance in USD.

    Returns
    -------
    dict with key "equity" → pd.Series (indexed by date) or {} on failure.
    """
    sym_a, sym_b = assets[0], assets[1]
    mult_a = multipliers[0] if len(multipliers) > 0 else 1.0
    mult_b = multipliers[1] if len(multipliers) > 1 else 1.0

    in_sample     = int(params.get("in_sample",     500))
    out_of_sample = int(params.get("out_of_sample",  50))
    min_bars      = in_sample + out_of_sample

    log.info("WFA backtest: %s  (%s / %s)", lag_name, sym_a, sym_b)

    # ── load & align price data ───────────────────────────────────────────
    try:
        df_a = read_price_df(prices_dir, sym_a)
        df_b = read_price_df(prices_dir, sym_b)
    except FileNotFoundError as exc:
        log.error("Skipping %s — %s", lag_name, exc)
        return {}

    if log_price:
        df_a = clamp_ohlc(np.exp(df_a))
        df_b = clamp_ohlc(np.exp(df_b))

    df_a, df_b = align_pair(df_a, df_b)

    if len(df_a) < min_bars:
        log.warning(
            "Skipping %s — only %d aligned bars (need %d).",
            lag_name, len(df_a), min_bars,
        )
        return {}

    # ── NautilusTrader objects ─────────────────────────────────────────────
    size_prec = 0 if integer_qty else SIZE_PREC
    use_futures = integer_qty

    # ── fee / slippage ─────────────────────────────────────────────────────
    raw_fee      = float(params.get("fee",      0.0))
    raw_slippage = float(params.get("slippage", 0.0))

    venue_fee_model, instr_fee = configure_venue_fee_model(
        lag_name, use_futures, raw_fee, raw_slippage, initial_cash
    )

    # ── create instruments and bars ────────────────────────────────────────
    instr_a, instr_b, bars_a, bars_b, iid_a, iid_b = \
        create_instruments_and_bars(
            sym_a, sym_b, mult_a, mult_b, df_a, df_b, 
            use_futures, size_prec, instr_fee
        )

    # ── BacktestEngine ────────────────────────────────────────────────────
    engine = create_backtest_engine(lag_name)

    # ── audit fixes 3 to 5: actual-contract market data and cost model ─────
    market = None
    market_dir = params.get("market_dir")
    if market_dir and use_futures:
        from src.engine.backtest.market import PairMarket
        from src.engine.backtest.costs import AuditFeeModel
        point_values = params.get("point_values") or [mult_a, mult_b]
        market = PairMarket.from_dir(str(market_dir), [sym_a, sym_b], point_values, VENUE_NAME)
        if market is None:
            log.warning("%s: market_dir given but <symbol>_market.csv files not found; costs as delivered.", lag_name)
        else:
            venue_fee_model = AuditFeeModel(
                market,
                fee_per_contract   = raw_fee,
                ticks_per_contract = float(params.get("cost_ticks", 0.0)),
                impact_y           = float(params.get("impact_y", 0.0)),
                adv_window         = int(params.get("adv_window", 20)),
                impact_on_spread   = bool(params.get("impact_on_spread", False)),
            )

    engine.add_venue(
        venue                  = Venue(VENUE_NAME),
        oms_type               = OmsType.NETTING,
        account_type           = AccountType.MARGIN,
        base_currency          = USD,
        starting_balances      = [Money(initial_cash, USD)],
        fee_model              = venue_fee_model,
    )

    engine.add_instrument(instr_a)
    engine.add_instrument(instr_b)
    engine.add_data(bars_a)
    engine.add_data(bars_b)

    # ── strategy ──────────────────────────────────────────────────────────
    strategy_cfg = WFAStrategyConfig(
        instrument_id_a = iid_a,
        instrument_id_b = iid_b,
        mult_a          = mult_a,
        mult_b          = mult_b,
        in_sample       = in_sample,
        out_of_sample   = out_of_sample,
        entry_z         = float(params.get("entry_z",       2.0)),
        exit_z          = float(params.get("exit_z",        0.0)),
        stop_loss_z     = float(params.get("stop_loss_z",   6.0)),
        risk_pct        = float(params.get("risk_pct",      0.03)),
        initial_cash    = initial_cash,
        johansen_filter = bool(params.get("johansen_filter", True)),
        johansen_cv     = int(params.get("johansen_cv",     95)),
        integer_qty     = integer_qty,
        max_holding_period_days = int(params.get("max_holding_period_days", 0)),
        # Half-life filtering parameters
        halflife_filter_enabled = bool(params.get("halflife_filter_enabled", True)),
        rolling_window_days = int(params.get("rolling_window_days", 20)),
        max_halflife_days = int(params.get("max_halflife_days", 15)),
        # Audit switches (all off unless the parameter file turns them on)
        sync_legs          = bool(params.get("sync_legs", False)),
        fill_lag_bars      = int(params.get("fill_lag_bars", 0)),
        max_participation  = float(params.get("max_participation", 0.0)),
        adv_window         = int(params.get("adv_window", 20)),
        charge_rolls       = bool(params.get("charge_rolls", False)),
        size_on_entry_z    = bool(params.get("size_on_entry_z", False)),
        max_gross_leverage = float(params.get("max_gross_leverage", 0.0)),
        beta_policy        = str(params.get("beta_policy", "abs")),
        beta_min           = float(params.get("beta_min", 0.2)),
        beta_max           = float(params.get("beta_max", 5.0)),
        fixed_beta         = float(params.get("fixed_beta", 0.0)),
    )
    strategy = WFAStrategy(config=strategy_cfg)
    if market is not None and hasattr(strategy, "attach_market"):
        strategy.attach_market(market)
    engine.add_strategy(strategy)

    # ── run ───────────────────────────────────────────────────────────────
    engine.run()

    # ── collect results ───────────────────────────────────────────────────
    if not strategy.rec_dates:
        log.warning("%s: no recorded bars after run.", lag_name)
        engine.dispose()
        return {}

    dates_idx = pd.to_datetime(strategy.rec_dates)

    equity_s  = pd.Series(strategy.rec_equity,   index=dates_idx, name="equity")
    spread_s  = pd.Series(strategy.rec_spreads,  index=dates_idx, name="spread")
    zscore_s  = pd.Series(strategy.rec_zscores,  index=dates_idx, name="zscore")
    pricea_s  = pd.Series(strategy.rec_prices_a, index=dates_idx, name="price_a")
    priceb_s  = pd.Series(strategy.rec_prices_b, index=dates_idx, name="price_b")

    # deduplicate (NautilusTrader may fire on_bar twice for edge dates)
    for s in (equity_s, spread_s, zscore_s, pricea_s, priceb_s):
        s = s[~s.index.duplicated(keep="last")]

    # ── save timeseries CSV ───────────────────────────────────────────────
    save_timeseries(
        output_dir, dates_idx, pricea_s, priceb_s, 
        spread_s, zscore_s, equity_s
    )

    # ── custom matplotlib chart ───────────────────────────────────────────
    if params.get("make_chart", True):
        generate_chart(
            lag_name, sym_a, sym_b, strategy, output_dir,
            initial_cash, in_sample, out_of_sample, params
        )

    # ── audit records: cost breakdown, volume caps, rolls, estimation windows ──
    if market is not None:
        pd.DataFrame(venue_fee_model.records).to_csv(os.path.join(output_dir, "cost_breakdown.csv"), index=False)
        pd.DataFrame(getattr(strategy, "rec_caps", [])).to_csv(os.path.join(output_dir, "liquidity_caps.csv"), index=False)
        pd.DataFrame(getattr(strategy, "rec_rolls", [])).to_csv(os.path.join(output_dir, "rolls.csv"), index=False)

    # ── official NautilusTrader reporting ─────────────────────────────────
    off_positions_df, off_fills_df, off_account_df = \
        save_engine_reports(engine, output_dir)

    # Official performance stats from the engine's PortfolioAnalyzer
    analyzer       = engine.portfolio.analyzer
    off_stats_ret  = analyzer.get_performance_stats_returns()
    off_stats_gen  = analyzer.get_performance_stats_general()
    for line in analyzer.get_stats_returns_formatted():
        log.info("[%s]  %s", lag_name, line)

    engine.dispose()

    # ── trade log & metrics ──────────────────────────────────────────────
    trades_df = extract_trades(strategy.rec_signals, equity_s)

    perf = save_performance_metrics(
        analyzer, lag_name, equity_s, trades_df,
        off_stats_ret, off_stats_gen, output_dir,
        lag_name, assets
    )

    return {
        "equity":    equity_s,
        "lag_name":  lag_name,
        "assets":    assets,
        "metrics":   perf,
        "trades_df": trades_df,
        "signals":   strategy.rec_signals,
    }