"""Shared helpers for the two presentations: page style, code excerpts read from the repository, PDF export.
Slides are 1920 x 1080 HTML pages printed to PDF with Chromium (Playwright)."""
import base64, html, os, re

INK, SOFT, SURF, CARD, DARK, ACC, ACC_TXT = '#14213D', '#4A5568', '#FBFBF8', '#F1F0EA', '#14213D', '#F08A5D', '#B4532A'

FONT_FILES = [  # (family, weight, package, file)
    ('Inter', 400, 'inter', 'inter-latin-400-normal.woff2'), ('Inter', 600, 'inter', 'inter-latin-600-normal.woff2'),
    ('Inter', 700, 'inter', 'inter-latin-700-normal.woff2'),
    ('Space Grotesk', 500, 'space-grotesk', 'space-grotesk-latin-500-normal.woff2'), ('Space Grotesk', 600, 'space-grotesk', 'space-grotesk-latin-600-normal.woff2'),
    ('JetBrains Mono', 400, 'jetbrains-mono', 'jetbrains-mono-latin-400-normal.woff2'), ('JetBrains Mono', 700, 'jetbrains-mono', 'jetbrains-mono-latin-700-normal.woff2'),
]


def font_css(fonts_dir):
    """Embed the fonts when the @fontsource packages are available; otherwise fall back to system fonts."""
    out = []
    for fam, wt, pkg, fn in FONT_FILES:
        p = os.path.join(fonts_dir or '', '@fontsource', pkg, 'files', fn)
        if os.path.exists(p):
            b64 = base64.b64encode(open(p, 'rb').read()).decode()
            out.append(f"@font-face{{font-family:'{fam}';font-weight:{wt};font-style:normal;src:url(data:font/woff2;base64,{b64}) format('woff2');}}")
    return '\n'.join(out)


CSS = """
@page { size: 1920px 1080px; margin: 0; }
* { box-sizing: border-box; margin: 0; padding: 0; }
html { background: #5b6170; }
body { font-family: 'Inter', 'DejaVu Sans', Arial, sans-serif; color: #14213D; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
.slide { width: 1920px; height: 1080px; position: relative; overflow: hidden; background: #FBFBF8; padding: 60px 88px 0 88px; break-after: page; page-break-after: always; }
.slide.dark { background: #14213D; color: #FBFBF8; }
.kicker { font-size: 19px; font-weight: 600; letter-spacing: 2.2px; text-transform: uppercase; color: #B4532A; }
.dark .kicker { color: #F08A5D; }
h1 { font-family: 'Space Grotesk', 'Inter', sans-serif; font-weight: 600; font-size: 74px; line-height: 1.08; letter-spacing: -0.5px; }
h2 { font-family: 'Space Grotesk', 'Inter', sans-serif; font-weight: 600; font-size: 48px; line-height: 1.14; margin-top: 10px; letter-spacing: -0.3px; }
h3 { font-family: 'Space Grotesk', 'Inter', sans-serif; font-weight: 600; font-size: 27px; line-height: 1.2; }
.lead { font-size: 27px; line-height: 1.42; color: #4A5568; margin-top: 16px; }
.dark .lead { color: #C9D3E3; }
.foot { position: absolute; left: 88px; right: 88px; bottom: 30px; display: flex; justify-content: space-between; align-items: flex-end; gap: 48px; font-size: 16.5px; line-height: 1.38; color: #4A5568; }
.dark .foot { color: #C9D3E3; }
.foot .pg { font-weight: 600; white-space: nowrap; }
.cols { display: flex; gap: 44px; margin-top: 26px; align-items: flex-start; }
.col { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
.card { background: #F1F0EA; border-radius: 14px; padding: 24px 28px; }
.card.line { background: transparent; border-top: 3px solid #F08A5D; border-radius: 0; padding: 18px 0 0 0; }
.card h3 { margin-bottom: 10px; }
.card p, .card li, p.t, li.t { font-size: 22px; line-height: 1.43; color: #2D3748; }
.card p + p { margin-top: 10px; }
ul, ol { padding-left: 26px; }
li { margin-top: 7px; }
li::marker { color: #B4532A; font-weight: 700; }
b, strong { font-weight: 600; color: #14213D; }
.dark b { color: #FBFBF8; }
.mono, code, .code, .tree { font-variant-ligatures: none; font-feature-settings: 'liga' 0, 'calt' 0; }
.mono, code { font-family: 'JetBrains Mono', 'DejaVu Sans Mono', monospace; font-size: 0.86em; }
code { background: #E6E4DB; border-radius: 5px; padding: 1px 6px; color: #14213D; }
.code { background: #14213D; border-radius: 14px; overflow: hidden; }
.code .path { font-family: 'JetBrains Mono', 'DejaVu Sans Mono', monospace; font-size: 15.5px; color: #C9D3E3; background: #0D1730; padding: 10px 18px; display: flex; justify-content: space-between; gap: 20px; }
.code .path span { white-space: nowrap; }
.code .path span:last-child { color: #8C9AB5; }
.code pre { font-family: 'JetBrains Mono', 'DejaVu Sans Mono', monospace; font-size: 16.5px; line-height: 1.52; color: #E8ECF3; padding: 12px 0; }
.code .ln { display: block; padding-right: 16px; white-space: pre; }
.code .no { display: inline-block; width: 54px; text-align: right; color: #7C8AA5; margin-right: 18px; }
.code .hl { background: rgba(240,138,93,0.24); box-shadow: inset 4px 0 0 #F08A5D; }
.code .gap { display: block; color: #7C8AA5; padding-left: 72px; }
.fact { display: flex; gap: 18px; }
.fact .tag { flex: 0 0 112px; font-size: 15px; font-weight: 700; letter-spacing: 1.4px; text-transform: uppercase; color: #B4532A; padding-top: 6px; }
.fact .txt { font-size: 21.5px; line-height: 1.42; color: #2D3748; }
.tiles { display: flex; gap: 36px; margin-top: 40px; }
.tile { flex: 1; border-top: 3px solid #F08A5D; padding-top: 20px; }
.tile .lab { font-size: 19px; font-weight: 600; letter-spacing: 1.6px; text-transform: uppercase; color: #F08A5D; }
.tile .num { font-family: 'Space Grotesk', 'Inter', sans-serif; font-weight: 600; font-size: 46px; line-height: 1.15; margin-top: 10px; white-space: nowrap; }
.tile .sub { font-size: 21px; line-height: 1.4; color: #C9D3E3; margin-top: 10px; }
.band { position: absolute; left: 88px; right: 88px; bottom: 96px; background: #14213D; color: #FBFBF8; border-radius: 14px; padding: 20px 28px; font-size: 22px; line-height: 1.42; }
.band b { color: #F08A5D; }
.dark .band { background: #1D2D52; }
.light .tile .lab { color: #B4532A; } .light .tile .sub { color: #4A5568; }
img.chart { display: block; }
.grid { border-collapse: collapse; }
.grid th { font-size: 15.5px; font-weight: 600; color: #4A5568; padding: 0 0 8px 0; text-align: center; width: 39px; }
.grid td { text-align: center; padding: 7px 0; border-top: 1px solid #DAD8CE; }
.grid td.rl { text-align: left; font-size: 18px; font-weight: 600; color: #14213D; padding-right: 14px; white-space: nowrap; }
.dot { display: inline-block; width: 17px; height: 17px; border-radius: 50%; background: #1B8F66; }
.dot.half { background: linear-gradient(90deg, #1B8F66 50%, #FBFBF8 50%); border: 2px solid #1B8F66; }
.dot.none { background: transparent; border: 2px solid #B9B6A8; }
.formula { font-family: 'Space Grotesk', 'Inter', sans-serif; font-size: 30px; line-height: 1.35; color: #14213D; }
.formula i { font-style: italic; font-family: 'Inter', sans-serif; }
.step { display: flex; gap: 20px; align-items: flex-start; }
.step .n { flex: 0 0 44px; height: 44px; border-radius: 50%; background: #14213D; color: #FBFBF8; font-family: 'Space Grotesk', sans-serif; font-weight: 600; font-size: 22px; display: flex; align-items: center; justify-content: center; }
.step .b { font-size: 22px; line-height: 1.43; color: #2D3748; }
.flow { display: flex; gap: 0; align-items: stretch; margin-top: 30px; }
.flow .box { flex: 1; background: #F1F0EA; border-radius: 14px; padding: 20px 20px 22px 20px; position: relative; }
.flow .arrow { flex: 0 0 34px; display: flex; align-items: center; justify-content: center; color: #B4532A; font-size: 30px; font-weight: 700; }
.flow .box h3 { font-size: 24px; margin-bottom: 8px; }
.flow .box p { font-size: 19.5px; line-height: 1.4; color: #2D3748; }
.flow .box .file { font-family: 'JetBrains Mono', monospace; font-size: 14.5px; color: #4A5568; margin-top: 10px; word-break: break-all; line-height: 1.35; }
.flag { margin-top: 12px; font-size: 18.5px; line-height: 1.38; color: #14213D; background: #F9DCCB; border-radius: 9px; padding: 9px 12px; }
.flag b { color: #8A3B17; }
.tree { font-family: 'JetBrains Mono', monospace; font-size: 18.5px; line-height: 1.6; color: #E8ECF3; background: #14213D; border-radius: 14px; padding: 22px 26px; white-space: pre; }
.tree span { color: #8C9AB5; }
"""


def code(repo_root, rel_path, ranges, hl=(), label=None):
    """A code card with real line numbers. ranges: list of (first, last) line numbers, 1-based, shown with a gap mark between."""
    lines = open(os.path.join(repo_root, rel_path), encoding='utf-8').read().split('\n')
    picked = [lines[i - 1] for a, b in ranges for i in range(a, b + 1) if lines[i - 1].strip()]
    ind = min(len(l) - len(l.lstrip()) for l in picked) if picked else 0
    out = []
    for k, (a, b) in enumerate(ranges):
        if k: out.append('<span class="gap">⋮</span>')
        for i in range(a, b + 1):
            txt = html.escape(lines[i - 1][ind:] if lines[i - 1].strip() else '')
            out.append(f'<span class="ln{" hl" if i in hl else ""}"><span class="no">{i}</span>{txt}</span>')
    span = ', '.join(f'lines {a} to {b}' if a != b else f'line {a}' for a, b in ranges)
    return f'<div class="code"><div class="path"><span>{html.escape(label or rel_path)}</span><span>{span}</span></div><pre>{"".join(out)}</pre></div>'


def raw_code(label, rows, note=''):
    """A code-style card for lines quoted from an output file (no line numbers)."""
    body = ''.join(f'<span class="ln{" hl" if h else ""}" style="padding-left:20px">{html.escape(t)}</span>' for t, h in rows)
    return f'<div class="code"><div class="path"><span>{html.escape(label)}</span><span>{html.escape(note)}</span></div><pre>{body}</pre></div>'


def fact(tag, txt):
    return f'<div class="fact"><div class="tag">{tag}</div><div class="txt">{txt}</div></div>'


def slide(body, n, total, src='', dark=False, who='p010 pair audit'):
    foot = f'<div class="foot"><div class="src">{src}</div><div class="pg">{who} · {n} / {total}</div></div>'
    return f'<section class="slide{" dark" if dark else ""}">{body}{foot}</section>'


def page(title, slides, fonts_dir, extra_css=''):
    total = len(slides)
    body = '\n'.join(slide(b, i + 1, total, s, d) for i, (b, s, d) in enumerate(slides))
    return f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{html.escape(title)}</title><style>{font_css(fonts_dir)}{CSS}{extra_css}</style></head><body>{body}</body></html>'


def to_pdf(html_path, pdf_path):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={'width': 1920, 'height': 1080})
        pg.goto('file://' + os.path.abspath(html_path)); pg.wait_for_load_state('networkidle')
        pg.evaluate('document.fonts.ready')
        pg.pdf(path=pdf_path, width='1920px', height='1080px', print_background=True, prefer_css_page_size=True)
        b.close()
