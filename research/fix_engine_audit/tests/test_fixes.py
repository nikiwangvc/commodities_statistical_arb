"""Tests for the audit fixes. Run from the repository root:  python -m pytest research/fix_engine_audit/tests -q"""
import json, math, os, sys, types
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
sys.path.insert(0, ROOT)
os.environ.setdefault('MPLCONFIGDIR', '/tmp/mpl')


# ── fix 2: stitcher ──────────────────────────────────────────────────────────────────────────────────────
def _synthetic_chain(n=14, history_days=180):
    """Monthly contracts, each with six months of daily bars. Volume identifies the contract (1000 - k)."""
    # Loaded by path: the package __init__ imports the Interactive Brokers client, which the test does not need.
    import importlib.util
    spec = importlib.util.spec_from_file_location('stitcher_ratio', os.path.join(ROOT, 'src/brokers/ib/continuous/stitcher_ratio.py'))
    st = importlib.util.module_from_spec(spec); spec.loader.exec_module(st)
    today = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    chain, vault = [], {}
    for k in range(n):
        expiry = today - timedelta(days=30 * (n - 4 - k))
        key = expiry.strftime('%Y%m%d')
        days = pd.date_range(expiry - timedelta(days=history_days), min(expiry, today), freq='D')
        px = 100.0 + 0.5 * k
        vault[key] = pd.DataFrame({'date': days, 'open': px, 'high': px, 'low': px, 'close': px, 'volume': 1000 - k})
        chain.append({'contract': types.SimpleNamespace(lastTradeDateOrContractMonth=key, localSymbol=f'K{k}'), 'expiry': expiry})
    return st, vault, pd.DataFrame(chain)


def test_stitcher_front_and_second_hold_different_contracts():
    st, vault, chain = _synthetic_chain()
    front, back = st.stitch_ratio(vault, chain, years=1, roll_days=5)
    m = front.merge(back, on='date', suffixes=('_f', '_b'))
    assert len(m) > 200
    assert (m.volume_f != m.volume_b).all(), 'front and second month must never be the same contract'
    assert (m.volume_f - m.volume_b == 1).mean() > 0.95, 'second month is the contract after the front'


def test_stitcher_previous_behaviour_is_reproduced_without_the_bound():
    st, vault, chain = _synthetic_chain()
    front, back = st.stitch_ratio(vault, chain, years=1, roll_days=5, bound_segments=False)
    m = front.merge(back, on='date', suffixes=('_f', '_b'))
    assert (m.volume_f == m.volume_b).mean() > 0.5, 'as delivered, both series mostly hold one contract'


# ── fix 6: size and leverage ─────────────────────────────────────────────────────────────────────────────
def test_loss_at_stop_equals_risk_budget_when_sized_on_entry_z():
    from src.engine.data.math_utils import dollar_neutral_qty
    nav, risk, sigma, stop = 10_000_000.0, 0.05, 0.02, 4.0
    for z_entry in (0.6, 1.2, 1.9):
        qa, _ = dollar_neutral_qty(nav, risk, stop - z_entry, sigma, 100.0, 1.0, 100.0, 1.0, 1.0)
        loss = qa * 100.0 * sigma * (stop - z_entry)          # notional times spread move to the stop
        assert loss == pytest.approx(risk * nav, rel=1e-9)
        qa_old, _ = dollar_neutral_qty(nav, risk, stop - 2.0, sigma, 100.0, 1.0, 100.0, 1.0, 1.0)
        assert qa_old * 100.0 * sigma * (stop - z_entry) == pytest.approx(risk * nav * (stop - z_entry) / 2.0)


def test_gross_leverage_cap():
    from src.engine.data.math_utils import dollar_neutral_qty
    qa, qb = dollar_neutral_qty(1_000_000.0, 0.05, 2.0, 0.001, 50.0, 10.0, 25.0, 10.0, 1.0, max_gross_leverage=4.0)
    assert qa * 50.0 * 10.0 + qb * 25.0 * 10.0 == pytest.approx(4_000_000.0)


# ── fixes 4 and 5: costs on actual contracts ─────────────────────────────────────────────────────────────
def test_cost_model_on_actual_contracts(tmp_path):
    from src.engine.backtest.market import LegMarket, PairMarket
    from src.engine.backtest.costs import AuditFeeModel
    days = pd.bdate_range('2024-01-01', periods=40)
    rng = np.random.default_rng(0); raw = 100 * np.exp(np.cumsum(rng.normal(0, 0.02, 40)))
    pd.DataFrame({'date': days.strftime('%Y-%m-%d'), 'close': raw * 2.0, 'raw_close': raw, 'volume': 400,
                  'tick_size': 0.25, 'raw_symbol': ['X1'] * 20 + ['X2'] * 20}).to_csv(tmp_path / 'X_market.csv', index=False)
    leg = LegMarket(str(tmp_path / 'X_market.csv'), 50.0)
    d = days[30].date()
    assert leg.factor(d) == pytest.approx(2.0) and leg.actual_contracts(10, d) == pytest.approx(20.0)
    assert leg.rolled(days[20].date()) and not leg.rolled(days[21].date())
    market = PairMarket({'X.SIM': leg}); market.current_date = d
    model = AuditFeeModel(market, fee_per_contract=2.0, ticks_per_contract=1.0, impact_y=1.0)
    instrument = types.SimpleNamespace(id='X.SIM')
    money = model.get_commission(None, 10, None, instrument)
    q, sigma = 20.0, leg.sigma(d)
    expected = 2.0 * q + 0.25 * 50.0 * q + sigma * math.sqrt(q / 400.0) * q * leg.raw_close(d) * 50.0
    assert float(money.as_double()) == pytest.approx(expected, abs=0.01)


# ── fix 1: timing, on the engine itself ──────────────────────────────────────────────────────────────────
def _run(tmp_path, **switches):
    from src.engine.backtest.single_lag import run_single_lag
    rng = np.random.default_rng(1); n = 330
    days = pd.bdate_range('2023-01-02', periods=n).strftime('%Y-%m-%d')
    common = np.cumsum(rng.normal(0, 0.01, n)); noise = np.zeros(n)
    for i in range(1, n):
        noise[i] = 0.9 * noise[i - 1] + rng.normal(0, 0.004)
    pa, pb = 100 * np.exp(common + noise), 50 * np.exp(common)
    for s, p in (('AA', pa), ('BB', pb)):
        pd.DataFrame({'date': days, 'open': p, 'high': p, 'low': p, 'close': p, 'volume': 1000}).to_csv(tmp_path / f'{s}.csv', index=False)
    params = json.load(open(os.path.join(ROOT, 'src/config/backtest_params_future.json')))
    params.update(risk_pct=0.05, johansen_filter=False, make_chart=False, **switches)
    out = tmp_path / 'run'
    res = run_single_lag('T', ['AA', 'BB'], [1.0, -1.0], [100.0, 100.0], params, str(tmp_path), str(out),
                         initial_cash=10_000_000.0, integer_qty=True, log_price=False)
    t = pd.read_csv(out / 'timeseries.csv'); t['date'] = t.iloc[:, 0].astype(str).str[:10]
    b = pd.Series(np.round(pb, 6), index=days)
    fills = pd.read_csv(out / 'nt_fills.csv')
    return t.set_index('date').price_b.dropna(), b, fills, pd.Series(np.round(pa, 6), index=days)


def test_as_delivered_reads_leg_b_one_bar_late(tmp_path):
    pb_seen, b, _, _ = _run(tmp_path)
    assert np.isclose(pb_seen, b.shift(1).reindex(pb_seen.index), atol=1e-5).mean() == 1.0


def test_sync_legs_reads_both_legs_on_the_same_date_and_fills_at_next_close(tmp_path):
    pb_seen, b, fills, a = _run(tmp_path, sync_legs=True, fill_lag_bars=1)
    assert np.isclose(pb_seen, b.reindex(pb_seen.index), atol=1e-5).mean() == 1.0
    assert len(fills) >= 4
    days = list(b.index)
    for x in fills.itertuples():
        close = (a if x.instrument_id.startswith('AA') else b)[x.ts_last[:10]]
        assert abs(x.avg_px - close) < 1e-4
        lag = days.index(x.ts_last[:10]) - days.index(x.ts_init[:10])
        assert lag in (0, 1)        # 0 only for the liquidation at the end of the sample
