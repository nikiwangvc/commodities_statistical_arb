"""Post-hoc raw-contract ledger; signals and source-close execution dates stay fixed."""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('repo_math', ROOT / 'src/engine/data/math_utils.py')
repo_math = importlib.util.module_from_spec(spec)
spec.loader.exec_module(repo_math)
MULT = {'CB': 200., 'CSC': 20000., 'ZO': 50.}


def metrics(e):
    r = e.pct_change().dropna()
    tr = float(e.iloc[-1] / e.iloc[0] - 1)
    sd = r.std(ddof=1)
    return dict(total_return=tr, cagr=float(max(0., 1+tr)**(252/len(r))-1),
                max_drawdown=float((e/e.cummax()-1).min()),
                sharpe=float(r.mean()/sd*math.sqrt(252)) if sd > 0 else 0.)


class Prices:
    def __init__(self, directory, dated):
        self.front = {s: pd.read_csv(directory / f'{s}_unadjusted.csv').set_index('date') for s in MULT}
        self.rolls = pd.read_csv(directory / 'roll_schedule.csv')
        self.rolls = self.rolls[self.rolls.series == 'front']
        multipliers = pd.read_csv(directory / 'multipliers.csv').set_index('symbol')
        for s, m in MULT.items():
            assert multipliers.loc[s, 'usd_per_1_quoted_price_unit_per_contract'] == m
        bars = pd.read_csv(dated, usecols=['ts_event', 'raw_symbol', 'close'])
        bars['date'] = bars.ts_event.str[:10]
        assert not bars.duplicated(['raw_symbol', 'date']).any(), 'Ambiguous dated close'
        self.bars = {s: g.set_index('date').close.sort_index() for s, g in bars.groupby('raw_symbol')}
        self.missing = []

    def contract(self, sym, day):
        f = self.front[sym]
        return f.loc[f.index <= day].iloc[-1].raw_symbol

    def price(self, contract, day, context):
        b = self.bars[contract]
        available = b.loc[(b.index <= day) & b.notna() & np.isfinite(b) & (b > 0)]
        if available.empty:
            raise ValueError(f'No historical raw price: {contract} {day}')
        observed = available.index[-1]
        price = float(available.iloc[-1])
        stale = observed != day
        if stale:
            self.missing.append(dict(context=context, date=day, contract=contract,
                                     observed_date=observed, close=price, stale=True))
        return price, observed, stale


def run_pair(pair, mode, args, prices, cfg):
    base = args.v1_dir / pair
    original = json.loads((base / 'summary.json').read_text())
    assets = original['assets']
    days = pd.read_csv(base / 'daily_equity.csv').date.tolist()
    fills = pd.read_csv(base / 'fills.csv')
    trades = pd.read_csv(base / 'trades.csv')
    sizing = pd.read_csv(base / 'sizing_audit.csv')
    signals = pd.read_csv(base / 'signal_trades.csv')
    assert len(trades) == len(sizing) == len(signals)
    entries, exits = {}, {}
    for i, t in trades.iterrows():
        en = fills[fills.fill_time == t.ts_opened]
        ex = fills[fills.fill_time == t.ts_closed]
        assert en.source_date.nunique() == ex.source_date.nunique() == 1
        for sym in assets:
            entry_leg = en[en.instrument_id == sym+'.SIM']
            exit_leg = ex[ex.instrument_id == sym+'.SIM']
            assert entry_leg.side.nunique() == exit_leg.side.nunique() == 1
            assert entry_leg.side.iloc[0] != exit_leg.side.iloc[0]
            assert entry_leg.last_qty.sum() == exit_leg.last_qty.sum()
        entries[en.source_date.iloc[0]] = (i, en)
        exits[ex.source_date.iloc[0]] = i
    relevant_rolls = prices.rolls[prices.rolls.symbol.isin(assets)]
    # Process every roll on its actual source date, even if the paired metric calendar omits it.
    timeline = sorted(set(days) | {d for d in relevant_rolls.roll_date if days[0] <= d <= days[-1]})
    equity = float(cfg['initial_cash'])
    positions, daily, segments, events, results, sizes = {}, [], [], [], [], []
    trade_id = None
    trade_start = None
    fees_total = 0.
    for day in timeline:
        day_gross, day_fees = 0., 0.
        def event(sym, contract, qty, kind, price):
            nonlocal day_fees
            fee = abs(qty)*2.
            day_fees += fee
            events.append(dict(date=day, trade=trade_id+1, symbol=sym, contract=contract,
                               signed_qty=qty, event=kind, raw_close=price, fee=fee))
        def close_segment(sym, kind):
            p = positions[sym]
            px, obs, stale = prices.price(p['contract'], day, f'{pair}/{mode}/{kind}')
            event(sym, p['contract'], -p['qty'], kind, px)
            gross = p['qty']*MULT[sym]*(px-p['entry_price'])
            segments.append(dict(trade=trade_id+1, symbol=sym, contract=p['contract'],
                                 signed_qty=p['qty'], entry_date=p['entry_date'], exit_date=day,
                                 entry_raw=p['entry_price'], exit_raw=px,
                                 entry_stale=p['entry_stale'], exit_stale=stale,
                                 gross_pnl=gross, fees=abs(p['qty'])*4.,
                                 net_pnl=gross-abs(p['qty'])*4., exit_reason=kind))
        for sym, p in list(positions.items()):
            px, _, _ = prices.price(p['contract'], day, f'{pair}/{mode}/mark')
            day_gross += p['qty']*MULT[sym]*(px-p['last'])
            p['last'] = px
            # Exit at the old contract close; no pointless roll/reopen on a flat date.
            if day not in exits:
                new = prices.contract(sym, day)
                if new != p['contract']:
                    close_segment(sym, 'roll_close')
                    newpx, _, stale = prices.price(new, day, f'{pair}/{mode}/roll_open')
                    event(sym, new, p['qty'], 'roll_open', newpx)
                    positions[sym] = dict(contract=new, qty=p['qty'], last=newpx,
                                          entry_price=newpx, entry_date=day, entry_stale=stale)
        equity += day_gross
        if day in exits:
            assert trade_id == exits[day]
            for sym in list(positions):
                close_segment(sym, 'exit')
            positions.clear()
        if day in entries:
            assert not positions
            trade_id, en = entries[day]
            trade_start = equity
            row = sizing.iloc[trade_id]
            signal = str(row.signal_date)
            assert signal == signals.iloc[trade_id].entry_date
            raw = [prices.price(prices.contract(s, signal), signal, f'{pair}/{mode}/sizing')[0] for s in assets]
            nav = equity  # all prior trade fees are already reflected in this ledger NAV
            if mode == 'resized':
                q = repo_math.dollar_neutral_qty(nav, cfg['params']['risk_pct'],
                    cfg['params']['stop_loss_z']-cfg['params']['entry_z'], row.sigma,
                    raw[0], MULT[assets[0]], raw[1], MULT[assets[1]], row.beta)
                quantities = [float(round(x)) for x in q]
                assert min(quantities) >= 1
            else:
                quantities = [float(en[en.instrument_id == s+'.SIM'].last_qty.sum()) for s in assets]
            sizes.append(dict(trade=trade_id+1, signal_date=signal, nav=nav,
                              raw_signal_a=raw[0], raw_signal_b=raw[1], qty_a=quantities[0], qty_b=quantities[1],
                              sigma=float(row.sigma), beta=float(row.beta)))
            for sym, qty in zip(assets, quantities):
                sign = 1 if en[en.instrument_id == sym+'.SIM'].side.iloc[0] == 'BUY' else -1
                contract = prices.contract(sym, day)
                px, _, stale = prices.price(contract, day, f'{pair}/{mode}/entry')
                event(sym, contract, qty*sign, 'entry', px)
                positions[sym] = dict(contract=contract, qty=qty*sign, last=px,
                                      entry_price=px, entry_date=day, entry_stale=stale)
        equity -= day_fees
        fees_total += day_fees
        if day in exits:
            results.append(dict(trade=trade_id+1, signal_date=signals.iloc[trade_id].entry_date,
                entry_fill_time=trades.iloc[trade_id].ts_opened, exit_fill_time=trades.iloc[trade_id].ts_closed,
                net_pnl=equity-trade_start))
        gross_notional = sum(abs(p['qty'])*MULT[s]*p['last'] for s,p in positions.items())
        daily.append(dict(date=day, equity=equity, gross_pnl=day_gross, fees=day_fees,
                          gross_notional=gross_notional, gross_leverage=gross_notional/equity,
                          metric_observation=day in days))
    assert not positions
    assert math.isclose(sum(x['net_pnl'] for x in segments), equity-cfg['initial_cash'], abs_tol=1e-7)
    assert math.isclose(sum(x['net_pnl'] for x in results), equity-cfg['initial_cash'], abs_tol=1e-7)
    daily = pd.DataFrame(daily)
    summary = metrics(daily.set_index('date').loc[days].equity)
    summary.update(completed_spread_trades=len(results), win_rate=sum(t['net_pnl']>0 for t in results)/len(results),
                   commissions_usd=fees_total, max_daily_gross_leverage=float(daily.gross_leverage.max()))
    dest = args.out_dir / pair / mode
    dest.mkdir(parents=True, exist_ok=True)
    for name, data in [('daily_equity', daily), ('segments', segments), ('events', events), ('trades', results), ('sizing', sizes)]:
        pd.DataFrame(data).to_csv(dest / f'{name}.csv', index=False)
    (dest/'summary.json').write_text(json.dumps(summary, indent=2)+'\n')
    return summary, segments, results


def table(rows):
    keys = ['total_return','cagr','max_drawdown','sharpe','completed_spread_trades','win_rate','commissions_usd','max_daily_gross_leverage']
    lines = ['| ledger | total return | CAGR | max DD | Sharpe | trades | win rate | fees USD | max gross leverage |',
             '|---|---|---|---|---|---|---|---|---|']
    for name, row in rows:
        lines.append('| '+name+' | '+' | '.join(str(row[k]) for k in keys)+' |')
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--v1-dir', type=Path, required=True)
    ap.add_argument('--prices-dir', type=Path, required=True)
    ap.add_argument('--dated-bars', type=Path, required=True)
    ap.add_argument('--out-dir', type=Path, default=ROOT/'data/future/backtest/pdf14_cb_csc_zo_20261105/real_contract')
    ap.add_argument('--doc', type=Path, default=ROOT/'doc/replication/real_contract_pnl.md')
    args = ap.parse_args()
    cfg = json.loads((ROOT/'src/config/replication/pdf14_cb_csc_zo_v1.json').read_text())
    prices = Prices(args.prices_dir, args.dated_bars)
    doc = ['# Real-contract P&L ledger: CB/CSC and CSC/ZO', '',
           'Post-hoc T4 audit. Returns and win rates are fractions; numbers below are unrounded Python outputs. Each pair starts with $10,000,000.', '',
           'Signals, frozen beta/sigma, directions and execution times are V1. A fill timestamp D+1 uses the raw source-date D close (publication lag preserved), not the following day’s close. Same qty aggregates V1 partial fills. Resized calls the unchanged repo `dollar_neutral_qty` with 5% risk, stop distance 4−2, raw signal-date front prices, current ledger NAV and Python integer rounding. Positions retain those quantities through rolls.', '',
           'At a front roll, the old dated contract is marked and closed and the new dated contract opened at their respective raw closes, charging $2 per contract per side. A final exit closes the contract owned before that close without reopening it. Daily metrics retain V1’s paired observation calendar; intervening roll dates are processed and included in peak leverage. Futures equity changes by variation P&L less fees; there is no cash purchase of notional. Sharpe uses rf 0, sqrt(252), ddof 1; CAGR uses 252 / number of daily returns. Trades count spread round trips, not roll segments.', '']
    output = {}
    for pair in ['CBCSC', 'CSCZO']:
        baseline = json.loads((args.v1_dir/pair/'summary.json').read_text())
        rows = [('V1 (adjusted; summary.json)', baseline)]
        detail = []
        output[pair] = {}
        for mode in ['same_qty','resized']:
            summary, segments, results = run_pair(pair, mode, args, prices, cfg)
            rows.append((mode, summary))
            output[pair][mode] = summary
            detail += [f'### {mode}', '', '| trade | net P&L USD |', '|---|---|']
            detail += [f"| {r['trade']} | {r['net_pnl']} |" for r in results]
            detail += ['', 'Contract segments (signed quantity; each row includes entry and exit fees):', '',
                       '| trade | contract | qty | entry source date | exit source date | entry raw | exit raw | gross P&L USD | fees USD | net P&L USD | exit |',
                       '|---|---|---|---|---|---|---|---|---|---|---|']
            for s in segments:
                detail.append('| '+' | '.join(str(s[k]) for k in ['trade','contract','signed_qty','entry_date','exit_date','entry_raw','exit_raw','gross_pnl','fees','net_pnl','exit_reason'])+' |')
            detail += ['']
        doc += [f'## {pair}', '', table(rows), '', *detail]
    args.out_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(prices.missing, columns=['context','date','contract','observed_date','close','stale']).to_csv(args.out_dir/'stale_prices.csv', index=False)
    doc += ['## Interpretation and caveats', '',
            '- Ratio-adjusted prices are useful for signals but change the dollar price level and contract P&L. Same qty isolates re-marking while leaving all V1 orders fixed.',
            '- Resizing changes integer quantities because raw signal-date notionals differ; subsequent trades also use the revised ledger NAV. Beta and sigma remain V1 estimates from adjusted series, so this is not a refit or a new signal backtest.',
            '- Explicit roll close/open fees are additional to V1 entry/exit commissions. Roll price gaps themselves are not booked as profit: each contract earns only its own close-to-close changes.',
            f'- Missing-price requests: {len(prices.missing)}; every request is logged in `stale_prices.csv` with observation date and stale flag. Historical lookup uses only the same dated contract’s last observed close at or before the requested date; it never fills from a future close. Segment CSVs also flag stale entry/exit prices. Unchanged V1 schedules and the input front-roll selection are inherited assumptions, not proof of live executability.',
            '- No slippage, financing, monthly drawdown gate or capacity restriction is added. Only one and two spread trades are observed; these results do not establish an investment edge.', '', '## Reproduce', '',
            'Merged `pu/cb-csc-zo-replication` before running. Config: `src/config/replication/pdf14_cb_csc_zo_v1.json`; src files were read only. V1 manifest is retained in the input directory.', '', '```powershell',
            '& "C:/Users/25408/miniconda3/envs/statarb/python.exe" scripts/real_contract_ledger.py ' + ' '.join(f'--{k.replace("_","-")} "{getattr(args,k).as_posix()}"' for k in ['v1_dir','prices_dir','dated_bars','out_dir','doc']),
            '```', '', 'Outputs: `data/future/backtest/pdf14_cb_csc_zo_20261105/real_contract/` (gitignored): per pair/mode daily equity, events, contract segments, trades, sizing and summary; top-level stale-price log and input provenance.', '']
    args.doc.write_text('\n'.join(doc), encoding='utf-8')
    sources = [args.v1_dir/'manifest.json', args.prices_dir/'roll_schedule.csv', args.prices_dir/'multipliers.csv', ROOT/'src/config/replication/pdf14_cb_csc_zo_v1.json', ROOT/'src/engine/data/math_utils.py']
    sources += [args.prices_dir/f'{s}_unadjusted.csv' for s in MULT]
    sources += [args.v1_dir/pair/f for pair in ['CBCSC','CSCZO'] for f in ['summary.json','fills.csv','trades.csv','daily_equity.csv','signal_trades.csv','sizing_audit.csv']]
    sources.append(args.dated_bars)
    provenance = {str(p): hashlib.file_digest(p.open('rb'), 'sha256').hexdigest() for p in sources}
    (args.out_dir/'provenance.json').write_text(json.dumps(provenance, indent=2)+'\n')
    print(json.dumps(output, indent=2))


if __name__ == '__main__':
    main()
