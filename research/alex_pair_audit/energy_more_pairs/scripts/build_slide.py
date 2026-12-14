"""Two-page PDF insert for the meeting of 4 December: the energy-pairs extension.
Usage: build_slide.py <deck_lib_dir> <fonts_node_modules_or_dash> <outdir> <out_pdf>"""
import sys, os, shutil
sys.path.insert(0, sys.argv[1])
from deck_lib import page, to_pdf
lib, fonts, out, pdf = sys.argv[1], (None if sys.argv[2] == '-' else sys.argv[2]), sys.argv[3], sys.argv[4]
os.makedirs(out + '/img', exist_ok=True); shutil.copy(out + '/energy_pairs_chart.png', out + '/img/energy_pairs_chart.png')

def card(title, body):
    return f'<div class="card"><h3>{title}</h3>{body}</div>'

S = []
S.append((f"""
<div class="kicker">More pairs with an economic tie · energy</div>
<h2>Three more energy pairs, named in advance: few trades, same picture</h2>
<p class="lead" style="margin-top:6px">Crude against its products (CL/XB, HO/XB) and WTI against Brent (CL/CO), next to CL/HO. Bloomberg file of the repository, true front month, both legs on the same day, Nour's rules, $10 million per pair.</p>
<img src="img/energy_pairs_chart.png" style="width:1500px;height:581px;margin-top:4px;align-self:center" alt="Left: total return of the four energy pairs with the cointegration gate on and orders at the next close, on the report window and on October 2020 to February 2026. Right: WTI against Brent with the gate off, as delivered plus 111 percent with 38 trades, both legs on the same day minus 18 percent, same day with fill at the next close minus 20 percent.">
<div class="band"><b>With the gate on, the four pairs make 10 trades in 5.3 years</b>, all of them in 2024 and 2025. The three new pairs add trades but no evidence: two are flat, and WTI/Brent is stopped out on each supply shock.</div>
""", 'Source: energy_more_pairs/results/energy_summary_all.csv and screen_summary.csv (scripts build_energy_fronts.py, run_energy_pairs.py, screen_energy.py). Prices: doc/columbia/full_new_data.csv. Engine unchanged; timing as in the fix branch, costs $2 per contract only.', False))

S.append((f"""
<div class="kicker">More pairs with an economic tie · energy</div>
<h2>What the three new pairs say</h2>
<div class="cols" style="gap:36px;margin-top:10px">
{card('CL/XB, crude against gasoline', '<p>The test passes in <b>7 of 11</b> windows on the report window, the best rate after GC/GC2. Return <b>+6.4%</b> on 2 trades there, <b>+0.2%</b> on 2 trades since 2020.</p><p>Candidate for the longer history, like CL/HO.</p>')}
{card('HO/XB, heating oil against gasoline', '<p>Passes in <b>3 of 11</b> windows. No trade on the report window, 2 trades since 2020 for <b>−3.3%</b>.</p><p>Two products of one barrel, yet the gap follows the seasons more than it reverts.</p>')}
{card('CL/CO, WTI against Brent', '<p>Passes in <b>4 of 11</b> windows, return correlation 0.99, and still <b>−17%</b> on 4 trades: each entry comes after a supply shock (January and June 2025), and the stop is hit.</p><p>As delivered, with leg B a day late: <b>+111%</b>. Once aligned: <b>−18%</b>.</p>')}
</div>
<div class="cols" style="gap:36px;margin-top:30px">
{card('Trade count', '<p>Gate on, orders at the next close: <b>0.07 entries per 10 trading days</b> for the four pairs together since 2020 (0.12 on the report window). Gate off: 0.19 and 0.46.</p><p>Adding pairs with a tie does not change the frequency class of the strategy.</p>')}
{card('Screen', '<p>108 walk-forward tests, <b>31 passes</b>, about 5 expected by chance. The passes cluster in 2024 and 2025 (16 of 44) more than in 2020 to 2023 (15 of 64).</p>')}
{card('Limits', '<p>Bloomberg last prices, not settlements; costs $2 per contract only (the fix branch charges ticks, impact and rolls); Brent expiry rule validated on volume, to confirm; 2 to 4 trades per pair.</p>')}
</div>
""", 'Source: energy_more_pairs/results/screen_summary.csv, screen_windows.csv, energy_summary_all.csv; trades in results/runs/(window)/(run)/trades.csv. Order sizes: about 110 CL and 85 XB contracts against 300,000 and 65,000 traded a day.', False))

EXTRA = '''
.slide { padding: 72px 128px 120px; }
h2 { font-size: 46px; }
.lead { font-size: 27px; }
.card { padding: 26px 30px; } .card h3 { font-size: 27px; } .card p { font-size: 22px; line-height: 1.42; }
.band { font-size: 24px; }
'''
html_path = out + '/energy_slides.html'
open(html_path, 'w', encoding='utf-8').write(page('p010: energy pairs extension', S, fonts, EXTRA))
to_pdf(html_path, pdf); print('written', pdf, len(S), 'slides')
