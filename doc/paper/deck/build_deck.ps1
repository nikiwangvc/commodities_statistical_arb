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

$TOTAL=5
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

function Bullets($s,[string[]]$items,[double]$y=124,[double]$h=340,[double]$size=21) {
 $sh=Txt $s ([string]::Join("`r",$items)) 44 $y 872 $h $size $ink $false
 $tr=$sh.TextFrame.TextRange
 $tr.ParagraphFormat.Bullet.Visible=-1; $tr.ParagraphFormat.Bullet.Character=8226
 $tr.ParagraphFormat.SpaceAfter=14
 $sh.TextFrame.Ruler.Levels(1).FirstMargin=0; $sh.TextFrame.Ruler.Levels(1).LeftMargin=22
 MarkTbd $tr
 return $sh
}

# ---------------------------------------------------------------- 1 Two weeks
$s=NewSlide 'CB/CSC commodity pair: status update' 'Two weeks: from replication to a paper pipeline' 1
[void](Bullets $s @(
 'Data: Databento dated contracts for 10 commodities, covering 11 of the 14 target pairs.',
 'Replication: CB/CSC {-}3.29% and CSC/ZO {-}3.84% vs the reference +2.1% / +5.6%. The gap is not units, contract P&L, timing (16 settings) or time sync.',
 'Code issues: stale leg B in 100% of native decisions, slippage not charged, P&L taken from equity, roll-induced beta 18.3 vs 6.4, no capacity limit.',
 'Paper pipeline: replay 1,188/1,188 actions, reconciliation tests, a paper-only order and export script, 38 tests passing.'
))
Footer $s 'Returns rounded; evaluation 2023-11-20..2026-04-10. Sources: doc/replication/meeting_20261106_cb_csc_zo.md, roll_v2_results.md; doc/paper/daily_signal_validation.md, reconciliation_validation.md, ib_paper_trader.md.'

# ---------------------------------------------------------------- 2 Live
$s=NewSlide 'D1 diagnostic orders on IBKR Paper, 2026-11-25 (times as shown in IBKR mobile)' 'Paper trading is live' 2
[void](Bullets $s @(
 'CSCF7 SELL 2 filled: 1.583 at 13:38 and 1.582 at 13:40, $2.96 commission each.',
 'CBF7 BUY 1 LMT 135.000 did not fill in about 20 minutes to the close (bid 134.750 / ask 137.200).',
 'Per Amendment 1, CB was requoted at the mid, 135.975 GTC. It is still open; the market reopens Mon 11-30.',
 'API export 2026-11-27: position CSCF7 {-}2, NAV 999,849.31. CB multiplier 20000 with price magnifier 100 confirms cents.'
))
Footer $s ($D1+' Source: doc/paper/diagnostic_d1_preregistration.md (Amendment 1).')

# ---------------------------------------------------------------- 3 Revealed
$s=NewSlide 'Execution facts from the first session, not performance results' 'What paper trading revealed' 3
[void](Bullets $s @(
 'CB spread: 2.45 cents, about $490 per contract, vs the $2 per side assumed in the backtest.',
 'Commission: $2.96 per contract, vs $2 assumed.',
 'One-leg fill risk: CSC filled and CB did not, so D1 is short 2 CSCF7 without its hedge.',
 'The first-session requote rule was too hasty. Amendment 1 fixed it before the next session.'
))
Footer $s ($D1+' Backtest cost: doc/replication/roll_v2_results.md.')

# ---------------------------------------------------------------- 4 Reconciliation
$s=NewSlide 'D1 book vs IBKR Paper, 2026-11-25..2026-11-27' 'Reconciliation result' 4
[void](Bullets $s @(
 'Orders and position: CBF7 BUY 1 still Submitted, 0/1 filled after the same-order requote 135.000 {->} 135.975. The 2026-11-27 IBKR snapshot matches the expected D1 position: 0 CBF7, {-}2 CSCF7.',
 'Fills: CSCF7 SELL 2 filled 1 @ 1.583 and 1 @ 1.582, beating the 1.558 limit by $500 and $480.',
 'Fees: $2.96 per contract-side vs $2.00 modelled, an excess of $1.92 on the two fills.',
 'P&L: at the Nov 25 app last of 1.585, {-}$100.00 gross and {-}$105.92 after commissions. Nov 27 NetLiquidation $999,849.31 is {-}$150.69 vs an assumed $1,000,000 start; the remaining $44.77 is unexplained, most likely settlement vs app-last marking (unverified).'
) 120 352 18)
Footer $s ($D1+' Evidence: fills transcribed from IBKR mobile trade details (the API execution window had expired); position, orders and NAV from the 2026-11-27 API export. Source: doc/paper/d1_reconciliation_20261125.md (f7d7e03).')

# ---------------------------------------------------------------- 5 Next steps
$s=NewSlide 'Main version: no signal so far (2026-11-25: z {-}2.54, Johansen fails, no new crossover)' 'Next steps' 5
[void](Bullets $s @(
 'Mon 11-30: CB fills, or D1 is flattened per Amendment 1. The shadow window starts.',
 'About Wed 12-02: D1 reaches its 40-day time exit (shadow entry 2026-10-23).',
 'Every trading day: run the signals, export from IBKR Paper, reconcile.',
 'Automate order placement with the paper-only trader script.'
))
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
