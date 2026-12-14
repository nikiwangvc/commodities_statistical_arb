"""Simple presentation for the meeting: three observations, one idea per page, a small example before each real case.
Meant to be read after the long deck (context and vocabulary).
Usage: build_simple.py <main_branch_root> <fonts_node_modules_or_dash> <out_pdf>
Run from presentations/source/ (images are read from ./img)."""
import sys, os
from deck_lib import code, page, to_pdf

repo, fonts, out_pdf = sys.argv[1], (None if sys.argv[2] == '-' else sys.argv[2]), sys.argv[3]
EN, AG = 'energy_CL-HO_HO-HO2', 'agri_CT-ZO_ZO-ZR'
S = []


def step(n, body):
    return f'<div class="step"><div class="n">{n}</div><div class="b">{body}</div></div>'


def card(title, body, style=''):
    return f'<div class="card" style="flex:1;{style}"><h3>{title}</h3>{body}</div>'


# ---------------------------------------------------------------- 1. cover (no pair numbers)
S.append(("""
<div class="kicker" style="margin-top:120px">IEOR 4511 · Project p010 · 6 November 2026</div>
<h1 style="margin-top:28px;max-width:1560px">Four pairs on Nour’s engine: what we observed</h1>
<p class="lead" style="max-width:1500px;margin-top:28px">Three observations from running CL/HO, HO/HO2, CT/ZO and ZO/ZR. Each one comes with a small example and a way to check it on Nour’s own files.</p>
<div class="tiles" style="margin-top:64px;gap:48px">
<div class="tile"><div class="lab">Observation 1 · Timing</div><div class="sub" style="color:#FBFBF8">One of the two legs is read with the previous day’s price.</div></div>
<div class="tile"><div class="lab">Observation 2 · Price series</div><div class="sub" style="color:#FBFBF8">The “front” and “second” series often hold the same contract.</div></div>
<div class="tile"><div class="lab">Observation 3 · Two pairs</div><div class="sub" style="color:#FBFBF8">Cotton, oats and rice do not move together.</div></div>
</div>
""", 'Alexandre Amalric. The background (the strategy, its rules, the vocabulary) is in the long deck.', True))

# ---------------------------------------------------------------- 2. what we did
S.append((f"""
<div class="kicker">Method</div>
<h2>What we did</h2>
<div class="cols big" style="gap:56px">
<div class="col" style="flex:0 0 1060px;gap:40px">
{step(1, 'We ran Nour’s engine as it is. No line of code was changed.')}
{step(2, 'We gave it prices from other sources, Bloomberg and Databento, because Nour’s price files are not in the repository.')}
{step(3, 'We read the engine’s own output files to see which prices it used and what it traded.')}
</div>
<div class="col" style="flex:1">
<div class="card"><h3>What made this possible</h3><p>The engine ran on new data without any change, and it records every price it sees and every order it fills.</p></div>
</div>
</div>
<div class="band"><b>Because our data are not Nour’s,</b> the last page lists two checks to run on his files.</div>
""", 'Engine: src/engine/backtest/single_lag.py on the main branch. Output files read: timeseries.csv, nt_fills.csv and trades.csv of each run.', False))

# ---------------------------------------------------------------- 3. observation 1: made-up example
S.append(("""
<div class="kicker">Observation 1 · Timing</div>
<h2>One leg is read with the previous day’s price</h2>
<div class="cols big" style="gap:72px;align-items:center">
<div style="flex:0 0 860px">
<p class="kicker" style="color:#4A5568;margin-bottom:14px">An example with made-up prices</p>
<table class="toy">
<tr><th></th><th>Monday close</th><th>Tuesday close</th></tr>
<tr><td class="rl">Leg A</td><td>100</td><td><span class="use">102</span></td></tr>
<tr><td class="rl">Leg B</td><td><span class="use">50</span></td><td>51</td></tr>
</table>
<p class="t" style="margin-top:22px;color:#4A5568">Framed in orange: the two prices the engine compares on Tuesday.</p>
</div>
<div class="col" style="flex:1;gap:22px">
<p class="lead" style="margin-top:0;color:#14213D">On Tuesday both legs rise by 2%. The gap between them has not changed.</p>
<p class="lead" style="margin-top:0;color:#14213D">The engine compares leg A of Tuesday with leg B of Monday. It sees leg A 2% higher against leg B: a gap that is not there.</p>
</div>
</div>
""", 'The numbers on this page are invented to show the mechanism. The next page shows a real case.', False))

# ---------------------------------------------------------------- 4. observation 1: in the engine
S.append((f"""
<div class="kicker">Observation 1 · Timing</div>
<h2>Where we see it in Nour’s engine</h2>
<div class="cols big4" style="gap:52px">
<div class="col" style="flex:0 0 940px;gap:22px">
{code(repo, 'src/strategies/base/lifecycle.py', [(97, 101)], hl={98, 101})}
<p class="t"><b>Line 98:</b> the calculation starts when leg A’s bar arrives.</p>
<p class="t"><b>Line 101:</b> leg B is taken from memory. Its bar for that day has not arrived yet, so the last one in memory is the day before.</p>
</div>
<div class="col" style="flex:1">
<div class="card"><h3>A real case: HO/HO2, 8 October 2024</h3>
<p>HO2 closed at <b>2.0577</b> that day.</p>
<p>The engine used <b>2.1389</b>, the close of 7 October, to compute the signal and to record the sale of 205 contracts.</p>
<p>In all our runs, the column <code>price_b</code> of <code>timeseries.csv</code> is the previous day’s close, on every day.</p></div>
</div>
</div>
""", f'Real case: {EN}/engine_runs/as_delivered/, files nt_fills.csv and timeseries.csv. Checked on the four pairs; details in {EN}/README.md, finding 1.', False))

# ---------------------------------------------------------------- 5. observation 1: effect
S.append((f"""
<div class="kicker">Observation 1 · Timing</div>
<h2>What it changes for HO/HO2</h2>
<div class="cols" style="gap:48px;align-items:flex-start">
<img class="chart" src="img/simple_ho_account.png" style="width:1080px;height:550px" alt="Account value for HO/HO2 from June 2020 to February 2026, starting at 10 million dollars. Engine as delivered: 16.1 million. Same engine with both legs read on the same day: 10.3 million.">
<div class="col" style="flex:1;gap:22px">
<p class="t"><b>Start:</b> $10 million in June 2020.</p>
<p class="t"><b>As delivered:</b> $16.1 million in February 2026.</p>
<p class="t"><b>Both legs read on the same day:</b> $10.3 million.</p>
<p class="t" style="color:#4A5568">The two months of heating oil move almost identically. Reading one of them a day late shows gaps that close by themselves the next day.</p>
</div>
</div>
<div class="band"><b>What differs between the two lines:</b> only the day on which leg B is read. The rules and the prices are the same.</div>
""", f'Source: equity column of timeseries.csv in {EN}/engine_runs/as_delivered/repo_full_HO_HO2/ and legs_aligned/repo_full_HO_HO2/. Bloomberg prices from doc/columbia/full_new_data.csv.', False))

# ---------------------------------------------------------------- 6. observation 2: example
def chip(label, text, color):
    return f'<div style="flex:1;background:{color};border-radius:14px;padding:32px 36px"><div style="font-size:20px;font-weight:700;letter-spacing:1.4px;text-transform:uppercase;color:#4A5568">{label}</div><div style="font-family:\'Space Grotesk\',sans-serif;font-weight:600;font-size:42px;margin-top:10px;color:#14213D">{text}</div></div>'
S.append((f"""
<div class="kicker">Observation 2 · Price series</div>
<h2>The “front” and “second” series often hold the same contract</h2>
<p class="lead">Heating oil on 15 January 2025: which contract is in each series?</p>
<div style="margin-top:44px">
<p class="kicker" style="color:#4A5568;margin-bottom:14px">What we expected</p>
<div style="display:flex;gap:28px">{chip('Front series (HO)', 'Contract expiring 28 February 2025', '#F1F0EA')}{chip('Second series (HO2)', 'Contract expiring 31 March 2025', '#DCE8F7')}</div>
<p class="kicker" style="color:#4A5568;margin:48px 0 14px 0">What we found when rebuilding the series with the repository’s code</p>
<div style="display:flex;gap:28px">{chip('Front series (HO)', 'Contract expiring 30 June 2025', '#F9DCCB')}{chip('Second series (HO2)', 'Contract expiring 30 June 2025', '#F9DCCB')}</div>
</div>
<p class="lead" style="margin-top:48px;color:#14213D;font-size:38px">Both series hold the same contract, four months further out.</p>
""", f'Source: column source_contract_expiry in {EN}/prices/HO_repo_stitcher.csv and HO2_repo_stitcher.csv (built with src/brokers/ib/continuous/stitcher_ratio.py), against HO_true_roll.csv and HO2_true_roll.csv.', False))

# ---------------------------------------------------------------- 7. observation 2: chart
S.append((f"""
<div class="kicker">Observation 2 · Price series</div>
<h2>What it looks like in the prices</h2>
<div class="cols" style="gap:48px;align-items:flex-start">
<img class="chart" src="img/simple_gap_2024.png" style="width:1080px;height:550px" alt="Gap between the two heating oil series during 2024. The true front and second month gap moves every day. The gap between the two stitched series stays flat for weeks and then steps.">
<div class="col" style="flex:1;gap:22px">
<p class="t"><b>Orange:</b> the true front month against the true second month. The gap moves every day.</p>
<p class="t"><b>Blue:</b> the two stitched series. The gap stays flat for weeks, because both are the same contract. It steps when the contract changes.</p>
<p class="t" style="color:#4A5568">From 2020 to 2026, both series hold the same contract on 93 days out of 100. In 2024, on every day.</p>
</div>
</div>
""", f'Source: {EN}/prices/ and results/same_contract_share.csv. The blue line is moved up or down to sit next to the orange one: only its shape matters.', False))

# ---------------------------------------------------------------- 8. observation 2: why it matters
S.append((f"""
<div class="kicker">Observation 2 · Price series</div>
<h2>Why it matters, and what may differ on Nour’s side</h2>
<div class="cols big" style="gap:40px">
{card('Why it matters', '<p>A calendar pair such as HO/HO2 then compares a contract with itself. The true gap is zero, so there is nothing to trade.</p><p>In our run, this was the case for 27 of the 28 HO/HO2 trades.</p>')}
{card('What may differ on Nour’s side', '<p>The result depends on how much history each contract has when the series are built. We used six months, the default of the download script.</p><p>Nour’s own files may be different. A simple check is on the last page.</p>')}
</div>
""", f'Source: {EN}/results/same_contract_share.csv. Download default: duration_str = "6 M" in src/brokers/ib/continuous/downloader.py.', False))

# ---------------------------------------------------------------- 9. observation 3: same direction
S.append((f"""
<div class="kicker">Observation 3 · Two pairs</div>
<h2>Cotton, oats and rice do not move together</h2>
<p class="lead">On how many days do the two legs of a pair move in the same direction?</p>
<div class="cols" style="gap:48px;align-items:center;margin-top:18px">
<img class="chart" src="img/simple_same_direction.png" style="width:1080px;height:444px" alt="Share of days on which the two legs move in the same direction: HO/HO2 98 percent, CL/HO 80 percent, CT/ZO 51 percent, ZO/ZR 52 percent. A coin flip gives 50 percent.">
<div class="col" style="flex:1;gap:22px">
<p class="t">For the two energy pairs, the legs move together on most days.</p>
<p class="t">For CT/ZO and ZO/ZR, it is no more often than a coin flip.</p>
</div>
</div>
<div class="band"><b>Why it matters.</b> The strategy bets that a gap between two related prices will close. For these two pairs we do not see a relation that would close it.</div>
""", f'Daily closes. Energy pairs: June 2020 to February 2026, true front-month series in {EN}/prices/. CT/ZO and ZO/ZR: 20 November 2023 to 10 April 2026, {AG}/prices/.', False))

# ---------------------------------------------------------------- 10. observation 3: next to the report
def res(lab, num, sub, tone):
    return f'<div style="flex:1;background:{tone};border-radius:14px;padding:22px 28px"><div style="font-size:18px;font-weight:700;letter-spacing:1.4px;text-transform:uppercase;color:#4A5568">{lab}</div><div style="font-family:\'Space Grotesk\',sans-serif;font-weight:600;font-size:50px;margin-top:4px;color:#14213D">{num}</div><div style="font-size:24px;color:#4A5568">{sub}</div></div>'
S.append((f"""
<div class="kicker">Observation 3 · Two pairs</div>
<h2>Our runs next to the report</h2>
<div style="display:flex;gap:28px;align-items:center;margin-top:30px">
<div style="flex:0 0 250px"><h3>CT / ZO</h3><p class="t" style="font-size:24px;color:#4A5568">cotton, oats</p></div>
{res('Nour’s report', '+3.2%', '4 trades', '#F1F0EA')}{res('Our run', '−7.5%', '1 trade', '#DCE8F7')}
</div>
<div style="display:flex;gap:28px;align-items:center;margin-top:22px">
<div style="flex:0 0 250px"><h3>ZO / ZR</h3><p class="t" style="font-size:24px;color:#4A5568">oats, rough rice</p></div>
{res('Nour’s report', '+4.6%', '3 trades', '#F1F0EA')}{res('Our run', '+6.2%', '3 trades', '#DCE8F7')}
</div>
<div class="cols" style="gap:56px;margin-top:32px">
<div style="flex:1"><p class="t"><b>How to read it:</b> +4.6% means that $10 million becomes $10.46 million between 20 November 2023 and 10 April 2026.</p></div>
<div style="flex:1"><p class="t"><b>What it says:</b> ZO/ZR is close to the report. On CT/ZO our only trade was closed at the stop in February 2024, after cotton rose about 12% in three weeks. With so few trades, neither set of numbers proves much.</p></div>
</div>
""", f'Our run: the report’s rules (cointegration filter on), Databento prices, both legs read on the same day and orders filled at the next close. Source: {AG}/results/results_summary.csv; report, section 3. Other settings give −9% to −7% and −4% to +6%.', False))

# ---------------------------------------------------------------- 11. oats is a small market
def hbar(label, n, total, color):
    w = round(100 * n / total)
    return f'<div style="margin-top:44px"><div style="font-size:32px;color:#2D3748;margin-bottom:12px">{label}</div><div style="display:flex;align-items:center;gap:22px"><div style="height:84px;width:{w}%;background:{color};border-radius:0 10px 10px 0"></div><div style="font-family:\'Space Grotesk\',sans-serif;font-weight:600;font-size:50px;white-space:nowrap">{n} contracts</div></div></div>'
S.append((f"""
<div class="kicker">Observation 3 · Two pairs</div>
<h2>A practical point: oats is a small market</h2>
<div class="cols big" style="gap:64px;align-items:center">
<div style="flex:0 0 1000px">
{hbar('Typical order for oats in our runs', 196, 440, '#2a78d6')}
{hbar('Typical day of trading in that oats contract', 357, 440, '#9aa0a8')}
</div>
<div class="col" style="flex:1;gap:22px">
<p class="t">The order is about half of what trades in a whole day.</p>
<p class="t">The backtest fills it at the closing price. On a real market, an order of that size would move the price.</p>
</div>
</div>
<div class="band"><b>For a $10 million account.</b> A larger account would need proportionally more contracts.</div>
""", f'Medians over the 18 entries of our two runs with orders filled at the next close. Source: {AG}/results/entries_size_vs_volume.csv; daily volume from {AG}/prices/ZO_front_mapping.csv.', False))

# ---------------------------------------------------------------- 12. limits
S.append((f"""
<div class="kicker">Limits</div>
<h2>What these runs cannot say</h2>
<div class="cols big" style="gap:36px">
{card('Not Nour’s data', '<p>Our prices come from Bloomberg and Databento. We cannot match his trades one by one.</p>')}
{card('Few trades', '<p>One to ten trades per run on the report’s window. Returns alone prove little, in either direction.</p>')}
{card('To be confirmed', '<p>Observations 1 and 2 come from how the code behaves on our data. They need to be confirmed on Nour’s files.</p>')}
</div>
""", f'More detail in {EN}/README.md and {AG}/README.md, sections “Limits”.', False))

# ---------------------------------------------------------------- 13. next steps
S.append((f"""
<div class="kicker">Next steps</div>
<h2>Two quick checks with Nour, then more data</h2>
<div class="cols" style="gap:40px">
<div class="card" style="flex:1.25">
<h3>Two checks on Nour’s files</h3>
<ol style="margin-top:8px">
<li class="t"><b>Timing:</b> in one backtest run, is <code>price_b</code> the close of leg B on that day, or on the day before?</li>
<li class="t"><b>Price series:</b> divide <code>HO.csv</code> by <code>HO2.csv</code>. If the result stays flat for weeks, both files hold the same contract.</li>
</ol>
<p style="margin-top:14px;color:#4A5568">They need the price files and one run folder, which are not in the repository.</p>
</div>
<div class="card" style="flex:1">
<h3>Then</h3>
<ul style="margin-top:8px">
<li class="t"><b>Longer history:</b> the FirstRate data, through Prof. Robbins, covers 12 of the 14 pairs since 2008.</li>
<li class="t"><b>One correction at a time:</b> rerun each pair and report how it moves.</li>
</ul>
</div>
</div>
<div class="band"><b>A question for Nour.</b> Which settings and which list of pairs produced the April report? The repository lists 12 pairs, and only GC/GC2 is among the 14 of the report.</div>
""", 'Smaller points (costs, position size, hedge ratio) are in the detailed deck, p010_detailed_findings_with_code.pdf, and in the README files.', False))

SIMPLE = '''
h2 { font-size: 54px; }
h3 { font-size: 33px; }
.card { padding: 30px 34px; }
.card p, .card li, p.t, li.t { font-size: 29px; line-height: 1.42; }
.card p + p { margin-top: 14px; }
li { margin-top: 12px; }
.step { gap: 24px; } .step .b { font-size: 31px; line-height: 1.38; padding-top: 4px; } .step .n { flex: 0 0 54px; height: 54px; font-size: 26px; }
.lead { font-size: 32px; line-height: 1.4; }
.band { font-size: 27px; padding: 24px 32px; }
.cols { margin-top: 34px; align-items: stretch; }
.tile .lab { font-size: 20px; } .tile .sub { font-size: 30px; line-height: 1.32; margin-top: 14px; }
.code pre { font-size: 21px; line-height: 1.6; } .code .path { font-size: 17px; } .code .no { width: 60px; }
.foot { font-size: 16px; }
.toy { border-collapse: separate; border-spacing: 0 10px; }
.toy th { font-size: 22px; font-weight: 600; color: #4A5568; padding: 0 34px 6px 34px; text-align: center; }
.toy td { font-family: 'Space Grotesk', sans-serif; font-weight: 600; font-size: 60px; text-align: center; padding: 14px 34px; background: #F1F0EA; }
.toy td.rl { font-family: 'Inter', sans-serif; font-size: 28px; font-weight: 600; text-align: left; background: transparent; padding-left: 0; }
.toy tr td:nth-child(2) { border-radius: 14px 0 0 14px; } .toy tr td:last-child { border-radius: 0 14px 14px 0; }
.big.cols, .big4.cols { margin-top: 56px; }
.big .card { padding: 40px 44px; } .big h3 { font-size: 38px; margin-bottom: 8px; }
.big .card p, .big p.t, .big .lead { font-size: 35px; line-height: 1.45; }
.big .card p + p { margin-top: 20px; }
.big .step { gap: 28px; } .big .step .b { font-size: 37px; line-height: 1.38; padding-top: 6px; } .big .step .n { flex: 0 0 64px; height: 64px; font-size: 30px; }
.big .toy td { font-size: 78px; padding: 22px 50px; } .big .toy th { font-size: 26px; } .big .toy td.rl { font-size: 33px; }
.big4 .code pre { font-size: 25px; } .big4 .code .path { font-size: 19px; } .big4 p.t { font-size: 32px; } .big4 .card p { font-size: 32px; } .big4 .card { padding: 38px 42px; } .big4 h3 { font-size: 36px; }
.toy .use { display: inline-block; border: 4px solid #F08A5D; border-radius: 14px; padding: 0 20px; background: #F9DCCB; }
'''
html_out = page('p010 pair audit: simple results', S, fonts, SIMPLE)
here = os.path.dirname(os.path.abspath(__file__))
open(os.path.join(here, 'simple.html'), 'w', encoding='utf-8').write(html_out)
to_pdf(os.path.join(here, 'simple.html'), out_pdf)
print('written', out_pdf, len(S), 'slides')
