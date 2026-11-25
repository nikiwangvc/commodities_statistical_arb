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

$TOTAL=9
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
$s=NewSlide 'Course project status for the instructor and sponsor' 'Commodity pair forward test on IBKR Paper' 1
[void](Txt $s 'Pair: CB (CME butter) / CSC (CME cash-settled cheese). Broker: IBKR Paper account (simulated fills, no real money).' 44 140 872 40 17 $ink $false)
$st=Txt $s 'Status: running' 44 196 872 40 30 $navy $true
[void](Txt $s 'Daily signal and tickets run from run date 2026-11-25. First IBKR Paper orders, fills and reconciliation: [TBD].' 44 242 872 44 17 $ink $false)
$rows=@(
 @('What this deck shows','What it does not show'),
 @('The paper-trading pipeline running end to end: data {->} signal {->} ticket {->} IBKR Paper order {->} fills {->} reconciliation.','Any strategy edge. The reviewed backtests lose money on every variant, with one CB/CSC trade each.'),
 @('Offline validation results and the first IBKR Paper evidence.','Performance of D1. D1 is a diagnostic version used to exercise the pipeline.')
)
[void](Table $s $rows @(436,436) 44 300 150 13)
Footer $s $D1

# ---------------------------------------------------------------- 2 Why CB/CSC
$s=NewSlide 'Selected by the 2026-11-25 readiness audit, against CSC/ZO. The test is about plumbing, not edge.' 'What we are testing, and why CB/CSC' 2
$rows=@(
 @('Audit criterion','CB / CSC','CSC / ZO (alternative)'),
 @('Stable hedge ratio','Traded fit beta 0.6468; {+/-}10-bar windows give 0.629{--}1.046; Johansen passes 20 of 21','Beta ranges 0.738{--}50.7; one trade at beta 18.32 was effectively an outright ZO short'),
 @('Same CME session','Both CME dairy; 0 dates only in CB, 10 only in CSC; combo stays on one exchange','CME vs CBOT; cross-exchange routing'),
 @('Economic link','Milk-component products priced off the same dairy complex','Cheese vs oats: weak, at most through feed cost')
)
$rows[1][1]=$rows[1][1].Replace('{+/-}',[string][char]0x00B1)
[void](Table $s $rows @(170,370,332) 44 126 190 12.5)
[void](Txt $s 'Backtest baseline (roll-v2, reviewed)' 44 334 872 22 16 $navy $true)
[void](Txt $s ('All six runs (2 pairs {x} 3 roll variants) lose money on both accounting bases. CB/CSC has one completed spread trade per variant, ' +
 'e.g. V1 control {-}3.29% on synthetic-index fills and {-}2.60% on actual dated contracts (rounded). ' +
 'Main rules give 0.42 CB/CSC entries per year, so a natural main signal in two weeks has a {~}1.6% chance.') 44 360 872 74 14 $ink $false)
[void](Txt $s 'Few trades do not establish edge; the forward test checks that signals, orders, fills and accounting agree.' 44 440 872 22 14 $gray $true)
Footer $s 'Sources: doc/paper/audit_and_candidate.md section 1 and section 5; doc/replication/roll_v2_results.md (raw comparison table; evaluation 2023-11-20..2026-04-10; $10m account per pair; $2/contract/side).'

# ---------------------------------------------------------------- 3 Pipeline
$s=NewSlide 'Signal on source close D, ticket on run date D+1, order near the next paired close. No code connects to the broker.' 'Pipeline: from dated contracts to reconciliation' 3
$bw=134; $gap=13.6; $by=150; $bh=108
$steps=@(
 @('Databento dated contracts','Top-up + ingest scripts; Pu enters the API key',$false),
 @('Daily signal','daily_signal.py: main, shadow and D1 logs',$true),
 @('Ticket','order_ticket.csv: dated contract, side, qty, reference close',$true),
 @('IBKR Paper order','Pu enters it in TWS; Order Ref = ticket_id',$false),
 @('Fills','Pu exports Flex / TWS; ibkr_mapping.py maps them',$false),
 @('Reconciliation','reconcile_ibkr.py: positions, P&L, equity, deviations',$true)
)
for($i=0;$i -lt $steps.Count;$i++){
 $x=44+$i*($bw+$gap)
 [void](Box $s $steps[$i][0] $steps[$i][1] $x $by $bw $bh $steps[$i][2])
 if($i -lt $steps.Count-1){ Arrow $s ($x+$bw+1) ($by+$bh/2) ($x+$bw+$gap-1) }
}
$lg=$s.Shapes.AddShape(5,44,282,22,14); $lg.Fill.ForeColor.RGB=$autoFill; $lg.Line.ForeColor.RGB=$autoLine
[void](Txt $s 'Automated: scripted and tested offline (run by hand once a day)' 72 282 380 16 12 $ink $false)
$lg=$s.Shapes.AddShape(5,470,282,22,14); $lg.Fill.ForeColor.RGB=$manFill; $lg.Line.ForeColor.RGB=$manLine; $lg.Line.DashStyle=4
[void](Txt $s 'Manual: done by Pu (key entry, order entry, exports)' 498 282 418 16 12 $ink $false)
$rows=@(
 @('Book','Traded in IBKR Paper?','Purpose'),
 @('Main (V1 rules, Johansen gate on)','Yes, when it signals','The strategy under test; rarely signals'),
 @('Shadow (Johansen gate off)','No; hypothetical fills','Pre-registered window 2026-11-30..2027-02-26'),
 @('D1 (diagnostic version)','Yes','Exercises the full order and fill path while main is silent')
)
[void](Table $s $rows @(290,240,342) 44 318 150 12.5)
Footer $s ($D1+' Sources: doc/paper/ibkr_runbook.md, daily_signal_validation.md, diagnostic_d1_preregistration.md.')

# ---------------------------------------------------------------- 4 Fixes
$s=NewSlide 'Check matrix from the readiness audit: what the manual paper path already does vs the protected automated live path.' 'Fixes carried into the paper path, and what is pending' 4
$rows=@(
 @('Backtest finding','Manual paper path today','Automated live path (protected code)'),
 @('Two-leg alignment','Carried: equal source dates only','Close definition unverified (IB last trade vs Databento close)'),
 @('Signal {->} order timing','Carried: ticket D+1, order near next paired close','Pending #8: live fills intraday D+1 via TWAP'),
 @('Dated contract, raw-price sizing','Carried: ticket names the dated contract; 1{--}2 CB, 1{--}8 CSC','Critical, pending #1, #2: no expiry; size scales with adj. factor'),
 @('Multipliers 200 / 20000','Carried in the paper config','Pending #7: no CB/CSC entry in live config'),
 @('Position on fill, not on submit','Carried: ledger updates only from executions','Critical, pending #3: position = intent'),
 @('Partial / reject / one-leg fills','Carried: flagged by reconciliation','Pending #5: a naked leg is not detected'),
 @('Rolls and intraday stop','Carried: roll the actual held quantities','Critical, pending #4, #6: raw vs adjusted stop z'),
 @('Commission and slippage','Broker commission from Flex; 1 tick/side for shadow','Pending #3: no fill or commission handling')
)
[void](Table $s $rows @(220,320,332) 44 122 300 11.5)
[void](Txt $s 'The 8 protected live-path changes (audit section 3) are NOT implemented and await Pu''s approval. Until then the paper test stays manual.' 44 438 872 40 14 $navy $true)
Footer $s 'Source: doc/paper/audit_and_candidate.md section 2 (check matrix) and section 3 (change list, items #1{--}#8). Live path = src/runners/future, src/strategies/live/future, src/brokers/ib.'

# ---------------------------------------------------------------- 5 Validation
$s=NewSlide 'Offline checks use historical replay and synthetic IBKR exports; the last data row is the live 2026-11-25 top-up. No live IBKR fills were used.' 'Validation before the first order' 5
$rows=@(
 @('Check','Result'),
 @('Daily signal replay','1,188/1,188 paired strategy actions matched (CBCSC 592/592, CSCZO 596/596), including all 6 actionable signal dates and directions. z and beta 1,188/1,188 within 1e-9 relative on archived control levels.'),
 @('Ticket keys vs roll-v2','11/18 causal ticket keys matched; the 7 differences come from 4 documented execution-close roll dates. Strict replay exits 1 by design.'),
 @('Reconciliation','6/6 fixture cases pass: exact match, partial fill, rejected orders, one-leg fill, $330 price slippage, TEST- round trip ({-}$9 broker equity, $0 strategy equity). $9,739,954 three-way equity match within $0.01.'),
 @('Top-up seam','Holdout restored 359 rows (CB 133, CSC 173, ZO 53) to the 86,060-row archive; eligible bars unchanged and all 6 continuous series byte-identical.'),
 @('Live top-up (2026-11-25)','Databento 2026-04-10 to 2026-11-24 (end-exclusive 2026-11-25). 2026-04-10 overlap rows all matched (CB 13, CSC 12, ZO 3). Appended CB 1686, CSC 1932, ZO 459; 90,137 combined eligible rows. Continuous series rebuilt with 200-bar warm-up. Quoted cost {~}$0.05 for 6 requests; actual charge unverified.'),
 @('Tests','16 passed (8 daily signal + 2 top-up + 6 reconciliation).')
)
[void](Table $s $rows @(170,702) 44 122 350 11.5)
Footer $s 'Sources: doc/paper/daily_signal_validation.md, reconciliation_validation.md, databento_topup.md, deliverables_20261125.md section 2. Command: python -m pytest -v tests/paper.'

# ---------------------------------------------------------------- 6 Live status
$s=NewSlide 'One row per run date. z uses source close D{-}1. Main is traded when it signals; shadow is logged only; D1 is traded.' 'Live status: daily signal log' 6
$rows=@(
 @('Run date','z','Main action (block reason)','Shadow state','D1 tickets / orders / fills'),
 @('2026-11-25','{-}2.541648','none (no_crossover; Johansen fails)','holding +1 CBF7 / {-}2 CSCF7','Tickets: DIAG-20261125-CBCSC-A-CBF7 BUY 1 LMT 135.0; DIAG-20261125-CBCSC-B-CSCF7 SELL 2 LMT 1.558. Orders: [TBD]. Fills: [TBD].'),
 @('[TBD]','[TBD]','[TBD]','[TBD]','[TBD]'),
 @('[TBD]','[TBD]','[TBD]','[TBD]','[TBD]'),
 @('[TBD]','[TBD]','[TBD]','[TBD]','[TBD]')
)
[void](Table $s $rows @(86,86,190,150,360) 44 126 270 12)
[void](Txt $s 'Run 2026-11-25 decided on source close 2026-11-24 (beta 2.227659). D1 entered the existing shadow position late, at the current market, by limit order at the last Databento close.' 44 410 872 40 13 $ink $false)
Footer $s ($D1+' Source: diagnostic_d1_preregistration.md; signal_log.csv / order_ticket.csv.')

# ---------------------------------------------------------------- 7 IBKR evidence
$s=NewSlide 'Checks from the IBKR runbook. Account identifiers are not shown.' 'IBKR Paper evidence' 7
$rows=@(
 @('Check','Expected','Observed'),
 @('Paper mode','Paper Trading title bar; paper account prefix; separate paper login','[TBD]'),
 @('CB contract spec','Multiplier 20000 with price shown in cents (price magnifier), i.e. $200 per 1 cent/lb quoted','[TBD]'),
 @('CSC contract spec','Multiplier 20000, quoted in USD/lb; tick 0.001 = $20','[TBD]'),
 @('TEST round trip','1 lot open and close, Order Ref TEST-; USD commission; back to flat; zero strategy-equity impact','[TBD]'),
 @('First reconciliation','reconcile_ibkr.py on the first D1 fill day: positions, P&L, equity and deviations','[TBD]')
)
[void](Table $s $rows @(170,402,300) 44 126 300 13)
Footer $s ('Source: doc/paper/ibkr_runbook.md sections 1{--}3 and 6. '+$D1)

# ---------------------------------------------------------------- 8 Execution reality
$s=NewSlide 'CB is thin. Quoted spreads and volume are far from the backtest cost assumption.' 'Execution reality' 8
$rows=@(
 @('Item','Observed / assumed','In USD per CB contract'),
 @('CB Jan''27 (CBF7) indicative after-hours quote','Bid 134.750 / ask 137.200 cents/lb (2.45 cents wide)','{~}$490 (2.45 {x} $200)'),
 @('CBF7 Databento, 2026-11-24','Close 135.0; volume 25 contracts','{--}'),
 @('Backtest commission','$2 per contract per side; slippage not charged','$2 per side'),
 @('Pre-registered shadow slippage','1 tick per side (CB 0.025)','$5 per side')
)
[void](Table $s $rows @(250,380,242) 44 126 200 14)
[void](Txt $s 'What this means' 44 344 872 22 16 $navy $true)
[void](Txt $s ('One CB spread width (indicative after-hours quote) is about 245 times the $2 per side assumed in the backtest. 25 contracts traded is below the evaluation-window median of 38.5. ' +
 'Paper fills in a thin market may be optimistic, so the forward test reports fills against the reference close, the quoted spread and the actual commission.') 44 370 872 72 14 $ink $false)
Footer $s 'Quote: CB Jan''27 @CME, IBKR TWS Paper order-entry screen, about 15:30 ET 2026-11-25, after the CME dairy session close (indicative after-hours quote). Close and volume: Databento bars; doc/paper/audit_and_candidate.md section 1 (median 38.5) and section 2 (A07 costs); roll_v2_results.md ($2/contract/side).'

# ---------------------------------------------------------------- 9 Next two weeks
$s=NewSlide 'Plan to 2026-12-11. No performance claims at the interim read.' 'Next two weeks' 9
$rows=@(
 @('Item','Plan'),
 @('Daily run','Top-up data, run main / shadow / D1 signals, place tickets in IBKR Paper, export fills, reconcile.'),
 @('Shadow window','Starts on run date 2026-11-30 (to 2027-02-26, untraded). Interim count-only read 2026-12-11; no decision then.'),
 @('D1 (diagnostic version)','Johansen gate relaxed, late entry, pre-registered 2026-11-25 15:40 ET. Descriptive only: fills, slippage, fees, reconciliation deviations.'),
 @('Approval needed','Pu''s decision on the 8 protected live-path changes before any automation. Until then: manual orders.'),
 @('PDF report','Written status report with the reconciliation results: [TBD date].')
)
[void](Table $s $rows @(200,672) 44 126 290 14)
Footer $s 'Sources: doc/paper/audit_and_candidate.md section 4 (shadow pre-registration); diagnostic_d1_preregistration.md.'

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
