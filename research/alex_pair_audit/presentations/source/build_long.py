"""Long presentation: all the context a newcomer needs, then how the audit was run and what came out.
Usage: build_long.py <main_branch_root> <fonts_node_modules_or_dash> <out_pdf>
Run from presentations/source/ (images are read from ./img)."""
import sys, os
from deck_lib import code, raw_code, fact, page, to_pdf

repo, fonts, out_pdf = sys.argv[1], (None if sys.argv[2] == '-' else sys.argv[2]), sys.argv[3]
EN, AG = 'energy_CL-HO_HO-HO2', 'agri_CT-ZO_ZO-ZR'
S = []


def card(title, body, style=''):
    return f'<div class="card" style="flex:1;{style}"><h3>{title}</h3>{body}</div>'


def step(n, body):
    return f'<div class="step"><div class="n">{n}</div><div class="b">{body}</div></div>'


# ---------------------------------------------------------------- 1. cover
S.append(("""
<div class="kicker" style="margin-top:36px">IEOR 4511 · Project p010 · Background deck</div>
<h1 style="margin-top:28px;max-width:1500px">Auditing a commodity pairs strategy: context, method and results</h1>
<p class="lead" style="max-width:1500px;font-size:30px;margin-top:26px">Everything a newcomer needs to follow the pair audit: what the strategy trades, its rulebook, how the system is built, how the runs were made, and what came out.</p>
<div class="tiles" style="margin-top:64px">
<div class="tile"><div class="lab">Part 1 · slides 2 to 6</div><div class="sub" style="font-size:25px;color:#FBFBF8">The project and the idea: three kinds of spread, when each works, a typical signal.</div></div>
<div class="tile"><div class="lab">Part 2 · slides 7 to 10</div><div class="sub" style="font-size:25px;color:#FBFBF8">The rulebook in five formulas, one trade in numbers, how the system is built, what it claims.</div></div>
<div class="tile"><div class="lab">Part 3 · slides 11 to 15</div><div class="sub" style="font-size:25px;color:#FBFBF8">What I did: four pairs, the data, the runs, and what is read from each run.</div></div>
<div class="tile"><div class="lab">Part 4 · slides 16 to 20</div><div class="sub" style="font-size:25px;color:#FBFBF8">Results in brief, limits, next steps, and where every file is.</div></div>
</div>
""", 'Alexandre Amalric · 6 November 2026. The simple deck holds the results for the meeting; the detailed deck holds the code excerpts.', True))

# ---------------------------------------------------------------- 2. project
S.append((f"""
<div class="kicker">Part 1 · The project</div>
<h2>The project in one page</h2>
<div class="cols">
{card('Who', '<p>Industry project p010 of IEOR 4511 at Columbia (Prof. Michael Robbins): “Analysis and Improvement of Live Systematic Trading Strategies”.</p><p>Employer: Nour de Vos. Team: seven students.</p>')}
{card('What we received on 26 October', '<p><b>A code repository:</b> data download, continuous futures, pair selection, backtest and live paper trading.</p><p><b>A performance report</b> dated 23 April 2026, on 14 pairs.</p><p><b>A six-page brief</b> on BlackBird, the fund whose strategy the system tries to reproduce.</p>')}
{card('What we were asked', '<ol><li class="t">Find a dataset, replicate the backtest and compare the results.</li><li class="t">Identify errors, weaknesses and questionable assumptions.</li><li class="t">Validate the signals and propose refinements.</li></ol>')}
</div>
<div class="band" style="bottom:150px"><b>Homework for 6 November.</b>&nbsp; Each student takes two of the 14 pairs, replicates them, looks for mistakes and weak assumptions, and thinks about improvements. This deck covers four pairs: CL/HO and HO/HO2 (energy), CT/ZO and ZO/ZR (agricultural).</div>
""", 'Sources: Nour’s email of 26 October 2026; README.md and doc/ on the main branch, which is the code Nour sent.', False))

# ---------------------------------------------------------------- 3. the idea
S.append((f"""
<div class="kicker">Part 1 · The idea</div>
<h2>The strategy trades the gap between two futures, not their direction</h2>
<div class="cols">
{card('Relative value', '<p>Buy one futures contract and sell a related one. The position gains if the gap between the two prices closes, whether the market as a whole goes up or down.</p>')}
{card('Mean reversion', '<p>The bet is that an unusually wide gap returns to its normal level. It needs a reason for the gap to return: storage, a processing margin, transport between two places.</p>')}
{card('Many small bets', '<p>BlackBird, the fund used as a model, is described as holding 15 to 20 unrelated spreads for two to six weeks each, with a volatility target of 7.5% a year.</p>')}
</div>
<p class="kicker" style="margin-top:44px">Vocabulary used in this deck</p>
<div class="cols" style="margin-top:14px;gap:28px">
<div class="card line" style="flex:1"><h3>Leg</h3><p>One of the two contracts of a pair. Leg A is the first ticker, leg B the second: in CL/HO, crude is A and heating oil is B.</p></div>
<div class="card line" style="flex:1"><h3>Spread and z-score</h3><p>The spread is the gap between the legs, on log prices. The z-score is its distance from normal, in standard deviations.</p></div>
<div class="card line" style="flex:1"><h3>Continuous series</h3><p>One price history built by chaining the successive contracts of a commodity. HO is the nearest month, HO2 the next one.</p></div>
<div class="card line" style="flex:1"><h3>Roll</h3><p>The switch from an expiring contract to the next. The history is rescaled at each roll so that the series has no artificial jump.</p></div>
</div>
""", 'Source for the description of BlackBird: doc/blackbird.pdf on the main branch. Its performance figures are labelled as estimates and are not used here.', False))

# ---------------------------------------------------------------- 4. three kinds
S.append((f"""
<div class="kicker">Part 1 · The idea</div>
<h2>Three kinds of spread</h2>
<div class="cols">
{card('Calendar', '<p><b>Same commodity, two delivery months.</b></p><p>In the report: HO/HO2 (heating oil, front month against second month), GC/GC2 (gold), TT/TT2 (cotton).</p><p><b>What ties the legs:</b> the cost of storing and financing the commodity from one month to the next.</p>')}
{card('Cross-product', '<p><b>Two related commodities.</b></p><p>In the report: CL/HO (crude oil against heating oil), ZS/ZW (soybeans against wheat), CB/CSC (butter against cheese).</p><p><b>What ties the legs:</b> a processing margin, such as refining crude into heating oil, or a substitution between two crops or two products.</p>')}
{card('Location', '<p><b>Same commodity, two delivery places.</b></p><p>In the report: C/CC (cocoa in London against cocoa in New York).</p><p><b>What ties the legs:</b> freight, quality differences and the exchange rate between the two places.</p>')}
</div>
<div class="band" style="bottom:120px"><b>One rule for all.</b>&nbsp; Nour’s system applies the same statistical rule to the three kinds. It also trades pairs with no such tie, for example CT/ZO (cotton against oats) and ZO/ZR (oats against rough rice): these are the pairs where the audit finds nothing to trade.</div>
""", 'The three kinds come from doc/blackbird.pdf; the pairs are those of doc/Portfolio Strategy Performance Report.pdf, section 3. The economic ties are general knowledge.', False))

# ---------------------------------------------------------------- 5. works / fails grid
def cell(t): return f'<td style="vertical-align:top;padding:20px 26px 20px 0;font-size:25px;line-height:1.42;color:#2D3748;border-top:1px solid #DAD8CE">{t}</td>'
def rowh(t): return f'<td style="vertical-align:top;padding:16px 22px 16px 0;font-size:17px;font-weight:700;letter-spacing:1.4px;text-transform:uppercase;color:#B4532A;border-top:1px solid #DAD8CE;width:200px">{t}</td>'
S.append((f"""
<div class="kicker">Part 1 · The idea</div>
<h2>When each one makes money, and when it does not</h2>
<table style="border-collapse:collapse;margin-top:26px;width:1744px">
<tr><td></td><td style="padding-bottom:12px"><h3>Calendar · HO/HO2</h3></td><td style="padding-bottom:12px"><h3>Cross-product · CL/HO</h3></td><td style="padding-bottom:12px"><h3>Location · C/CC</h3></td></tr>
<tr>{rowh('Makes money when')}{cell('A cold snap makes prompt heating oil scarce and the front month jumps above the second. Stocks are rebuilt, the premium fades: short the front, long the second gains.')}{cell('A refinery outage lifts heating oil against crude. Other refiners raise their output and the margin returns to normal.')}{cell('A port delay lifts London cocoa against New York. Cargoes are redirected and the gap closes.')}</tr>
<tr>{rowh('Loses when')}{cell('The shortage lasts. In 2022 the lack of diesel kept the front premium high for months: the gap widens further and the trade is stopped out.')}{cell('The margin moves for good. In March 2022 heating oil jumped against crude twice in ten days: a trade entered on the first return lost 10.6%.')}{cell('Nothing pulls the gap back: it moved because the pound moved, or because quality or tariff rules changed.')}</tr>
<tr>{rowh('Typical signal')}{cell('Log front minus log second is more than 2 standard deviations from its 200-day mean, and has started to come back.')}{cell('Log crude minus beta times log heating oil is beyond 2 standard deviations, and has started to come back.')}{cell('The log price ratio, in one currency, is beyond 2 standard deviations, and has started to come back.')}</tr>
</table>
""", f'Examples are illustrations from general knowledge, except March 2022, which is a trade of my CL/HO run ({EN}/engine_runs/legs_aligned/ok_full_CL_HO/trades.csv). The next slide shows it.', False))

# ---------------------------------------------------------------- 6. typical signal chart
S.append((f"""
<div class="kicker">Part 1 · The idea</div>
<h2>A typical signal: the same pair, once right and once wrong</h2>
<img class="chart" src="img/pdf_signal_works_fails.png" style="width:1744px;height:550px;margin-top:20px" alt="z-score of the CL/HO spread around two trades. January 2025: z falls back from above 2 to 0.3, the trade gains 4.2%. March 2022: z returns inside 2, then jumps to minus 5.7, the trade is stopped with a loss of 10.6%.">
<div class="cols" style="margin-top:14px;gap:60px">
<div style="flex:1"><p class="t"><b>January 2025.</b> Crude is rich against heating oil: z is above 2. When z comes back to 2 the engine sells 155 crude and buys 59 heating oil. Twelve days later z is at 0.3 and the trade is closed: <b>+4.2%</b>.</p></div>
<div style="flex:1"><p class="t"><b>March 2022.</b> Heating oil spikes against crude. z returns inside 2 and the engine enters. Heating oil spikes again: the daily bar jumps through the stop at 4 and closes at 5.7. Loss: <b>−10.6%</b>, twice the 5% the rule plans for.</p></div>
</div>
""", f'Source: zscore column of {EN}/engine_runs/legs_aligned/ok_full_CL_HO/timeseries.csv, with trades.csv and nt_fills.csv of the same run (both legs on the same day, true front-month roll). Shaded: holding period. Chart by presentations/source/make_pdf_charts.py.', False))

# ---------------------------------------------------------------- 7. rulebook
def frow(n, name, formula, note):
    return f"""<tr><td style="vertical-align:top;padding:17px 0;border-top:1px solid #DAD8CE;width:56px"><div class="step"><div class="n">{n}</div></div></td>
<td style="vertical-align:top;padding:17px 24px 17px 0;border-top:1px solid #DAD8CE;width:190px"><h3 style="font-size:24px;margin-top:6px">{name}</h3></td>
<td style="vertical-align:top;padding:17px 28px 17px 0;border-top:1px solid #DAD8CE;width:690px"><div class="formula">{formula}</div></td>
<td style="vertical-align:top;padding:17px 0;border-top:1px solid #DAD8CE;font-size:24px;line-height:1.4;color:#2D3748">{note}</td></tr>"""
S.append((f"""
<div class="kicker">Part 2 · The rulebook</div>
<h2>The rulebook in five formulas</h2>
<table style="border-collapse:collapse;margin-top:22px;width:1744px">
{frow(1, 'Spread', '<i>ε</i><sub>t</sub> = ln <i>P</i><sub>A,t</sub> − <i>β</i> · ln <i>P</i><sub>B,t</sub>', 'β is the hedge ratio, estimated with the Johansen cointegration test on the last 200 days.')}
{frow(2, 'z-score', '<i>z</i><sub>t</sub> = ( <i>ε</i><sub>t</sub> − <i>μ</i> ) / <i>σ</i>', 'μ and σ are the mean and standard deviation of the spread over the same 200 days. β, μ and σ are then frozen for 50 days: this is the walk-forward.')}
{frow(3, 'Entry', '|<i>z</i><sub>t−1</sub>| &gt; 2 &nbsp;and&nbsp; 0.5 &lt; |<i>z</i><sub>t</sub>| &lt; 2', 'The spread was stretched and is coming back. Sell the spread if z is positive, buy it if negative. No entry if the 20-day half-life of the spread is 15 days or more.')}
{frow(4, 'Exit', '|<i>z</i><sub>t</sub>| ≤ 0.5 &nbsp;·&nbsp; |<i>z</i><sub>t</sub>| &gt; 4 &nbsp;·&nbsp; 40 days', 'Target reached, stop-loss, or time limit, whichever comes first.')}
{frow(5, 'Size', '<i>N</i><sub>A</sub> = <i>V</i> · <i>r</i> / ( (4 − 2) · <i>σ</i> ), &nbsp; <i>N</i><sub>B</sub> = <i>β</i> · <i>N</i><sub>A</sub>', 'V is the account value, r the risk per trade (5% in the report, 3% in the configuration). N is a dollar amount: contracts = N / (price × point value). Meant to lose r if z goes from 2 to 4.')}
</table>
<div style="display:flex;gap:6px;margin-top:20px;align-items:center;font-size:19px;font-weight:600">
<div style="flex:0 0 150px;color:#B4532A;letter-spacing:1.4px;text-transform:uppercase;font-size:16px;font-weight:700">Walk-forward</div>
<div style="flex:4;background:#DAD8CE;border-radius:8px;padding:9px 14px">days 1 to 200: estimate β, μ, σ</div>
<div style="flex:1;background:#F08A5D;border-radius:8px;padding:9px 14px;white-space:nowrap">next 50 days: trade</div>
<div style="flex:1;background:#F1C3AD;border-radius:8px;padding:9px 14px;white-space:nowrap">next 50: trade</div>
<div style="flex:1.2;color:#4A5568;font-weight:400;padding-left:10px">after a new estimate on the latest 200 days</div>
</div>
<p class="t" style="margin-top:14px;font-size:20px;color:#4A5568">Half-life = ln 2 / θ, where θ is the speed at which the spread returns to its mean (Ornstein-Uhlenbeck model). Costs in the configuration: $2 per contract, plus 0.3% of slippage.</p>
""", 'Read from src/strategies/base/signals.py (entry, exit, stop), estimation.py (β, μ, σ), src/engine/data/math_utils.py (size) and src/config/backtest_params_future.json on the main branch. The formulas restate the code; they are not copied from the README.', False))

# ---------------------------------------------------------------- 8. one trade in numbers
S.append((f"""
<div class="kicker">Part 2 · The rulebook</div>
<h2>One trade in numbers: CL/HO, 24 January to 5 February 2025</h2>
<div class="cols" style="gap:56px">
<div class="col" style="flex:0 0 980px;gap:18px">
{step(1, '<b>Account and risk.</b> Account value $9.04 million. Risk per trade 5%: the trade may lose <b>$452,000</b> at the stop.')}
{step(2, '<b>Distance to the stop.</b> σ of the spread is 2.15%. From entry (z = 2) to stop (z = 4) the spread moves 2σ = <b>4.3%</b>.')}
{step(3, '<b>Crude leg.</b> $452,000 / 4.3% = $10.5 million of crude. One contract is 1,000 barrels at $67.96: <b>155 contracts sold</b>.')}
{step(4, '<b>Heating oil leg.</b> β = 0.50, so $5.2 million of heating oil. One contract is 42,000 gallons at $2.114: <b>59 contracts bought</b>.')}
{step(5, '<b>Outcome.</b> z goes from 1.99 to 0.27 in twelve days. Profit <b>$375,000, or +4.2%</b>, after $856 of fees ($2 per contract, each way).')}
</div>
<div class="col" style="flex:1;gap:18px">
<div class="card"><h3>What the size rule assumes</h3><p>Entry exactly at z = 2 and exit exactly at z = 4. Neither holds in practice.</p></div>
<div class="card"><h3>March 2022, same pair</h3><p>Entry at z = 1.58, so 2.42σ from the stop: the planned loss is already 5% × 2.42 / 2 = <b>6.1%</b>.</p><p>The bar closes at z = 5.73: 5% × (5.73 − 1.58) / 2 = <b>10.4%</b>. The run shows −10.6%.</p></div>
<div class="card"><h3>Exposure</h3><p>$10.5 million of crude on a $9.0 million account. On a quiet spread such as HO/HO2 the same rule reaches 20 to 22 times the account.</p></div>
</div>
</div>
""", f'Source: nt_fills.csv, trades.csv and timeseries.csv in {EN}/engine_runs/legs_aligned/ok_full_CL_HO/. σ and β are recovered from the fills (σ = 5% × account / (2 × crude notional); β = heating oil notional / crude notional). Prices are ratio-adjusted.', False))

# ---------------------------------------------------------------- 9. pipeline
def box(t, p, f, flag=''):
    f = f.replace('/', '/<wbr>')
    return f'<div class="box"><h3>{t}</h3><p>{p}</p><div class="file">{f}</div>{flag}</div>'
ar = '<div class="arrow">›</div>'
S.append((f"""
<div class="kicker">Part 2 · The system</div>
<h2>How the system is built, and where each observation sits</h2>
<div class="flow">
{box('1 · Download', 'Daily bars from Interactive Brokers, six months for each contract.', 'src/brokers/ib/continuous/downloader.py')}{ar}
{box('2 · Stitch', 'Chain the contracts into a “front” and a “second” series. Roll on a volume crossover, or five days before expiry. Rescale history by the price ratio at each roll.', 'src/brokers/ib/continuous/stitcher_ratio.py', '<div class="flag"><b>Observation 2.</b> In our rebuild, both series hold the same contract on 93% of days.</div>')}{ar}
{box('3 · Select pairs', 'Johansen test on every pair of the 40 symbols: 780 pairs. Keep those that pass, then those whose backtest Sharpe ratio is above 0.5.', 'src/cli/johansen.py<br>src/config/lags_future.json', '<div class="flag"><b>To note.</b> Unrelated pairs pass by chance: about 39 at a 5% level.</div>')}{ar}
{box('4 · Backtest', 'Walk-forward on NautilusTrader: estimate on 200 days, trade 50, repeat. Rules of slide 7.', 'src/engine/backtest/single_lag.py<br>src/strategies/base/', '<div class="flag"><b>Observation 1.</b> Leg B one day late.<br><b>Also:</b> slippage not charged, size against stop, hedge ratio.</div>')}{ar}
{box('5 · Live', 'Paper trading on Interactive Brokers, with orders split over time and a dashboard.', 'src/runners/future/orchestrator.py', '<div class="flag" style="background:#E6E4DB"><b style="color:#14213D">Not audited here.</b></div>')}
</div>
<p class="lead" style="margin-top:30px">Steps 2 and 4 are where the two main observations sit. Each is small in the code: one filter on dates in the stitcher, one condition in the function that receives the bars. The detailed deck shows the lines.</p>
""", 'Read from the files named in each box, on the main branch. The figure of 39 is 5% of 780 pairs: an expectation from general statistics, the screen itself was not rerun.', False))

# ---------------------------------------------------------------- 10. claims
S.append((f"""
<div class="kicker">Part 2 · The system</div>
<h2>Three documents, three sets of numbers</h2>
<div class="cols">
{card('README.md', '<p>Sharpe ratio <b>3.79</b>. Annual growth 65.5%. Largest drawdown −3.15%. About 85% of trades win.</p><p>“12 cointegrated pairs”, 3% of the account at risk per trade.</p>')}
{card('Performance report, 23 April 2026', '<p><b>14 pairs</b>, 20 November 2023 to 10 April 2026: +114.7%, Sharpe ratio <b>2.07</b>, largest drawdown −11.0%, 5% at risk per trade.</p><p><b>32 trades</b> in total, 1 to 6 per pair. 12 of the 14 pairs show 100% of winning trades.</p>')}
{card('Configuration in the repository', '<p><code>lags_future.json</code> lists <b>12 pairs</b>. Only one, GC/GC2, is among the 14 of the report.</p><p><code>backtest_params_future.json</code>: Johansen filter off, 3% at risk.</p>')}
</div>
<div class="cols" style="margin-top:30px;gap:56px">
<div style="flex:1"><h3>Why it is worth checking closely</h3><p class="t" style="margin-top:8px">With one to six trades per pair, a single issue in data or timing can create the whole result. And the settings that produced the report are not the ones in the repository.</p></div>
<div style="flex:1"><h3>How much evidence 2.4 years can give</h3><p class="t" style="margin-top:8px">A Sharpe ratio measured over T years has a t-statistic of about Sharpe × √T. Over 2.43 years it must exceed 1.96 / √2.43 = <b>1.26</b> to be told apart from zero. For one pair with three trades it cannot be.</p></div>
</div>
""", 'Sources: README.md, doc/Portfolio Strategy Performance Report.pdf and src/config/ on the main branch. The t-statistic formula is a general approximation, valid for independent returns. Sharpe ratio: average return divided by its volatility, per year.', False))

# ---------------------------------------------------------------- 11. my part
S.append((f"""
<div class="kicker">Part 3 · What I did</div>
<h2>My part: four pairs, one method</h2>
<div class="cols">
<div class="col" style="flex:0 0 760px;gap:18px">
<div class="card"><h3>Energy: CL/HO and HO/HO2</h3><p>Crude oil against heating oil, a cross-product spread on the refining margin. Heating oil front month against second month, a calendar spread. Report: +15.6% on 2 trades and +28.8% on 6 trades.</p></div>
<div class="card"><h3>Agricultural: CT/ZO and ZO/ZR</h3><p>Cotton against oats, and oats against rough rice: two pairs with no obvious economic tie. Report: +3.2% on 4 trades and +4.6% on 3 trades.</p></div>
</div>
<div class="col" style="flex:1;gap:18px">
{step(1, '<b>Run Nour’s engine without changing a line.</b> A difference in results can then only come from the data, or from the one thing changed.')}
{step(2, '<b>Feed it independent data.</b> Bloomberg contracts for the energy pairs, the team’s Databento contracts for the agricultural pairs.')}
{step(3, '<b>Change one thing at a time and rerun.</b> The timing of leg B, the way contracts are chained, the cointegration filter.')}
{step(4, '<b>Read every claim from the engine’s own output files.</b> Prices seen, fills, fees, trades: nothing is recomputed outside the engine.')}
{step(5, '<b>State the limits.</b> This is not Nour’s data, and one to ten trades per run prove nothing about returns.')}
</div>
</div>
""", 'Report figures: doc/Portfolio Strategy Performance Report.pdf, section 3. The other ten pairs are covered by teammates; GC/GC2 and ZS/ZW are on the test branch.', False))

# ---------------------------------------------------------------- 12. energy runs
S.append((f"""
<div class="kicker">Part 3 · What I did</div>
<h2>How the energy runs were made</h2>
<div class="cols" style="gap:52px">
<div class="col" style="flex:0 0 1010px;gap:15px">
{step(1, '<b>Data.</b> <code>doc/columbia/full_new_data.csv</code>, already in the repository: Bloomberg generic contracts 1 to 12, daily, January 2020 to February 2026.')}
{step(2, '<code>build_contracts.py</code> rebuilds each real contract from the generic series, with the exchange’s expiry rules. <code>validate_rolls.py</code> confirms 73 of 73 expiry dates on the volume of the front contract.')}
{step(3, '<code>stitch_test.py</code> builds two continuous series: one with the repository function <code>stitch_ratio</code>, fed six months of bars per contract as the downloader does; one with a true front-month and second-month roll.')}
{step(4, '<code>run_engine.py</code> calls <code>run_single_lag</code> as delivered. <code>run_engine_fixlag.py</code> calls it with leg B stamped one day earlier (slide 14).')}
{step(5, '<code>summary_tables.py</code>, <code>beta_stability.py</code> and <code>same_contract_check.py</code> read the outputs and write the result tables.')}
</div>
<div class="col" style="flex:1;gap:18px">
<div class="card"><h3>16 runs</h3><p>2 pairs × 2 ways of chaining contracts × 2 timings × 2 windows.</p><p>Windows: from June 2020, and from 20 November 2023 as in the report.</p></div>
<div class="card"><h3>Settings</h3><p>The repository’s parameters, with 5% at risk as in the report and $10,000,000. NautilusTrader 1.231.0.</p></div>
<div class="card"><h3>One repair to the data</h3><p>Crude series 1 to 11 have no dates in the file. Dates were restored by row position and checked on known prices and 58 holidays.</p></div>
</div>
</div>
""", f'Scripts in {EN}/scripts/; outputs in {EN}/prices/, engine_runs/ and results/. Details and limits in {EN}/README.md.', False))

# ---------------------------------------------------------------- 13. agri runs
S.append((f"""
<div class="kicker">Part 3 · What I did</div>
<h2>How the agricultural runs were made</h2>
<div class="cols" style="gap:52px">
<div class="col" style="flex:0 0 1010px;gap:15px">
{step(1, '<b>Data.</b> The team’s dataset on the data branch: one daily bar per contract month from Databento, January 2023 to 10 April 2026. Cotton and oats in cents, rice in dollars.')}
{step(2, '<code>build_fronts.py</code> builds one front series per commodity with the team’s own roll function, <code>construct_front</code>, and checks it with the team’s <code>validate_front</code>.')}
{step(3, '<code>crosscheck_prices.py</code> compares the series with settlement prices: cotton against Bloomberg (daily return correlation 0.994), oats against WRDS (0.959).')}
{step(4, '<code>run_pairs.py</code> stages 199 warm-up days and the report’s window, then runs each pair six times: three timings, with the Johansen filter off and on.')}
{step(5, '<code>analyze.py</code> reads the outputs: lag, fees, order size against the day’s volume, stop-outs, hedge ratio at each re-estimation.')}
</div>
<div class="col" style="flex:1;gap:18px">
<div class="card"><h3>12 runs</h3><p>2 pairs × 3 timings × filter off or on. Window: 20 November 2023 to 10 April 2026.</p></div>
<div class="card"><h3>Point values</h3><p>The dollar value of one unit of the quoted price: 500 for cotton, 50 for oats, 2,000 for rice. The repository’s values, 50,000 and 5,000, suit prices in dollars, not cents.</p></div>
<div class="card"><h3>Two choices of mine</h3><p>The October cotton contract is left out (0.1% of volume). Cotton contracts become eligible at their first observed definition.</p></div>
</div>
</div>
""", f'Scripts in {AG}/scripts/; outputs in {AG}/prices/, engine_inputs/, engine_runs/ and results/. Dataset: data/future/datasets/pdf14_databento_20261103. WRDS: Wharton Research Data Services.', False))

# ---------------------------------------------------------------- 14. timings
def chip(t, c): return f'<span style="display:inline-block;background:{c};color:#FBFBF8;border-radius:8px;padding:5px 12px;font-family:\'JetBrains Mono\',monospace;font-size:22px;margin-right:8px">{t}</span>'
BL, OR, GR = '#2a78d6', '#C2531F', '#15805C'
def trow(name, color, reads, fills, how):
    return f"""<tr><td style="padding:20px 24px 20px 0;border-top:1px solid #DAD8CE;vertical-align:top;width:300px"><h3 style="font-size:25px"><span style="display:inline-block;width:14px;height:14px;border-radius:50%;background:{color};margin-right:10px"></span>{name}</h3></td>
<td style="padding:20px 24px 20px 0;border-top:1px solid #DAD8CE;vertical-align:top;width:300px">{reads}</td>
<td style="padding:20px 24px 20px 0;border-top:1px solid #DAD8CE;vertical-align:top;width:440px">{fills}</td>
<td style="padding:20px 0;border-top:1px solid #DAD8CE;vertical-align:top;font-size:24px;line-height:1.42;color:#2D3748">{how}</td></tr>"""
S.append((f"""
<div class="kicker">Part 3 · What I did</div>
<h2>Isolating the lag without touching the code</h2>
<table style="border-collapse:collapse;margin-top:26px;width:1744px">
<tr><td></td><td style="font-size:16px;font-weight:700;letter-spacing:1.4px;text-transform:uppercase;color:#B4532A;padding-bottom:10px">Signal of day t reads</td><td style="font-size:16px;font-weight:700;letter-spacing:1.4px;text-transform:uppercase;color:#B4532A;padding-bottom:10px">Orders are filled at</td><td style="font-size:16px;font-weight:700;letter-spacing:1.4px;text-transform:uppercase;color:#B4532A;padding-bottom:10px">How it is obtained</td></tr>
{trow('As delivered', BL, chip('A(t)', '#14213D') + chip('B(t−1)', '#B4532A'), chip('A: close t', '#14213D') + chip('B: close t−1', '#B4532A'), 'The engine, unchanged. It reacts to leg A’s bar and takes leg B from memory, where the last bar is still yesterday’s.')}
{trow('Legs aligned', OR, chip('A(t)', '#14213D') + chip('B(t)', '#14213D'), chip('A: close t', '#14213D') + chip('B: close t', '#14213D'), 'The same engine. Only leg B’s input file changes: each price is stamped with the previous trading date, so yesterday’s slot holds today’s price.')}
{trow('Team timing', GR, chip('A(t)', '#14213D') + chip('B(t)', '#14213D'), chip('A: close t+1', '#14213D') + chip('B: close t+1', '#14213D'), 'The team’s entry point on the test branch: it waits for a completed pair of bars, then fills the orders at the next close. The most cautious of the three.')}
</table>
<div class="band" style="bottom:118px"><b>Why it matters.</b>&nbsp; Between the first two rows only the date stamp of leg B changes. The difference in results is therefore the effect of the lag alone: +61% against +3% on HO/HO2, and no effect on pairs whose legs are unrelated.</div>
""", f'As delivered and legs aligned: run_engine.py, run_engine_fixlag.py ({EN}/scripts/) and run_pairs.py ({AG}/scripts/). Team timing: research/gc_gc2_report_replication/single_lag.py on the test and data branches.', False))

# ---------------------------------------------------------------- 15. what is read
def rrow(f, c, w):
    return f'<tr><td style="padding:14px 24px 14px 0;border-top:1px solid #DAD8CE;vertical-align:top;width:420px"><span class="mono" style="font-size:23px">{f}</span></td><td style="padding:17px 24px 17px 0;border-top:1px solid #DAD8CE;vertical-align:top;font-size:24.5px;line-height:1.42;color:#2D3748;width:780px">{c}</td><td style="padding:17px 0;border-top:1px solid #DAD8CE;vertical-align:top;font-size:24.5px;line-height:1.42;color:#14213D;font-weight:600">{w}</td></tr>'
S.append((f"""
<div class="kicker">Part 3 · What I did</div>
<h2>What is read from each run</h2>
<table style="border-collapse:collapse;margin-top:24px;width:1744px">
<tr><td style="font-size:16px;font-weight:700;letter-spacing:1.4px;text-transform:uppercase;color:#B4532A;padding-bottom:10px">Output file</td><td style="font-size:16px;font-weight:700;letter-spacing:1.4px;text-transform:uppercase;color:#B4532A;padding-bottom:10px">Check</td><td style="font-size:16px;font-weight:700;letter-spacing:1.4px;text-transform:uppercase;color:#B4532A;padding-bottom:10px">Finding it supports</td></tr>
{rrow('timeseries.csv', 'Is <code>price_b</code> on a date the close of that date in the input file, or of the day before?', 'Leg B one day late')}
{rrow('nt_fills.csv', 'Fill price against the close of the day; commission per contract; number of contracts per order.', 'Stale fills, $2 only, order size')}
{rrow('trades.csv', 'How each trade ends: signal, 40-day limit or stop. Loss of each stop-out.', 'Stops beyond 5%, few true exits')}
{rrow('prices/*_repo_stitcher.csv', 'Which contract each continuous series holds on each date.', 'Same contract in both legs')}
{rrow('prices/ZO_front_mapping.csv', 'Contracts traded that day in the contract used, against the order.', 'Oats order size')}
{rrow('beta_by_window.csv', 'Hedge ratio and Johansen test at each of the re-estimations, with the repository’s own test function.', 'Unstable hedge, filter rarely passes')}
</table>
<p class="lead" style="margin-top:26px">Each check is a few lines in <code>summary_tables.py</code> or <code>analyze.py</code>, and each result is saved as a CSV file in a <code>results/</code> folder, so that a teammate can open it without running anything.</p>
""", f'Files are in {EN}/ and {AG}/: engine_runs/&lt;run&gt;/ for the engine’s outputs, prices/ for the series, results/ for the checks.', False))

# ---------------------------------------------------------------- 16. results in brief
S.append((f"""
<div class="kicker">Part 4 · Results</div>
<h2>What came out, in four numbers</h2>
<div class="tiles light" style="margin-top:44px;gap:44px">
<div class="tile"><div class="num" style="font-size:84px">100%</div><div class="sub" style="font-size:23px"><b>of days, leg B is one day late</b> in the engine as delivered, on all four pairs. Leg B is also filled at the previous close.</div></div>
<div class="tile"><div class="num" style="font-size:84px">93%</div><div class="sub" style="font-size:23px"><b>of days, “front” and “second” are the same contract</b> in the stitched heating oil series. 27 of 28 HO/HO2 trades were one contract against itself.</div></div>
<div class="tile"><div class="num" style="font-size:84px">+61% → −4%</div><div class="sub" style="font-size:23px"><b>HO/HO2 once both points are corrected</b>, June 2020 to February 2026. CL/HO goes from +21% to −11%.</div></div>
<div class="tile"><div class="num" style="font-size:84px">0.02</div><div class="sub" style="font-size:23px"><b>correlation of daily returns between cotton and oats</b> (0.03 for oats and rice). CT/ZO loses in six runs of six; ZO/ZR goes from −4% to +6%.</div></div>
</div>
<div class="band" style="bottom:130px"><b>Also observed.</b>&nbsp; Only $2 per contract is charged: the 0.3% of slippage never is. With the timing fixed, 20 of 20 stop-outs lose more than the planned 5%. Oats orders are half of a day’s volume at the median. The detail, with the code lines, is in the detailed deck.</div>
""", f'Sources: lag_check.csv, results_summary.csv and pair_correlation.csv in {AG}/results/; final_summary.csv and same_contract_share.csv in {EN}/results/.', False))

# ---------------------------------------------------------------- 17. first read vs evidence
def li(t): return f'<li class="t" style="font-size:23.5px">{t}</li>'
S.append((f"""
<div class="kicker">Part 4 · Results</div>
<h2>From the first read of the package to evidence</h2>
<div class="cols" style="gap:32px">
<div class="card" style="flex:1"><h3>Suspected on 26 October, now measured</h3><ul>
{li('<b>Fills at the bar that gives the signal.</b> Confirmed, and leg B is one bar earlier still: 100% of days.')}
{li('<b>Is the 0.3% slippage applied?</b> No: every fill pays $2 per contract.')}
{li('<b>Johansen filter off in the configuration, on in the report.</b> It changes the trade count from 7 to 10 down to 1 to 3.')}
{li('<b>Too few trades.</b> 1 to 10 per run; t-statistics of 0.4 and 0.6 from the report’s own Sharpe ratios on CT/ZO and ZO/ZR.')}
</ul></div>
<div class="card" style="flex:1"><h3>Found to be worse than suspected</h3><ul>
{li('<b>Calendar legs adjusted separately.</b> The first read expected an offset that jumps at each roll. The runs show more: the two legs are the same contract on 93% of days.')}
{li('<b>Pairs with no economic tie.</b> Expected from screening 780 pairs. On CT/ZO and ZO/ZR: return correlation 0.02 and 0.03, and the test passes in 2 of 12 windows.')}
{li('<b>Risk per trade.</b> The 5% is exceeded at every stop-out, by design of the size rule.')}
</ul></div>
<div class="card" style="flex:1"><h3>Still open</h3><ul>
{li('Rolls triggered by a one-day volume spike, and double rolls within days.')}
{li('Roll costs: paid live, absent from the backtest.')}
{li('Pairs selected on the same years that validate them.')}
{li('Half-lives in <code>lags_future.json</code> above the 15-day filter.')}
{li('The live monitor: five strategies without a bar since September, account value not explained.')}
</ul></div>
</div>
""", 'First read: my review of the package on 26 October 2026 (repository, roll history export, live monitor). Measured items: the result files listed on slide 15.', False))

# ---------------------------------------------------------------- 18. limits
S.append((f"""
<div class="kicker">Part 4 · Limits</div>
<h2>What these runs cannot say</h2>
<div class="cols" style="gap:32px">
{card('Not Nour’s data', '<p>Bloomberg generic contracts and Databento bars, not the Interactive Brokers files. His trades cannot be matched one by one, and the energy data stop in February 2026.</p>')}
{card('The stitcher result has a condition', '<p>It holds for six months of bars per contract, the downloader’s default. It must be confirmed on Nour’s own price files: one division of two columns.</p>')}
{card('Returns prove nothing here', '<p>One to ten trades per run on the report’s window. No return in this deck is statistically meaningful, in either direction. The findings rest on how the code behaves.</p>')}
</div>
<div class="cols" style="gap:32px;margin-top:22px">
{card('Synthetic prices', '<p>Continuous series are ratio-adjusted and carry no roll cost. Contract counts are computed on adjusted prices.</p>')}
{card('Gaps in the data', '<p>Rice has no second price source yet. 22 cotton dates are missing in the dataset. Crude dates were restored by position.</p>')}
{card('What comes from where', '<p><b>From Nour:</b> rules, report figures, code. <b>From the team:</b> the Databento dataset, the roll function, GC/GC2 and ZS/ZW. <b>General knowledge:</b> the economic ties, the t-statistic, the 39 false positives.</p>')}
</div>
""", f'Details in {EN}/README.md and {AG}/README.md, sections “Limits” and “To verify”.', False))

# ---------------------------------------------------------------- 19. next steps
LEGS = ['CL', 'HO', 'GC', 'ZS', 'ZW', 'ZO', 'ZR', 'CT', 'CB', 'CSC', 'DA', 'RS', 'CC', 'C', 'TT']
COV = {'Bloomberg file in the repo': dict(CL=1, HO=1, CT=1, CB=1, CSC=1, CC=1, DA=.5),
       'Team’s Databento contracts': dict(CL=1, HO=1, GC=1, ZS=1, ZW=1, ZO=1, ZR=1, CT=1, CB=1, CSC=1, DA=1, RS=1, CC=1),
       'FirstRate bundle': {k: 1 for k in LEGS if k != 'TT'}}
head = '<tr><th></th>' + ''.join(f'<th style="width:50px;font-size:17px">{l}</th>' for l in LEGS) + '</tr>'
rows = ''
for name, c in COV.items():
    cells = ''.join('<td><span class="dot{}"></span></td>'.format('' if c.get(l) == 1 else (' half' if c.get(l) else ' none')) for l in LEGS)
    rows += f'<tr><td class="rl" style="font-size:20px">{name}</td>{cells}</tr>'
S.append((f"""
<div class="kicker">Part 4 · Next steps</div>
<h2>Next: confirm on Nour’s files, then rerun on longer, independent data</h2>
<div class="cols" style="gap:36px">
<div class="card" style="flex:0 0 1060px">
<h3>Which source covers which leg of the 14 pairs</h3>
<table class="grid" style="margin-top:6px">{head}{rows}</table>
<p style="font-size:17px;color:#4A5568;margin-top:8px">Full dot: covered. Half dot: stops in July 2022. Empty: missing. DA (milk) is listed as DC by FirstRate and Databento. TT is cotton on NYMEX.</p>
<ul style="margin-top:8px">
<li class="t" style="font-size:23px"><b>FirstRate “Futures, most active”</b>, through Prof. Robbins: 14 of 15 legs, so 12 of 14 pairs; one file per contract since 2008; bars from one minute to one day. Requested on 26 October for 9 legs; to follow up, adding ZO, CB, DC, C and CC.</li>
<li class="t" style="font-size:23px"><b>Bloomberg at Columbia:</b> settlement prices and open interest as a second source; search for TT.</li>
<li class="t" style="font-size:23px"><b>WRDS:</b> settlement series, already used by a teammate for CB/ZO; next for rice.</li>
</ul>
</div>
<div class="col" style="flex:1;gap:18px">
<div class="card"><h3>First, three checks on Nour’s files</h3><p>The lag in one of his runs; the HO/HO2 or GC/GC2 price ratio between rolls; the units of his cotton and oats prices.</p></div>
<div class="card"><h3>Then, one correction at a time</h3><p>Same-date bars, stitcher segments, costs in ticks, size on the real stop distance, bounded hedge ratio, volume cap, filter on.</p></div>
<div class="card"><h3>What longer data buys</h3><p>18 years instead of 2.4: enough trades to say whether a corrected pair earns anything.</p></div>
</div>
</div>
""", 'Coverage read from doc/columbia/full_new_data.csv (main), data/future/ on the data branch, and the FirstRate listing of 5 November 2026. Bloomberg tickers and the identity of TT are to confirm on the terminal.', False))

# ---------------------------------------------------------------- 20. where everything is
S.append((f"""
<div class="kicker">Part 4 · Files</div>
<h2>Where everything is, and how to rerun</h2>
<div class="cols" style="gap:44px">
<div class="col" style="flex:0 0 900px">
<div class="tree">research/alex_pair_audit/            <span>branch alex, based on data</span>
├── README.md                        <span>overview, status of each statement</span>
├── presentations/
│   ├── p010_simple_results_for_meeting.pdf   <span>to present</span>
│   ├── p010_long_context_method_results.pdf  <span>background</span>
│   ├── p010_detailed_findings_with_code.pdf  <span>reference</span>
│   └── source/                      <span>scripts and images of the decks</span>
├── {EN}/
│   ├── README.md                    <span>8 findings, limits, file list</span>
│   ├── scripts/  prices/  engine_runs/  results/  charts/
├── {AG}/
│   ├── README.md                    <span>9 findings, limits, to verify</span>
│   ├── scripts/  prices/  engine_inputs/
│   └── engine_runs/  results/
└── deck_charts/</div>
</div>
<div class="col" style="flex:1;gap:18px">
<div class="card"><h3>Rerun the agricultural pairs</h3><p>From the repository root, on the branch <code>alex</code>:</p>
<div class="tree" style="font-size:17.5px;margin-top:12px;padding:16px 18px">A=research/alex_pair_audit/{AG}/scripts
python $A/build_fronts.py . out/fronts
python $A/run_pairs.py   . out/fronts out
python $A/analyze.py     . out/fronts out</div></div>
<div class="card"><h3>Requirements</h3><p>Python 3.12, <code>nautilus_trader==1.231.0</code>, <code>statsmodels</code>, <code>pandas</code>, <code>matplotlib</code>.</p></div>
<div class="card"><h3>Energy pairs</h3><p>The scripts are listed in running order in <code>{EN}/README.md</code>.</p></div>
</div>
</div>
""", 'Nothing in src/ is changed by this work: the branch only adds the folder research/alex_pair_audit/.', False))

ROOMY = '''
h2 { font-size: 52px; }
h3 { font-size: 30px; }
.card { padding: 26px 30px; }
.card p, .card li, p.t, li.t { font-size: 25.5px; line-height: 1.42; }
.step .b { font-size: 25.5px; } .step .n { flex: 0 0 48px; height: 48px; font-size: 23px; }
.lead { font-size: 29px; }
.band { font-size: 24.5px; padding: 22px 30px; }
.cols { margin-top: 30px; align-items: stretch; }
.formula { font-size: 35px; }
.flow .box h3 { font-size: 27px; } .flow .box p { font-size: 22px; } .flag { font-size: 20.5px; }
.flow .box .file { font-size: 15.5px; word-break: normal; overflow-wrap: anywhere; }
.tree { font-size: 20px; }
.tile .sub { font-size: 24px; }
.grid td.rl { font-size: 20px; }
'''
html_out = page('p010 pair audit: context, method and results', S, fonts, ROOMY)
here = os.path.dirname(os.path.abspath(__file__))
open(os.path.join(here, 'long.html'), 'w', encoding='utf-8').write(html_out)
to_pdf(os.path.join(here, 'long.html'), out_pdf)
print('written', out_pdf, len(S), 'slides')
