"""Cross-check the front series (electronic UTC-day closes from the team's dataset) against settlement prices:
Bloomberg generic contracts in doc/columbia/full_new_data.csv (main) and the WRDS oats series in research/cb_zo_wrds (data).
Usage: crosscheck_prices.py <main_root> <data_root> <fronts_dir> <outdir>"""
import sys, pandas as pd, numpy as np
main, data, fronts, out = sys.argv[1:5]
pd.set_option('display.width', 250, 'display.max_columns', 40)
bb = pd.read_csv(main + '/doc/columbia/full_new_data.csv', low_memory=False)
print(sorted(bb.commodity.dropna().unique()))
rows = []
CODE = {'CT': ['CT'], 'ZO': ['O', 'O ', 'ZO'], 'ZR': ['RR', 'ZR']}
MON = dict(zip(['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'], 'FGHJKMNQUVXZ'))
for sym, codes in CODE.items():
    m = pd.read_csv(f'{fronts}/{sym}_front_mapping.csv', dtype={'date': str}).set_index('date')
    x = bb[bb.commodity.isin(codes) & bb.date.notna()].copy()
    if x.empty: print(sym, 'not in the Bloomberg file'); continue
    x['date'] = x.date.astype(str).str[:10]
    # contract month of each generic row, e.g. "'MAR 21" -> H1
    cm = x.current_contract_month_yr.astype(str).str.replace("'", '').str.strip()
    x['code'] = cm.str[:3].map(MON) + cm.str[-1]
    mm = m.raw_symbol.str.strip().str.extract(r'([FGHJKMNQUVXZ])0*(\d+)!?$')
    m['code'] = mm[0] + mm[1].str[-1]
    j = m.reset_index().merge(x[['date', 'code', 'px_settle', 'generic_index']], on=['date', 'code'], how='inner').drop_duplicates('date')
    j['diff_pct'] = 100 * (j.raw_close / j.px_settle - 1)
    r1 = np.log(j.raw_close).diff(); r2 = np.log(j.px_settle).diff(); same = j.code == j.code.shift(1)
    rows.append(dict(symbol=sym, source='Bloomberg settlement, same contract', days_matched=len(j), of_days=len(m), median_abs_diff_pct=j.diff_pct.abs().median(),
                     p95_abs_diff_pct=j.diff_pct.abs().quantile(.95), max_abs_diff_pct=j.diff_pct.abs().max(), daily_return_corr=r1[same].corr(r2[same])))
w = pd.read_csv(data + '/research/cb_zo_wrds/processed/aligned_daily.csv', dtype={'date': str})
m = pd.read_csv(f'{fronts}/ZO_front_mapping.csv', dtype={'date': str})
mm = m.raw_symbol.str.extract(r'ZO([FGHJKMNQUVXZ])(\d)'); m['cmonth'] = pd.to_datetime(m.expiration).dt.strftime('%Y%m').astype(float)
j = m.merge(w[['date', 'ZO_Settlement', 'ZO_CMONTH', 'ZO_Volume']], on='date'); j = j[j.cmonth == j.ZO_CMONTH]
j['diff_pct'] = 100 * (j.raw_close / j.ZO_Settlement - 1); r1 = np.log(j.raw_close).diff(); r2 = np.log(j.ZO_Settlement).diff(); same = j.raw_symbol == j.raw_symbol.shift(1)
rows.append(dict(symbol='ZO', source='WRDS settlement, same contract month', days_matched=len(j), of_days=int((m.date <= w.date.max()).sum()), median_abs_diff_pct=j.diff_pct.abs().median(),
                 p95_abs_diff_pct=j.diff_pct.abs().quantile(.95), max_abs_diff_pct=j.diff_pct.abs().max(), daily_return_corr=r1[same].corr(r2[same])))
R = pd.DataFrame(rows); R.to_csv(out + '/price_crosscheck.csv', index=False); print(R.round(3).to_string(index=False))
