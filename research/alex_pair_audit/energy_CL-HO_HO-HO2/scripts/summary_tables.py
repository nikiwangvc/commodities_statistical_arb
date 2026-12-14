"""Final tables: as-is vs legs-aligned, leverage, stop-loss overshoot, documented slippage, P&L cross-check from fills.
Usage: summary_tables.py <outdir>"""
import sys, os, ast, pandas as pd, numpy as np
out = sys.argv[1]; pd.set_option('display.width', 260, 'display.max_columns', 40)
MULT = {'CL': 1000.0, 'HO': 42000.0, 'HO2': 42000.0}
rows, stops = [], []
for mode, d0 in [('as_is', 'engine'), ('legs_aligned', 'engine_fixlag')]:
    for run in sorted(os.listdir(f'{out}/{d0}')):
        variant, win, pair = run.split('_', 2); d = f'{out}/{d0}/{run}'
        ts = pd.read_csv(d + '/timeseries.csv', parse_dates=['date']).set_index('date'); eq = ts.equity
        f = pd.read_csv(d + '/nt_fills.csv'); f['sym'] = f.instrument_id.str.split('.').str[0]
        f['mult'] = f.sym.map(MULT); f['notional'] = f.filled_qty * f.avg_px * f.mult
        f['fee'] = f.commissions.apply(lambda x: sum(float(y.split()[0]) for y in ast.literal_eval(x)))
        f['date'] = pd.to_datetime(f.ts_last).dt.tz_localize(None).dt.normalize()
        sign = np.where(f.side == 'SELL', 1.0, -1.0)
        pnl_from_fills = float((sign * f.notional).sum() - f.fee.sum())           # flat at the end, so this is realised P&L
        tr = pd.read_csv(d + '/trades.csv')
        lev = [f[f.date == pd.Timestamp(e)].notional.sum() / eq.loc[pd.Timestamp(e)] for e in tr.entry_date]
        m = pd.read_csv(d + '/metrics.csv').iloc[0]
        tot = eq.iloc[-1] - eq.iloc[0]; slip = 0.003 * f.notional.sum()
        yrs = (len(eq) - 1) / 252
        rows.append(dict(mode=mode, stitch=variant, window=win, pair=pair, total_ret_pct=100 * tot / eq.iloc[0], sharpe=m.sharpe, max_dd_pct=100 * m.max_drawdown,
                         trades=len(tr), win_rate_pct=100 * (tr.pnl > 0).mean(), avg_hold_d=tr.holding_days.mean(), median_gross_x_nav=np.median(lev), max_gross_x_nav=np.max(lev),
                         fees_charged_pct=100 * f.fee.sum() / eq.iloc[0], doc_slippage_pct=100 * slip / eq.iloc[0], ret_after_doc_slip_pct=100 * (tot - slip) / eq.iloc[0],
                         pnl_check_fills_vs_equity=pnl_from_fills / tot if abs(tot) > 1 else np.nan))
        for _, t in tr[tr.action == 'stop_loss'].iterrows():
            stops.append(dict(mode=mode, stitch=variant, window=win, pair=pair, entry=t.entry_date, exit=t.exit_date, days=t.holding_days, loss_pct_nav=round(100 * t.pnl_pct, 2)))
A = pd.DataFrame(rows); A.to_csv(out + '/final_summary.csv', index=False)
print(A.round(2).to_string(index=False)); print()
St = pd.DataFrame(stops); St.to_csv(out + '/stop_loss_trades.csv', index=False)
print('stop-loss exits (target loss per trade = 5% of NAV): n =', len(St), ' mean loss %.2f%%  worst %.2f%%  share worse than -5%%: %.0f%%' % (St.loss_pct_nav.mean(), St.loss_pct_nav.min(), 100 * (St.loss_pct_nav < -5).mean()))
print(St.to_string(index=False))
