# Build Pu's 6-slide IBKR Paper scripts & next-week plan deck through PowerPoint COM.
# No installs, no broker connection. Reuses the helpers and visual style of build_deck.ps1.
# Usage (Windows PowerShell 5.1, from the repo root):
#   powershell -NoProfile -ExecutionPolicy Bypass -File doc/paper/deck/build_deck_v2.ps1
# Text tokens (kept ASCII in this file): {<=} leq, {->} arrow, {-} minus sign, {~} approx, {--} en dash, {x} times.
param(
 [string]$OutDir='C:\Users\25408\Downloads\paper_trading_update_20261127',
 [string]$PreviewDir='C:\Users\25408\AppData\Local\Temp\claude\584a030541954812\16c9f7a4-5aeb-4f04-b243-094edd02d0b4\scratchpad\deck_preview_v3'
)
$ErrorActionPreference='Stop'
New-Item -ItemType Directory -Path $OutDir -Force | Out-Null
New-Item -ItemType Directory -Path $PreviewDir -Force | Out-Null
$final=Join-Path $OutDir 'paper_trading_scripts_and_plan.pptx'
$pdfPath=Join-Path $OutDir 'paper_trading_scripts_and_plan.pdf'
foreach($p in @($final,$pdfPath)){ if(Test-Path -LiteralPath $p){ Remove-Item -LiteralPath $p -Force } }

$TOTAL=6
$DATE='27 November 2026'
$D1='D1 = diagnostic version (Johansen gate relaxed, late entry, pre-registered 2026-11-25). Not the main strategy; its P&L is not evidence of edge.'

function Fx([string]$t) {
 return $t.Replace('{<=}',[string][char]0x2264).Replace('{->}',[string][char]0x2192).Replace('{--}',[string][char]0x2013).Replace('{-}',[string][char]0x2212).Replace('{~}',[string][char]0x2248).Replace('{x}',[string][char]0x00D7)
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
 $tr=$sh.TextFrame.TextRange; $tr.Text=(Fx $text); $tr.Font.Name='Calibri'; $tr.Font.Size=$size; $tr.Font.Color.RGB=$color; $tr.Font.Bold=$(if($bold){-1}else{0})
 $tr.ParagraphFormat.SpaceAfter=5
 MarkTbd $tr
 $sh.TextFrame2.AutoSize=0
 $sh.Width=[single]$w; $sh.Height=[single]$h
 return $sh
}
function NewSlide([string]$section,[string]$title,[int]$number) {
 $s=$pres.Slides.Add($pres.Slides.Count+1,12)
 $s.FollowMasterBackground=0; $s.Background.Fill.Solid(); $s.Background.Fill.ForeColor.RGB=$paper
 $t=Txt $s $title 44 28 872 46 28 $navy $false
 $t.TextFrame.TextRange.Font.Name='Georgia'
 if($section){ [void](Txt $s $section 44 78 872 30 14 $gray $false) }
 [void](Txt $s ('CB/CSC IBKR Paper forward test     '+$DATE+'     '+$number+' / '+$TOTAL) 520 516 396 14 9 $gray $false)
 $s.Shapes.Item($s.Shapes.Count).TextFrame.TextRange.ParagraphFormat.Alignment=3
 return $s
}
function Footer($s,[string]$text) { [void](Txt $s $text 44 484 872 28 8.5 $gray $false) }
function Table($s,$rows,$widths,[double]$x,[double]$y,[double]$h,[double]$size=14,[double]$headerH=0) {
 $n=$rows.Count; $cols=$widths.Count; $total=($widths | Measure-Object -Sum).Sum
 $sh=$s.Shapes.AddTable($n,$cols,[single]$x,[single]$y,[single]$total,[single]$h); $t=$sh.Table
 for($c=1;$c -le $cols;$c++){ $t.Columns.Item($c).Width=[single]$widths[$c-1] }
 $hh=if($headerH -gt 0){ $headerH }else{ $h/$n }
 $rh=if($n -gt 1){ ($h-$hh)/($n-1) }else{ $h }
 for($r=1;$r -le $n;$r++){
  $t.Rows.Item($r).Height=[single]$(if($r -eq 1){$hh}else{$rh})
  for($c=1;$c -le $cols;$c++){
   $cell=$t.Cell($r,$c); $cs=$cell.Shape
   $cs.TextFrame.MarginLeft=8; $cs.TextFrame.MarginRight=6; $cs.TextFrame.MarginTop=5; $cs.TextFrame.MarginBottom=4; $cs.TextFrame.VerticalAnchor=3
   $tr=$cs.TextFrame.TextRange; $tr.Text=(Fx ([string]$rows[$r-1][$c-1])); $tr.Font.Name='Calibri'; $tr.Font.Size=$size; $tr.Font.Color.RGB=$ink; $tr.Font.Bold=0; $tr.ParagraphFormat.SpaceAfter=0
   $cs.Fill.Solid(); $cs.Fill.ForeColor.RGB=$(if($r -eq 1){$head}else{$paper})
   if($r -eq 1){ $tr.Font.Bold=-1; $tr.Font.Color.RGB=$navy }
   elseif($c -eq 1){ $tr.Font.Bold=-1; $tr.Font.Color.RGB=$navy }
   MarkTbd $tr
   foreach($border in 1..4){ $cell.Borders.Item($border).ForeColor.RGB=$line; $cell.Borders.Item($border).Weight=0.6 }
  }
 }
 return $sh
}
function Box($s,[string]$title,[string]$sub,[double]$x,[double]$y,[double]$w,[double]$h,[bool]$auto) {
 $sh=$s.Shapes.AddShape(5,[single]$x,[single]$y,[single]$w,[single]$h)
 $sh.Name='Box_'+$s.Shapes.Count
 $sh.Fill.Solid(); $sh.Fill.ForeColor.RGB=$(if($auto){$autoFill}else{$manFill})
 $sh.Line.ForeColor.RGB=$(if($auto){$autoLine}else{$manLine}); $sh.Line.Weight=1.35
 if(-not $auto){ $sh.Line.DashStyle=4 }
 $tf=$sh.TextFrame; $tf.MarginLeft=8; $tf.MarginRight=8; $tf.MarginTop=34; $tf.MarginBottom=10; $tf.WordWrap=-1; $tf.AutoSize=0; $tf.VerticalAnchor=1
 $tr=$tf.TextRange; $tr.Text=(Fx ($title+"`r"+$sub)); $tr.Font.Name='Calibri'; $tr.Font.Size=14.5; $tr.Font.Color.RGB=$ink; $tr.Font.Bold=0
 $tr.ParagraphFormat.Alignment=2; $tr.ParagraphFormat.SpaceAfter=8
 $p1=$tr.Paragraphs(1); $p1.Font.Bold=-1; $p1.Font.Size=17; $p1.Font.Color.RGB=$navy
 return $sh
}
function Arrow($s,[double]$x1,[double]$y,[double]$x2) {
 $ln=$s.Shapes.AddLine([single]$x1,[single]$y,[single]$x2,[single]$y)
 $ln.Line.ForeColor.RGB=$gray; $ln.Line.Weight=1.75; $ln.Line.EndArrowheadStyle=2
}
function Bullets($s,[string[]]$items,[double]$y=124,[double]$h=340,[double]$size=19,[double]$space=14,[bool]$boldPrefix=$true) {
 $sh=Txt $s ([string]::Join("`r",$items)) 44 $y 872 $h $size $ink $false
 $tr=$sh.TextFrame.TextRange
 $tr.ParagraphFormat.Bullet.Visible=-1; $tr.ParagraphFormat.Bullet.Character=8226
 $tr.ParagraphFormat.SpaceAfter=$space
 $sh.TextFrame.Ruler.Levels(1).FirstMargin=0; $sh.TextFrame.Ruler.Levels(1).LeftMargin=22
 if($boldPrefix) {
  $pCount=$tr.Paragraphs().Count
  for($i=1;$i -le $pCount;$i++){
   $p=$tr.Paragraphs($i); $pt=$p.Text; $idx=$pt.IndexOf(':')
   if($idx -gt 0 -and $idx -lt 32){
    $pref=$p.Characters(1,$idx+1); $pref.Font.Bold=-1; $pref.Font.Color.RGB=$navy
   }
  }
 }
 MarkTbd $tr
 return $sh
}
function Mono($s,[string[]]$lines,[double]$x,[double]$y,[double]$w,[double]$h,[double]$size=13) {
 $bg=$s.Shapes.AddShape(1,[single]$x,[single]$y,[single]$w,[single]$h)
 $bg.Fill.Solid(); $bg.Fill.ForeColor.RGB=$light; $bg.Line.ForeColor.RGB=$line
 $sh=Txt $s ([string]::Join("`r",$lines)) ($x+12) ($y+10) ($w-24) ($h-20) $size $ink $false
 $sh.TextFrame.TextRange.Font.Name='Consolas'; $sh.TextFrame.TextRange.ParagraphFormat.SpaceAfter=1
 return $sh
}
function Callout($s,[string]$text,[double]$x,[double]$y,[double]$w,[double]$h,[double]$size=16,[bool]$warm=$false) {
 $bg=$s.Shapes.AddShape(5,[single]$x,[single]$y,[single]$w,[single]$h)
 $bg.Name='Callout_'+$s.Shapes.Count
 $bg.Fill.Solid(); $bg.Fill.ForeColor.RGB=$(if($warm){$manFill}else{$head})
 $bg.Line.ForeColor.RGB=$(if($warm){$manLine}else{$navy}); $bg.Line.Weight=1.1
 $tf=$bg.TextFrame; $tf.MarginLeft=14; $tf.MarginRight=14; $tf.MarginTop=6; $tf.MarginBottom=6; $tf.WordWrap=-1; $tf.AutoSize=0; $tf.VerticalAnchor=3
 $tr=$tf.TextRange; $tr.Text=(Fx $text); $tr.Font.Name='Calibri'; $tr.Font.Size=$size; $tr.Font.Color.RGB=$navy; $tr.Font.Bold=-1
 $tr.ParagraphFormat.Alignment=1; $tr.ParagraphFormat.SpaceAfter=0
 return $bg
}
$imgDir=Join-Path $PSScriptRoot 'img'
function Pic($s,[string]$file,[double]$x,[double]$y,[double]$w,[double]$h) {
 $p=Join-Path $imgDir $file
 if(-not (Test-Path -LiteralPath $p)){ throw ('Missing masked image '+$p+' (untracked; see README)') }
 $pic=$s.Shapes.AddPicture($p,0,-1,[single]$x,[single]$y,[single]$w,[single]$h)
 $pic.Line.Visible=-1; $pic.Line.ForeColor.RGB=$line; $pic.Line.Weight=0.75
 return $pic
}

# ---------------------------------------------------------------- 1 Title
$s=$pres.Slides.Add($pres.Slides.Count+1,12)
$s.FollowMasterBackground=0; $s.Background.Fill.Solid(); $s.Background.Fill.ForeColor.RGB=$paper
$bar=$s.Shapes.AddShape(1,[single]44,[single]154,[single]72,[single]4)
$bar.Fill.Solid(); $bar.Fill.ForeColor.RGB=$navy; $bar.Line.Visible=0
$t=Txt $s 'CB/CSC pair trading on IBKR Paper: scripts and next week' 44 176 872 106 36 $navy $false
$t.TextFrame.TextRange.Font.Name='Georgia'
[void](Txt $s 'The program computes, IBKR fills, reconciliation checks that both agree.' 44 298 872 56 22 $ink $false)
[void](Txt $s ('CB/CSC IBKR Paper forward test   {--}   '+$DATE) 44 404 872 28 14 $gray $false)
[void](Txt $s ('CB/CSC IBKR Paper forward test     '+$DATE+'     1 / '+$TOTAL) 520 516 396 14 9 $gray $false)
$s.Shapes.Item($s.Shapes.Count).TextFrame.TextRange.ParagraphFormat.Alignment=3

# ---------------------------------------------------------------- 2 The daily loop
$s=NewSlide 'Five-step workflow connecting market data, daily signals, order safety, and broker reconciliation' 'The daily loop' 2
$by=132; $bh=210; $gap=14
$steps=@(
 @('(1) Data','Databento top-up of the previous day''s closes.',142,$true),
 @('(2) Signal','run_daily.ps1 / daily_signal.py: computes z, decides trade or no trade, and logs the reason.',196,$true),
 @('(3) Ticket','order_ticket.csv (contract, side, qty, limit).',142,$true),
 @('(4) Order','ib_paper_trader.py preview, then place (Pu confirms by typing "yes") {->} IBKR Paper.',186,$false),
 @('(5) Check','Export + reconcile_ibkr.py (fills, positions, NAV vs our book).',150,$true)
)
$x=44
for($i=0;$i -lt $steps.Count;$i++){
 $w=$steps[$i][2]
 [void](Box $s $steps[$i][0] $steps[$i][1] $x $by $w $bh $steps[$i][3])
 if($i -lt $steps.Count-1){ Arrow $s ($x+$w+1) ($by+$bh/2) ($x+$w+$gap-1) }
 $x+=$w+$gap
}
[void](Txt $s 'Blue: local Python / PowerShell scripts. Orange: broker order submission to IBKR Paper.' 44 352 872 22 13 $gray $false)
[void](Callout $s 'Once per trading day, using the previous day''s close.' 44 388 872 48 19 $false)
Footer $s 'Sources: doc/paper/databento_topup.md, daily_signal_validation.md, ib_paper_trader.md, ibkr_runbook.md.'

# ---------------------------------------------------------------- 3 Script by script
$s=NewSlide 'Each script has one clear responsibility, explicit inputs/outputs, and fail-closed checks' 'Script by script' 3
$rows3=@(
 @('Script','Input','Output','Key checks'),
 @(("databento_topup.py +`r"+'ingest_topup.py'),'Databento API key (hidden prompt); GLBX.MDP3 plan; prior archive','Quote JSON; dated bars (.csv.gz); manifest.json; build_report.json','--quote before --execute; $2.00 cap; SHA256 & Apr 10 overlap; CME weekday gaps; no overwrite'),
 @(("run_daily.ps1 /`r"+'daily_signal.py'),'Dated bars + --new-bars; configs; positions_input.csv; pending_orders.csv','Per-book signal_log.csv & order_ticket.csv; run_summary.md','Paired dates; positions_mismatch blocks tickets; 1{--}8 CSC lot cap; main priority flattens D1'),
 @(("ib_paper_trader.py`r(preview / place / requote /`r"+'cancel / export)'),'order_ticket.csv; positions_input.csv; optional manual_map; TWS Paper','Preview table; TWS orders (Order Ref); ibkr_paper.jsonl; ibkr/ CSVs','Contract, multiplier, quote-unit & tick check; broker pos check; one -R1 requote'),
 @('reconcile_ibkr.py','Mapped IBKR CSVs; signals; tickets; marks.csv; context.json; replay','reconciliation_report.md; diff, exposure & order CSVs','Fills, positions & NAV match within $0.01; flags partial/one-leg fills & fee diffs; isolates TEST-')
)
$t3=Table $s $rows3 @(198,212,212,250) 44 114 290 12.5 32
$c3=Callout $s 'Safety locks: paper ports only (7497/4002), DU paper account required, typed ''yes'', no duplicate orders, shadow and TEST orders refused.' 44 422 872 46 14.5 $true
$script:qa.Add([pscustomobject]@{Slide=3;Shape='Table3VsCallout';Height=($c3.Top-8);TextHeight=($t3.Top+$t3.Height);Text='table bottom vs safety callout'})
Footer $s 'Sources: doc/paper/databento_topup.md, daily_signal_validation.md, ib_paper_trader.md, ibkr_runbook.md.'

# ---------------------------------------------------------------- 4 Real example 2026-11-25
$s=NewSlide 'Trimmed daily script output alongside masked IBKR Paper mobile orders and trades' 'Real example: 2026-11-25' 4
[void](Txt $s 'run_summary.md (trimmed)' 44 114 382 22 16 $navy $true)
[void](Mono $s @(
 '## main',
 'z -2.54 (from 2026-11-24 close)',
 'Action: none (reason: no_crossover)',
 'Positions: flat | Tickets: 0',
 '',
 '## shadow (not traded)',
 'Action: hold | Positions: CBF7 1, CSCF7 -2',
 'Tickets: 0 (hypothetical book)',
 '',
 '## diag_d1 (D1 diagnostic)',
 'Action: initial_sync | Tickets: 2',
 ' BUY  1 CBF7  LMT @ 135.0',
 ' SELL 2 CSCF7 LMT @ 1.558'
) 44 140 382 248 12.5)
[void](Txt $s 'IBKR Paper mobile screenshots (account ID removed)' 442 114 474 22 16 $navy $true)
$ih=152; $iy=140
$w1=[math]::Round($ih*921/570); $w2=[math]::Round($ih*921/670)
[void](Pic $s '10_crop.jpg' 442 $iy $w1 $ih)
[void](Pic $s '14_crop.jpg' (442+$w1+16) $iy $w2 $ih)
$cy=$iy+$ih+8
[void](Txt $s ("Mobile Orders:`rCSC sell 2 & CB buy 1 (GTC)") 442 $cy $w1 40 13 $gray $false)
[void](Txt $s ("Mobile Trades:`rCSC 2/2 filled (1.583, 1.582)") (442+$w1+16) $cy $w2 40 13 $gray $false)
[void](Callout $s 'CSC 2/2 filled at 1.583 / 1.582; CB order open at 135.975; the IBKR position matches our book ({-}2 CSCF7).' 44 402 872 60 17.5 $false)
Footer $s ($D1+' Post-close CB requote per Amendment 1; position verified in 2026-11-27 API export (d1_reconciliation_20261125.md).')

# ---------------------------------------------------------------- 5 The strategy in one slide
$s=NewSlide 'CB/CSC cointegration mean-reversion rules and the three paper-test versions' 'The strategy in one slide' 5
[void](Bullets $s @(
 'Pair & sizing: CB/CSC (CME butter vs cheese); raw-price hedge, 1{--}2 CB lots & 1{--}8 CSC lots.',
 'Rules: 200-day estimation, refit every 50 days; enter at |z| > 2 when turning back; exit |z| < 0.5; stop |z| > 4; 40-day time stop.',
 'Filters: Johansen 95% cointegration test and half-life {<=} 15 days.'
) 118 148 18 11 $true)
$rows5=@(
 @('Version','Filters','Traded in Paper?','Role & current status'),
 @('main','Johansen + half-life on','Yes (on signal)','Primary strategy; has priority over D1; no trade yet (~1.6% 2-week entry odds)'),
 @('shadow','Johansen gate off','No (tracked only)','13-week pre-registered benchmark (2026-11-30 to 2027-02-26)'),
 @('D1','Johansen gate off','Yes (diagnostic)','Pre-registered plumbing test; late entry; NOT evidence of edge')
)
[void](Table $s $rows5 @(116,184,166,406) 44 278 184 14.5 34)
Footer $s ($D1+' Backtests lost money across variants; paper test checks plumbing. Sources: audit_and_candidate.md, diagnostic_d1_preregistration.md.')

# ---------------------------------------------------------------- 6 Next week
$s=NewSlide 'Moving to 100% scripted daily runs and completing the first full entry-to-reconciliation loop' 'Next week: Mon 2026-11-30 to Fri 2026-12-04' 6
[void](Bullets $s @(
 'Mon 11-30: the CB order fills, or D1 is flattened per Amendment 1; the shadow window starts; the first fully scripted run.',
 'Every trading day: top-up, run_daily, preview/place via the script (no more mobile orders), export, reconcile, archive.',
 'About Wed 12-02: D1''s 40-day time exit gives the first full entry {->} exit {->} reconciliation.',
 'Fri 12-04: a weekly summary (signals and reasons, orders, fills vs reference price, fees, reconciliation residuals).',
 'Optional: cross-check IBKR daily closes against Databento.'
) 124 336 19.5 16 $true)
Footer $s 'Shadow pre-registered window: 2026-11-30 to 2027-02-26 (tracked offline). Sources: diagnostic_d1_preregistration.md, ibkr_runbook.md, ib_paper_trader.md.'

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
   $script:qa.Add([pscustomobject]@{Slide=$slide.SlideIndex;Shape='TableBottom';Height=482;TextHeight=$shape.Top+$shape.Height;Text='table bottom vs footer'})
   for($r=1;$r -le $shape.Table.Rows.Count;$r++){ for($c=1;$c -le $shape.Table.Columns.Count;$c++){
    $cs=$shape.Table.Cell($r,$c).Shape
    $script:qa.Add([pscustomobject]@{Slide=$slide.SlideIndex;Shape=('Table '+$r+','+$c);Height=$cs.Height-9;TextHeight=$cs.TextFrame2.TextRange.BoundHeight;Text=$cs.TextFrame.TextRange.Text})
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
