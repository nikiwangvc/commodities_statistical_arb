"""Detailed presentation (reference): findings on four pairs with the code excerpts, and next steps.
The simple deck (build_simple.py) is the one to present; this one holds the detail behind it.
Usage: build_detailed.py <main_branch_root> <fonts_node_modules_or_dash> <out_pdf>
Run from presentations/source/ (images are read from ./img)."""
import sys, os
from deck_lib import code, raw_code, fact, page, to_pdf

repo, fonts, out_pdf = sys.argv[1], (None if sys.argv[2] == '-' else sys.argv[2]), sys.argv[3]
EN, AG = 'energy_CL-HO_HO-HO2', 'agri_CT-ZO_ZO-ZR'
S = []  # (body, source line, dark)

# ---------------------------------------------------------------- 1. verdict
S.append((f"""
<div class="kicker" style="margin-top:36px">IEOR 4511 · Project p010 · Meeting of 6 November 2026</div>
<h1 style="margin-top:28px;max-width:1560px">Four pairs rerun on Nour’s engine: detailed findings and next steps</h1>
<p class="lead" style="max-width:1560px;font-size:30px;margin-top:26px">Engine unchanged, independent data. On the two energy pairs, the backtest profit in our runs comes from two effects: one in timing, one in the continuous series. On the two oats pairs, we do not see a relationship between the legs.</p>
<div class="tiles" style="margin-top:56px">
<div class="tile"><div class="lab">HO / HO2 · heating oil</div><div class="num" style="font-size:37px">+61% → +3% → −4%</div><div class="sub">as delivered → both legs on the same day → true front and second month</div></div>
<div class="tile"><div class="lab">CL / HO · crude, heating oil</div><div class="num" style="font-size:37px">+21% → −17% → −11%</div><div class="sub">same three steps, June 2020 to February 2026</div></div>
<div class="tile"><div class="lab">CT / ZO · cotton, oats</div><div class="num" style="font-size:37px">−9% to −7%</div><div class="sub">six runs, 1 to 9 trades. Report: +3.2% on 4 trades</div></div>
<div class="tile"><div class="lab">ZO / ZR · oats, rough rice</div><div class="num" style="font-size:37px">−4% to +6%</div><div class="sub">six runs, 2 to 10 trades. Report: +4.6% on 3 trades</div></div>
</div>
<div class="band" style="display:flex;gap:44px;align-items:flex-start"><div style="flex:0 0 auto"><b>Next week</b></div><div style="flex:1">1. Confirm both observations on Nour’s own price files: three checks of a few minutes each.</div><div style="flex:1">2. Get one file per contract since 2008, for 12 of the 14 pairs.</div><div style="flex:1">3. Test seven corrections, one at a time, and report how each moves each pair.</div></div>
""", 'Alexandre Amalric. Total returns from the engine’s own output; the last two tiles cover 20 November 2023 to 10 April 2026.', True))

# ---------------------------------------------------------------- 2. lag
S.append((f"""
<div class="kicker">Observation 1 · timing</div>
<h2>Leg B is read and filled one day late</h2>
<div class="cols">
<div class="col" style="flex:0 0 812px">
{code(repo, 'src/strategies/base/lifecycle.py', [(97, 106), (111, 112)], hl={98, 99, 101, 106})}
{fact('In words', 'The strategy wakes up only on leg A’s bar, then takes leg B from the cache. Leg B’s bar of that date has not arrived yet.')}
{fact('Measured', '<b>100% of days</b>: <code>price_b</code> is the previous close. <b>100% of fills</b>: leg B trades at the previous close.')}
{fact('Example', '8 October 2024: 205 HO2 sold at 2.1389, the close of 7 October, when HO2 closed at 2.0577. About $699,000, or 7% of the account.')}
{fact('Possible correction', 'Act on a date only when both bars carry that date.')}
</div>
<div class="col" style="flex:1">
<img class="chart" src="img/pdf_lag_half.png" style="width:888px;height:506px" alt="Account value for HO/HO2 and CL/HO: as delivered +61% and +21%; both legs on the same day +3% and −17%; same day and true roll −4% and −11%.">
<p class="t" style="font-size:20px;color:#4A5568">Blue: Nour’s engine as delivered. Orange: the same engine, with leg B’s file stamped one day earlier so that both legs are read on the same day. Green: same, on a true front and second month roll.</p>
<p class="t" style="font-size:20px;color:#4A5568">The team measured the same effect on GC/GC2 (test branch): <b>+56.7%</b> as delivered, <b>−13.8%</b> with the timing corrected.</p>
</div>
</div>
""", f'Chart: equity column of {EN}/engine_runs/*/timeseries.csv; runs by run_engine.py and run_engine_fixlag.py on doc/columbia/full_new_data.csv, June 2020 to February 2026. Team figures: data/future/backtest/gc_gc2_timing_ab_20261102/comparison.csv.', False))

# ---------------------------------------------------------------- 3. stitcher
S.append((f"""
<div class="kicker">Observation 2 · continuous series</div>
<h2>In our rebuild, “front” and “second” hold the same contract on 93% of days</h2>
<div class="cols">
<div class="col" style="flex:0 0 812px">
{code(repo, 'src/brokers/ib/continuous/stitcher_ratio.py', [(518, 520), (544, 549)], hl={519, 520, 546})}
{fact('In words', 'Each contract gives every bar before its roll date, with no lower bound. Where dates overlap, the first segment added wins, and that is the later contract. Both series end up on the furthest contract that has data.')}
{fact('Measured', 'Same contract in both series on <b>92.7%</b> of days for heating oil and 92.2% for crude (79.9% and 78.6% over the report’s window). <b>27 of 28</b> HO/HO2 trades were one contract against itself.')}
{fact('Possible correction', 'Start each segment at the previous roll date.')}
</div>
<div class="col" style="flex:1">
<img class="chart" src="img/pdf_same_contract_half.png" style="width:888px;height:506px" alt="Gap between HO and HO2. With a true front and second month the gap moves every day. In the stitched data the gap is flat for weeks and steps at each contract switch.">
<p class="t" style="font-size:20px;color:#4A5568">A flat blue line means one contract on both legs; a step is a contract switch. With the one-day lag, the backtest earns money by trading a contract against itself at two different closes.</p>
<p class="t" style="font-size:20px;color:#4A5568">Depends on six months of bars per contract, the downloader’s default: <b>to confirm on Nour’s price files</b>.</p>
</div>
</div>
""", f'Chart: log HO minus log HO2 from {EN}/prices/ (HO_repo_stitcher.csv, HO2_repo_stitcher.csv, HO_true_roll.csv, HO2_true_roll.csv), built by stitch_test.py with the repository function stitch_ratio. Shares: {EN}/results/same_contract_share.csv.', False))

# ---------------------------------------------------------------- 4. agri results
S.append((f"""
<div class="kicker">CT/ZO and ZO/ZR · replication</div>
<h2>CT/ZO and ZO/ZR: the lag is present, but it does not create a profit</h2>
<p class="lead" style="max-width:1700px">The two legs do not move together: daily returns correlate at <b>0.02</b> and <b>0.03</b>, so a stale price is noise. Under the report’s rules (gate on, fill at the next close) ZO/ZR gives +6.2% on 3 trades, close to the report’s +4.6%. CT/ZO loses in all six runs.</p>
<img class="chart" src="img/deck_chart_oats_results.png" style="width:1620px;height:526px;margin:14px 0 0 62px" alt="Total return of six runs per pair against the report. CT/ZO: report +3.2% on 4 trades; runs −6.6% to −9.0% on 1 to 9 trades. ZO/ZR: report +4.6% on 3 trades; runs −3.7% to +6.2% on 2 to 10 trades.">
<div class="tiles light" style="margin-top:6px;gap:44px">
<div class="tile" style="padding-top:12px"><div class="sub" style="margin-top:0"><b>100% of days:</b> leg B is one day late here too (766 and 787 days), and all 40 leg B fills are at the previous close.</div></div>
<div class="tile" style="padding-top:12px"><div class="sub" style="margin-top:0"><b>2 of 12 windows:</b> the Johansen test passes that often for each pair. A 5% test passes 1 time in 20 by chance.</div></div>
<div class="tile" style="padding-top:12px"><div class="sub" style="margin-top:0"><b>t = 0.4 and 0.6:</b> from the report’s own Sharpe ratios, 0.24 and 0.39 over 2.4 years. Neither pair can be told apart from zero.</div></div>
</div>
""", f'Source: {AG}/results/results_summary.csv and pair_correlation.csv; 12 runs by run_pairs.py on the team’s Databento contracts (data branch), 20 November 2023 to 10 April 2026. Gate: the Johansen filter. Grey bars: Portfolio Strategy Performance Report, section 3.', False))

# ---------------------------------------------------------------- 5. agri fragility
S.append((f"""
<div class="kicker">CT/ZO and ZO/ZR · points to review</div>
<h2>Oats orders are large for that market, and the hedge ratio is unstable</h2>
<div class="cols">
<div class="col" style="flex:0 0 812px">
{code(repo, 'src/strategies/base/estimation.py', [(86, 90)], hl={89, 90})}
{raw_code('engine_runs/team_timing_filter_on_ZO_ZR/nt_fills.csv', [('ZO.SIM   BUY    191   at 283.18     entry, 8 July 2024', True), ('ZR.SIM   SELL     6   at  19.22', True), ('ZO.SIM   BUY    193   at 294.26     entry, 20 August 2024', False), ('ZR.SIM   SELL     6   at  19.31', False)], 'ZO/ZR, first two entries')}
{fact('Hedge', 'On ZO/ZR the ratio runs from <b>0.08 to 3.9</b> and is negative in 4 of 12 windows. In June 2024 the test passes with 0.08: 191 oats against 6 rice is an oats position. Those two trades made 3.6 of the 6.2 points.')}
{fact('Size', 'Median order: <b>196 oats contracts</b>. The contract trades a median of 357 a day. 9 of 18 orders exceed half the day’s volume and 4 exceed all of it, filled at the close with no slippage.')}
{fact('Exits', 'Only 5 of 18 trades end because the spread came back: 10 hit the 40-day limit and 3 the stop.')}
</div>
<div class="col" style="flex:1">
<img class="chart" src="img/pdf_oats_volume_half.png" style="width:888px;height:506px" alt="Oats order at each of 18 entries as a share of that day’s volume in the oats contract: median 50%, four above 100%.">
<p class="t" style="font-size:20px;color:#4A5568">Each bar is one entry of the two runs filled at the next close (gate off): contracts ordered, divided by the contracts traded that day in the oats contract used. Account: $10,000,000.</p>
</div>
</div>
""", f'Sources: {AG}/results/entries_size_vs_volume.csv, beta_by_window.csv and results_summary.csv, written by analyze.py; volume from {AG}/prices/ZO_front_mapping.csv.', False))

# ---------------------------------------------------------------- 6. report against code
def row(title, says, measured, card):
    return f"""<div class="card" style="display:flex;gap:36px;align-items:center;padding:20px 26px">
<div style="flex:0 0 700px"><h3 style="margin-bottom:8px">{title}</h3><p><b>Report:</b> {says}</p><p><b>Measured:</b> {measured}</p></div>
<div style="flex:1;min-width:0">{card}</div></div>"""

S.append((f"""
<div class="kicker">Report and code</div>
<h2>Three places where the report and the code differ</h2>
<div class="col" style="margin-top:22px;gap:16px">
{row('Cointegration gate', 'no trade is opened when the Johansen test fails (section 4).', 'on CT/ZO and ZO/ZR, 7 to 10 trades per run with the gate off, 1 to 3 with it on.', code(repo, 'src/config/backtest_params_future.json', [(2, 4)], hl={4}))}
{row('Slippage', 'transaction costs, slippage and financing are included.', 'every fill pays exactly $2 per contract. The 0.3% is stored as an instrument fee that the per-contract fee model does not read; it would cost 0.6% to 3.9% of the account per run.', code(repo, 'src/engine/backtest/single_lag_runner.py', [(61, 63)], hl={62, 63}))}
{row('5% risk per trade', 'the loss at the stop is limited to 5% of capital.', 'with the timing fixed, <b>20 of 20</b> stop-outs lose more than 5%, up to 10.6%. The size assumes entry exactly at z = 2; entries happen between 0.5 and 2, and daily bars jump through the stop.', code(repo, 'src/strategies/base/signals.py', [(202, 202)], hl={202}) + '<div style="height:10px"></div>' + code(repo, 'src/engine/data/math_utils.py', [(92, 92), (95, 97)], hl={92}))}
</div>
""", f'Measured values: nt_fills.csv (commissions), results_summary.csv and stop_loss_trades.csv in {EN}/results/ and {AG}/results/. Report: doc/Portfolio Strategy Performance Report.pdf, section 4.', False))

# ---------------------------------------------------------------- 7. next week
LEGS = ['CL', 'HO', 'GC', 'ZS', 'ZW', 'ZO', 'ZR', 'CT', 'CB', 'CSC', 'DA', 'RS', 'CC', 'C', 'TT']
COV = {'Bloomberg file in the repo': dict(CL=1, HO=1, CT=1, CB=1, CSC=1, CC=1, DA=.5),
       'Team’s Databento contracts': dict(CL=1, HO=1, GC=1, ZS=1, ZW=1, ZO=1, ZR=1, CT=1, CB=1, CSC=1, DA=1, RS=1, CC=1),
       'FirstRate bundle': {k: 1 for k in LEGS if k != 'TT'}}
def grid():
    head = '<tr><th></th>' + ''.join(f'<th>{l}</th>' for l in LEGS) + '</tr>'
    rows = ''
    for name, c in COV.items():
        cells = ''.join('<td><span class="dot{}"></span></td>'.format('' if c.get(l) == 1 else (' half' if c.get(l) else ' none')) for l in LEGS)
        rows += f'<tr><td class="rl">{name}</td>{cells}</tr>'
    return f'<table class="grid">{head}{rows}</table>'

S.append((f"""
<div class="kicker">Next week</div>
<h2>Three checks on Nour’s files, then independent data for the 14 pairs</h2>
<div class="cols" style="gap:36px;margin-top:24px">
<div class="card" style="flex:0 0 470px">
<h3>1. Checks on Nour’s own files</h3>
<p style="font-size:20px">They need <code>data/future/prices/</code> and one run folder. Both are git-ignored, so they are not in the repository.</p>
<ol style="margin-top:6px">
<li class="t" style="font-size:20.5px"><b>Lag:</b> in a run, compare <code>price_b</code> in timeseries.csv with leg B’s price file.</li>
<li class="t" style="font-size:20.5px"><b>Same contract:</b> divide HO.csv by HO2.csv, or GC.csv by GC2.csv. Flat for weeks, then a step: one contract in both files.</li>
<li class="t" style="font-size:20.5px"><b>Units:</b> if CT.csv and ZO.csv are in cents, the multipliers 50,000 and 5,000 are 100 times too large.</li>
</ol>
<p style="font-size:20px;margin-top:12px">And one question: which configuration and pair list produced the April report? Only GC/GC2 is in <code>lags_future.json</code>.</p>
</div>
<div class="card" style="flex:1;min-width:0">
<h3>2. Data: which source covers which leg</h3>
{grid()}
<p style="font-size:17px;color:#4A5568;margin-top:8px">Full dot: covered. Half dot: DA stops in July 2022. Empty: missing. DA is listed as DC by FirstRate and Databento.</p>
<ul style="margin-top:8px">
<li class="t" style="font-size:20.5px"><b>FirstRate</b> (Prof. Robbins): 14 of 15 legs, 12 of 14 pairs, one file per contract since 2008, intraday bars. Asked on 26 October for 9 of these legs: follow up and add ZO, CB, DC, C, CC.</li>
<li class="t" style="font-size:20.5px"><b>Bloomberg</b> at Columbia: settlement prices and open interest as a cross-check; look for TT, the only leg no source covers.</li>
<li class="t" style="font-size:20.5px"><b>WRDS</b> (Wharton Research Data Services): settlement series, already used by the team for CB/ZO; next for rice.</li>
</ul>
</div>
<div class="card" style="flex:0 0 420px">
<h3>3. Corrections to test, one at a time</h3>
<ol>
<li class="t" style="font-size:20.5px">Act only on bars with the same date.</li>
<li class="t" style="font-size:20.5px">One stitched segment per contract, from roll to roll.</li>
<li class="t" style="font-size:20.5px">Costs in ticks, plus roll costs.</li>
<li class="t" style="font-size:20.5px">Size on the real distance to the stop; cap exposure.</li>
<li class="t" style="font-size:20.5px">Bound the hedge ratio; no absolute value.</li>
<li class="t" style="font-size:20.5px">Cap orders at a share of daily volume.</li>
<li class="t" style="font-size:20.5px">Gate on; require co-movement before testing a pair.</li>
</ol>
<p style="font-size:20px;margin-top:12px"><b>Deliverable:</b> one table showing how each correction moves each pair, on 2008 to 2026.</p>
</div>
</div>
<div class="band"><b>Needed from Nour.</b>&nbsp; The price files in data/future/prices/ and one backtest run folder, and the configuration and pair list behind the April report.</div>
""", 'Coverage read from doc/columbia/full_new_data.csv (main), data/future/datasets/pdf14_databento_20261103 and data/future/new_logic_prices (data branch), and the FirstRate “Futures, most active” listing of 5 November 2026. Bloomberg tickers to confirm on the terminal.', False))

# ---------------------------------------------------------------- 8. sources
def srow(a, b, c):
    return f'<tr><td style="padding:11px 18px 11px 0;font-weight:600;font-size:20px;white-space:nowrap;vertical-align:top;border-top:1px solid #DAD8CE">{a}</td><td style="padding:11px 18px 11px 0;font-size:19px;line-height:1.4;color:#2D3748;vertical-align:top;border-top:1px solid #DAD8CE">{b}</td><td style="padding:11px 0;font-size:19px;line-height:1.4;color:#2D3748;vertical-align:top;border-top:1px solid #DAD8CE">{c}</td></tr>'
S.append((f"""
<div class="kicker">Appendix</div>
<h2>Where each figure comes from</h2>
<table style="border-collapse:collapse;margin-top:24px;width:1744px">
<tr><th style="text-align:left;font-size:16px;letter-spacing:1.4px;text-transform:uppercase;color:#B4532A;padding-bottom:8px;width:300px">Slide</th><th style="text-align:left;font-size:16px;letter-spacing:1.4px;text-transform:uppercase;color:#B4532A;padding-bottom:8px;width:760px">File plotted or quoted</th><th style="text-align:left;font-size:16px;letter-spacing:1.4px;text-transform:uppercase;color:#B4532A;padding-bottom:8px">How it was made</th></tr>
{srow('2 · Account value', f'<span class="mono">{EN}/engine_runs/as_delivered/repo_full_*/timeseries.csv</span>, <span class="mono">legs_aligned/repo_full_*</span> and <span class="mono">legs_aligned/ok_full_*</span>', 'run_engine.py and run_engine_fixlag.py call run_single_lag unchanged; the second stamps leg B one trading day earlier.')}
{srow('3 · Gap HO, HO2', f'<span class="mono">{EN}/prices/HO*_repo_stitcher.csv</span>, <span class="mono">HO*_true_roll.csv</span>; <span class="mono">results/same_contract_share.csv</span>', 'build_contracts.py rebuilds contracts from the Bloomberg generics; stitch_test.py runs stitch_ratio and a true roll.')}
{srow('4 · Six runs per pair', f'<span class="mono">{AG}/results/results_summary.csv</span>, <span class="mono">pair_correlation.csv</span>', 'build_fronts.py (team roll function), run_pairs.py (12 runs), analyze.py.')}
{srow('5 · Oats order, hedge', f'<span class="mono">{AG}/results/entries_size_vs_volume.csv</span>, <span class="mono">beta_by_window.csv</span>; <span class="mono">engine_runs/team_timing_filter_on_ZO_ZR/nt_fills.csv</span>', 'analyze.py divides the contracts in nt_fills.csv by the day’s volume in prices/ZO_front_mapping.csv.')}
{srow('6 · Report against code', f'<span class="mono">nt_fills.csv</span> of every run; <span class="mono">stop_loss_trades.csv</span> in both results folders', 'Commissions summed per fill; stop-outs read from trades.csv.')}
{srow('Code excerpts', '<span class="mono">src/</span> on the main branch, with the file’s own line numbers', 'Read from the files when the slides are built (build_detailed.py).')}
</table>
<p class="t" style="margin-top:22px;font-size:20px;color:#4A5568">Charts: presentations/source/make_pdf_charts.py and {AG}/scripts/make_deck_charts_oats.py. All paths are relative to research/alex_pair_audit/ on the branch alex.</p>
""", 'Inputs: doc/columbia/full_new_data.csv (main) for the energy pairs; data/future/datasets/pdf14_databento_20261103 (data branch) for the oats pairs. Engine: src/engine/backtest/single_lag.py, NautilusTrader 1.231.0.', False))

html_out = page('p010 pair audit: detailed findings and next steps', S, fonts)
here = os.path.dirname(os.path.abspath(__file__))
open(os.path.join(here, 'detailed.html'), 'w', encoding='utf-8').write(html_out)
to_pdf(os.path.join(here, 'detailed.html'), out_pdf)
print('written', out_pdf, len(S), 'slides')
