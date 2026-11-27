# Build the 2026-11-27 IBKR Paper status deck (CB/CSC) through PowerPoint COM.
# No installs, no broker connection. Content sources are listed in doc/paper/deck/README.md.
# Usage (Windows PowerShell 5.1, from the repo root):
#   powershell -NoProfile -ExecutionPolicy Bypass -File doc/paper/deck/build_deck.ps1
# Placeholders still to be filled are written literally as [TBD].
# Text tokens (kept ASCII in this file): {->} arrow, {-} minus sign, {~} approx, {--} en dash, {x} times.
param(
 [string]$OutDir='C:\Users\25408\Downloads\paper_trading_update_20261127',
 [string]$PreviewDir=(Join-Path $env:TEMP 'paper_trading_update_20261127_preview')
)
$ErrorActionPreference='Stop'
New-Item -ItemType Directory -Path $OutDir -Force | Out-Null
New-Item -ItemType Directory -Path $PreviewDir -Force | Out-Null
$final=Join-Path $OutDir 'paper_trading_update_20261127.pptx'
$pdfPath=Join-Path $OutDir 'paper_trading_update_20261127.pdf'
foreach($p in @($final,$pdfPath)){ if(Test-Path -LiteralPath $p){ Remove-Item -LiteralPath $p -Force } }

$TOTAL=8
$DATE='27 November 2026'
$D1='D1 = diagnostic version (Johansen gate relaxed, late entry, pre-registered 2026-11-25 15:40 ET). Not the main strategy; its P&L is not evidence of edge.'

function Fx([string]$t) {
 return $t.Replace('{->}',[string][char]0x2192).Replace('{--}',[string][char]0x2013).Replace('{-}',[string][char]0x2212).Replace('{~}',[string][char]0x2248).Replace('{x}',[string][char]0x00D7)
}
function RGBColor([string]$hex) {
 return [Convert]::ToInt32($hex.Substring(0,2),16) + 256*[Convert]::ToInt32($hex.Substring(2,2),16) + 65536*[Convert]::ToInt32($hex.Substring(4,2),16)
}
$navy=RGBColor '243D35'; $ink=RGBColor '252B28'; $gray=RGBColor '606A64'; $paper=RGBColor 'FFFFFF'
$light=RGBColor 'F3F6F3'; $line=RGBColor 'DFE5DF'; $head=RGBColor 'E7EEE8'
$autoFill=RGBColor 'E3EEF7'; $autoLine=RGBColor '3E6A8F'; $manFill=RGBColor 'FBEBDD'; $manLine=RGBColor 'B4642A'
$tbdColor=RGBColor 'B4462A'

$app=New-Object -ComObject PowerPoint.Application
$pres=$app.Presentations.Add(0)
$pres.PageSetup.SlideWidth=960
$pres.PageSetup.SlideHeight=540
$script:qa=New-Object System.Collections.Generic.List[object]

function MarkTbd($tr) {
 # Colour every [TBD] occurrence so the coordinator can find placeholders at a glance.
 $text=$tr.Text; $start=0
 while(($i=$text.IndexOf('[TBD',$start)) -ge 0) {
  $j=$text.IndexOf(']',$i); if($j -lt 0){break}
  $chars=$tr.Characters($i+1,$j-$i+1); $chars.Font.Color.RGB=$tbdColor; $chars.Font.Bold=-1
  $start=$j+1
 }
}
function Txt($s,[string]$text,[double]$x,[double]$y,[double]$w,[double]$h,[double]$size=18,[int]$color=$ink,[bool]$bold=$false) {
 $sh=$s.Shapes.AddTextbox(1,[single]$x,[single]$y,[single]$w,[single]$h)
 $sh.Name='Text_'+$s.Shapes.Count
 $sh.TextFrame.MarginLeft=0; $sh.TextFrame.MarginRight=0; $sh.TextFrame.MarginTop=0; $sh.TextFrame.MarginBottom=0
 $sh.TextFrame.WordWrap=-1; $sh.TextFrame.AutoSize=0
 $tr=$sh.TextFrame.TextRange; $tr.Text=(Fx $text); $tr.Font.Name='Calibri'; $tr.Font.Size=$size; $tr.Font.Color.RGB=$color; $tr.Font.Bold= $(if($bold){-1}else{0})
 $tr.ParagraphFormat.SpaceAfter=5
 MarkTbd $tr
 $sh.TextFrame2.AutoSize=0
 $sh.Width=[single]$w; $sh.Height=[single]$h
 return $sh
}
function NewSlide([string]$section,[string]$title,[int]$number) {
 $s=$pres.Slides.Add($pres.Slides.Count+1,12)
 $s.FollowMasterBackground=0; $s.Background.Fill.Solid(); $s.Background.Fill.ForeColor.RGB=$paper
 $t=Txt $s $title 44 30 872 48 28 $navy $false
 $t.TextFrame.TextRange.Font.Name='Georgia'
 [void](Txt $s $section 44 84 872 36 13 $gray $false)
 [void](Txt $s ('CB/CSC IBKR Paper forward test     '+$DATE+'     '+$number+' / '+$TOTAL) 560 516 356 14 9 $gray $false)
 $s.Shapes.Item($s.Shapes.Count).TextFrame.TextRange.ParagraphFormat.Alignment=3
 return $s
}
function Footer($s,[string]$text) { [void](Txt $s $text 44 484 872 28 8 $gray $false) }
function Table($s,$rows,$widths,[double]$x,[double]$y,[double]$h,[double]$size=14) {
 $n=$rows.Count; $cols=$widths.Count; $total=($widths | Measure-Object -Sum).Sum
 $sh=$s.Shapes.AddTable($n,$cols,[single]$x,[single]$y,[single]$total,[single]$h); $t=$sh.Table
 for($c=1;$c -le $cols;$c++){ $t.Columns.Item($c).Width=[single]$widths[$c-1] }
 for($r=1;$r -le $n;$r++){
  $t.Rows.Item($r).Height=[single]($h/$n)
  for($c=1;$c -le $cols;$c++){
   $cell=$t.Cell($r,$c); $cs=$cell.Shape
   $cs.TextFrame.MarginLeft=8; $cs.TextFrame.MarginRight=6; $cs.TextFrame.MarginTop=4; $cs.TextFrame.MarginBottom=3; $cs.TextFrame.VerticalAnchor=3
   $tr=$cs.TextFrame.TextRange; $tr.Text=(Fx ([string]$rows[$r-1][$c-1])); $tr.Font.Name='Calibri'; $tr.Font.Size=$size; $tr.Font.Color.RGB=$ink; $tr.Font.Bold=0; $tr.ParagraphFormat.SpaceAfter=0
   $cs.Fill.Solid(); $cs.Fill.ForeColor.RGB=$(if($r -eq 1){$head}else{$paper})
   if($r -eq 1){ $tr.Font.Bold=-1; $tr.Font.Color.RGB=$navy }
   MarkTbd $tr
   foreach($border in 1..4){ $cell.Borders.Item($border).ForeColor.RGB=$line; $cell.Borders.Item($border).Weight=0.45 }
  }
 }
 return $sh
}
function Box($s,[string]$title,[string]$sub,[double]$x,[double]$y,[double]$w,[double]$h,[bool]$auto) {
 $sh=$s.Shapes.AddShape(5,[single]$x,[single]$y,[single]$w,[single]$h)
 $sh.Name='Box_'+$s.Shapes.Count
 $sh.Fill.Solid(); $sh.Fill.ForeColor.RGB=$(if($auto){$autoFill}else{$manFill})
 $sh.Line.ForeColor.RGB=$(if($auto){$autoLine}else{$manLine}); $sh.Line.Weight=1.25
 if(-not $auto){ $sh.Line.DashStyle=4 }
 $tf=$sh.TextFrame; $tf.MarginLeft=5; $tf.MarginRight=5; $tf.MarginTop=4; $tf.MarginBottom=4; $tf.WordWrap=-1; $tf.AutoSize=0; $tf.VerticalAnchor=3
 $tr=$tf.TextRange; $tr.Text=(Fx ($title+"`r"+$sub)); $tr.Font.Name='Calibri'; $tr.Font.Size=11; $tr.Font.Color.RGB=$ink; $tr.Font.Bold=0
 $tr.ParagraphFormat.Alignment=2; $tr.ParagraphFormat.SpaceAfter=2
 $p1=$tr.Paragraphs(1); $p1.Font.Bold=-1; $p1.Font.Size=13; $p1.Font.Color.RGB=$navy
 return $sh
}
function Arrow($s,[double]$x1,[double]$y,[double]$x2) {
 $ln=$s.Shapes.AddLine([single]$x1,[single]$y,[single]$x2,[single]$y)
 $ln.Line.ForeColor.RGB=$gray; $ln.Line.Weight=1.5; $ln.Line.EndArrowheadStyle=2
}

# ---------------------------------------------------------------- 1 Title
$s=NewSlide 'Two-week status for the course instructor and sponsor' 'Commodity pair forward test on IBKR Paper' 1
[void](Txt $s 'Pair: CB (CME butter) / CSC (CME cash-settled cheese). Broker: IBKR Paper account (simulated fills, no real money).' 44 140 872 40 17 $ink $false)
[void](Txt $s 'Status: paper trading is live' 44 192 872 40 30 $navy $true)
[void](Txt $s 'D1 diagnostic orders were submitted on IBKR Paper on 2026-11-25. The CSC leg filled; the CB leg is still working. The main version has had no signal so far.' 44 238 872 48 17 $ink $false)
$rows=@(
 @('What this deck shows','What it does not show'),
 @('Two weeks of replication and code review, the paper pipeline, the first IBKR Paper fills and what they revealed.','Any strategy edge. The reviewed backtests lose money on every variant, with one or two trades per pair.'),
 @('D1, a diagnostic version used to exercise the order and fill path while main is silent.','Performance of D1. Its P&L is not evidence of edge.')
)
[void](Table $s $rows @(436,436) 44 300 150 13)
Footer $s $D1

# ---------------------------------------------------------------- 2 Work: data and replication
$s=NewSlide 'Two weeks of work (1/2). Evaluation 2023-11-20..2026-04-10, $10m account per pair, V1 = PDF rules with corrected units.' 'Data and replication against the PDF' 2
$rows=@(
 @('Work item','Result'),
 @('Data acquisition','Databento dated contracts for 10 commodities, covering 11 of the 14 PDF pairs (TT/ZS, TT/TT2, C/CC still lack data). Topped up to 2026-11-24 for the paper test.'),
 @('Replication: CB/CSC','V1 {-}3.29% from 1 trade (40-day time exit) vs PDF +2.1% from 1 trade (2 days). Returns rounded.'),
 @('Replication: CSC/ZO','V1 {-}3.84% from 2 trades vs PDF +5.6% from 1 trade (8 days). Returns rounded.'),
 @('Gap diagnosis','Not units (V0 and V1 give identical signals). Not ratio adjustment (actual-contract P&L still {-}2.60% / {-}3.84%). Not timing: none of 16 timing / filter / exit settings matches. Not time sync. CSC/ZO trade 2 rests on a roll-distorted beta.'),
 @('Still open','Price source and roll table, the exact entry rule and the Johansen settings behind the PDF. We asked for the PDF''s trade dates.')
)
[void](Table $s $rows @(190,682) 44 126 340 12.5)
Footer $s 'Sources: doc/replication/meeting_20261106_cb_csc_zo.md, v1_audit_runs.md, real_contract_pnl.md, timing_sensitivity.md, time_sync_test.md, beta_stability.md; doc/paper/databento_topup.md.'

# ---------------------------------------------------------------- 3 Work: code issues, roll experiment, pair choice
$s=NewSlide 'Two weeks of work (2/2). Issues found in the supplied strategy code, and the roll experiment.' 'Code issues found and the roll experiment' 3
$rows=@(
 @('Finding','Evidence'),
 @('Stale leg B','The native engine read a stale leg B in 100% of decisions (592/592 and 602/602). V1 synchronizes both legs.'),
 @('Slippage not charged','Configured slippage 0.003 never enters the fee model; charging it lowers V1 further.'),
 @('P&L taken from equity','Trade statistics come from equity at signal dates, not from entry and exit fills.'),
 @('Roll-induced beta','CSC/ZO trade 2 used beta 18.3 after a ZO roll inside the fit window; a roll-consistent refit gives 6.4.'),
 @('Capacity','The V1 CB entry needed 66 contracts on a 42-contract day. With a 1% volume cap every entry is cancelled.'),
 @('Roll experiment','3 roll conventions {x} 2 pairs, rerun from scratch: all 6 lose money on both accounting bases. Independent review: bounded PASS.')
)
[void](Table $s $rows @(190,682) 44 122 300 12.5)
[void](Txt $s 'Paper candidate: CB/CSC, for its stable traded beta (0.6468), a shared CME session and a real dairy link.' 44 438 872 40 14 $navy $true)
Footer $s 'Sources: doc/replication/meeting_20261106_cb_csc_zo.md, roll_v2_results.md, roll_v2_review.md, beta_stability.md, v1_audit_runs.md; doc/paper/audit_and_candidate.md.'

# ---------------------------------------------------------------- 4 Paper pipeline
$s=NewSlide 'Signal on source close D, ticket on run date D+1. Orders go only to the IBKR Paper account.' 'The paper pipeline' 4
$bw=134; $gap=13.6; $by=124; $bh=96
$steps=@(
 @('Databento dated contracts','Top-up + ingest; Pu enters the API key',$false),
 @('Daily signal','daily_signal.py: main, shadow and D1 books',$true),
 @('Ticket','order_ticket.csv: dated contract, side, qty, limit',$true),
 @('IBKR Paper order','ib_paper_trader.py after Pu''s review, or by hand in TWS',$false),
 @('Fills and export','ib_paper_trader.py export; Flex / TWS',$true),
 @('Reconciliation','reconcile_ibkr.py: positions, P&L, equity, deviations',$true)
)
for($i=0;$i -lt $steps.Count;$i++){
 $x=44+$i*($bw+$gap)
 [void](Box $s $steps[$i][0] $steps[$i][1] $x $by $bw $bh $steps[$i][2])
 if($i -lt $steps.Count-1){ Arrow $s ($x+$bw+1) ($by+$bh/2) ($x+$bw+$gap-1) }
}
$lg=$s.Shapes.AddShape(5,44,232,22,14); $lg.Fill.ForeColor.RGB=$autoFill; $lg.Line.ForeColor.RGB=$autoLine
[void](Txt $s 'Scripted and tested offline' 72 232 380 16 12 $ink $false)
$lg=$s.Shapes.AddShape(5,470,232,22,14); $lg.Fill.ForeColor.RGB=$manFill; $lg.Line.ForeColor.RGB=$manLine; $lg.Line.DashStyle=4
[void](Txt $s 'Needs Pu (API key, order review and confirmation)' 498 232 418 16 12 $ink $false)
$rows=@(
 @('Check','Result'),
 @('Signal replay','1,188/1,188 paired strategy actions matched (CBCSC 592/592, CSCZO 596/596), including all 6 actionable signal dates.'),
 @('Reconciliation tests','Exact match, partial fill, rejected orders, one-leg fill, price slippage and TEST- round trip; $9,739,954 three-way equity match within $0.01.'),
 @('Paper-only safety','The order script refuses live ports (only 7497 / 4002), requires a single paper (DU) account, previews orders and needs a typed yes.'),
 @('Tests','38 passed (tests/paper, offline, 2026-11-27).')
)
[void](Table $s $rows @(170,702) 44 262 210 12)
Footer $s ($D1+' Sources: daily_signal_validation.md, reconciliation_validation.md, ib_paper_trader.md.')

# ---------------------------------------------------------------- 5 Live
$s=NewSlide 'D1 diagnostic orders on IBKR Paper, 2026-11-25 (times ET). The market is closed until Mon 2026-11-30.' 'Paper trading is live' 5
$rows=@(
 @('Leg','Order','What happened','Status'),
 @('CSCF7 SELL 2','LMT 1.558, GTC','Filled 1 @ 1.583 at 13:38:23 and 1 @ 1.582 at 13:40:00; commission $2.96 each','Filled'),
 @('CBF7 BUY 1','LMT 135.000, GTC','Rested about 20 min to the close unfilled (last quote bid 134.750 / ask 137.200)','Not filled'),
 @('CBF7 BUY 1 (requote)','LMT 135.975 (mid), GTC','One permitted requote under pre-registered Amendment 1, placed after the close','Open')
)
[void](Table $s $rows @(150,160,432,130) 44 122 200 12.5)
[void](Txt $s 'API export, 2026-11-27' 44 338 872 22 16 $navy $true)
[void](Txt $s ('Position CSCF7 {-}2 (avg cost 31647.04); NAV 999,849.31. CB contract: multiplier 20000 with price magnifier 100, which confirms CB prices are displayed in cents. ' +
 'D1 is short 2 CSCF7 without its CB leg until the CB order fills or D1 is flattened on 2026-11-30.') 44 364 872 64 14 $ink $false)
Footer $s ($D1+' Source: doc/paper/diagnostic_d1_preregistration.md (Amendment 1); ibkr export 2026-11-27.')

# ---------------------------------------------------------------- 6 Reconciliation placeholder
$s=NewSlide 'D1 book vs IBKR Paper: positions, fills, commissions, P&L and deviations.' 'First reconciliation' 6
$ph=$s.Shapes.AddShape(1,44,126,872,330)
$ph.Name='ReconciliationPlaceholder'
$ph.Fill.Solid(); $ph.Fill.ForeColor.RGB=$light; $ph.Line.ForeColor.RGB=$tbdColor; $ph.Line.DashStyle=4; $ph.Line.Weight=1.5
$tf=$ph.TextFrame; $tf.WordWrap=-1; $tf.AutoSize=0; $tf.VerticalAnchor=3
$tr=$tf.TextRange; $tr.Text='[TBD-reconciliation] Reconciliation table from reconcile_ibkr.py goes here'; $tr.Font.Name='Calibri'; $tr.Font.Size=20; $tr.ParagraphFormat.Alignment=2
MarkTbd $tr
Footer $s ($D1+' Source: scripts/paper/reconcile_ibkr.py on the 2026-11-27 API export.')

# ---------------------------------------------------------------- 7 Revealed
$s=NewSlide 'Two trading sessions of evidence. These are execution facts, not performance results.' 'What paper trading revealed that the backtest could not' 7
$rows=@(
 @('Item','Backtest assumption','IBKR Paper observation'),
 @('CB spread cost','$2 per contract per side; slippage not charged','Bid 134.750 / ask 137.200: 2.45 cents, about $490 per CB contract (2.45 {x} $200)'),
 @('Commission','$2 per contract per side','$2.96 per CSC contract'),
 @('Two-leg fills','Both legs fill together at the next paired close','CSC filled at 13:38{--}13:40; CB did not fill. D1 carries a one-leg position'),
 @('Liquidity','No volume limit in V1','CBF7 traded 25 contracts on 2026-11-24'),
 @('Requote rule','Not modelled','First-session requote was too hasty (CB rested about 20 min). Amended before the next session')
)
[void](Table $s $rows @(170,300,402) 44 122 300 13)
[void](Txt $s 'The forward test now reports fills against the reference close, the quoted spread and the actual commission.' 44 440 872 30 14 $navy $true)
Footer $s ($D1+' Sources: diagnostic_d1_preregistration.md; roll_v2_results.md ($2/contract/side).')

# ---------------------------------------------------------------- 8 Next steps
$s=NewSlide 'Main version: no signal so far (run 2026-11-25: z {-}2.54, Johansen fails, no new crossover).' 'Next steps' 8
$rows=@(
 @('When','Step'),
 @('Mon 2026-11-30','CB fill or flatten per Amendment 1: if the requoted CB order is unfilled at that session''s close, cancel it and buy back 2 CSCF7 at mid (D1 flat). Shadow window starts (to 2027-02-26, untraded).'),
 @('About Wed 2026-12-02','D1 reaches its 40-day time exit (shadow entry 2026-10-23).'),
 @('Every trading day','Run main, shadow and D1 signals; export from IBKR Paper; reconcile.'),
 @('Next two weeks','Place orders with the paper trader script (paper-only). Protected live-path changes still await Pu''s approval.'),
 @('2026-12-11','Interim shadow read: counts only, no decision.'),
 @('PDF report','[TBD-Pu]')
)
[void](Table $s $rows @(170,702) 44 122 330 13)
Footer $s ($D1+' Sources: diagnostic_d1_preregistration.md; audit_and_candidate.md section 4.')

# ---------------------------------------------------------------- save, render, QA
$pres.SaveAs($final,24)
$pres.SaveAs($pdfPath,32)
foreach($slide in $pres.Slides) {
 $slide.Export((Join-Path $PreviewDir ('slide-'+$slide.SlideIndex+'.png')),'PNG',1920,1080)
 if($slide.NotesPage.Shapes.Placeholders.Count -ge 2 -and $slide.NotesPage.Shapes.Placeholders.Item(2).TextFrame.HasText -eq -1){ throw ('Slide '+$slide.SlideIndex+' has speaker notes') }
 foreach($shape in $slide.Shapes) {
  if($shape.HasTextFrame -eq -1 -and $shape.TextFrame.HasText -eq -1) {
   $script:qa.Add([pscustomobject]@{Slide=$slide.SlideIndex;Shape=$shape.Name;Height=$shape.Height-$shape.TextFrame.MarginTop-$shape.TextFrame.MarginBottom;TextHeight=$shape.TextFrame2.TextRange.BoundHeight;Text=$shape.TextFrame.TextRange.Text})
  }
  if($shape.HasTable -eq -1) {
   # A table grows rows to fit text; make sure it still ends above the footer.
   $script:qa.Add([pscustomobject]@{Slide=$slide.SlideIndex;Shape='TableBottom';Height=482;TextHeight=$shape.Top+$shape.Height;Text='table bottom vs footer'})
   for($r=1;$r -le $shape.Table.Rows.Count;$r++){ for($c=1;$c -le $shape.Table.Columns.Count;$c++){
    $cs=$shape.Table.Cell($r,$c).Shape
    $script:qa.Add([pscustomobject]@{Slide=$slide.SlideIndex;Shape=('Table '+$r+','+$c);Height=$cs.Height-7;TextHeight=$cs.TextFrame2.TextRange.BoundHeight;Text=$cs.TextFrame.TextRange.Text})
   }}
  }
  if($shape.Left -lt 0 -or $shape.Top -lt 0 -or ($shape.Left+$shape.Width) -gt 961 -or ($shape.Top+$shape.Height) -gt 541) {
   $script:qa.Add([pscustomobject]@{Slide=$slide.SlideIndex;Shape=('OffSlide '+$shape.Name);Height=0;TextHeight=999;Text='shape outside slide'})
  }
 }
}
$script:qa | ConvertTo-Json -Depth 4 | Set-Content -Encoding UTF8 -LiteralPath (Join-Path $PreviewDir 'text_bounds.json')
$overflow=@($script:qa | Where-Object { $_.TextHeight -gt $_.Height+1 })
$tbd=@($script:qa | Where-Object { $_.Shape -notlike 'TableBottom*' -and $_.Text -like '*[[]TBD*' })
Write-Output ('Slides: '+$pres.Slides.Count)
Write-Output ('Text overflow candidates: '+$overflow.Count)
$overflow | Select-Object Slide,Shape,Height,TextHeight,Text | Format-List
Write-Output ('Shapes/cells containing [TBD]: '+$tbd.Count)
$tbd | ForEach-Object { 'slide '+$_.Slide+' '+$_.Shape }
$pres.Close()
if($app.Presentations.Count -eq 0){ $app.Quit() }
[void][Runtime.InteropServices.Marshal]::ReleaseComObject($pres)
[void][Runtime.InteropServices.Marshal]::ReleaseComObject($app)
[GC]::Collect(); [GC]::WaitForPendingFinalizers()
Get-Item -LiteralPath $final,$pdfPath | Select-Object FullName,Length
if($overflow.Count -gt 0){ exit 1 }
