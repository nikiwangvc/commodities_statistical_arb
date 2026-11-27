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

$TOTAL=4
$DATE='27 November 2026'
$D1='D1 = diagnostic version (Johansen gate relaxed, late entry, pre-registered 2026-11-25 15:40 ET). Not the main strategy; its P&L is not evidence of edge.'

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
 $tr.ParagraphFormat.SpaceAfter=12
 $sh.TextFrame.Ruler.Levels(1).FirstMargin=0; $sh.TextFrame.Ruler.Levels(1).LeftMargin=22
 MarkTbd $tr
 return $sh
}
function Mono($s,[string[]]$lines,[double]$x,[double]$y,[double]$w,[double]$h,[double]$size=14) {
 $bg=$s.Shapes.AddShape(1,[single]$x,[single]$y,[single]$w,[single]$h)
 $bg.Fill.Solid(); $bg.Fill.ForeColor.RGB=$light; $bg.Line.ForeColor.RGB=$line
 $sh=Txt $s ([string]::Join("`r",$lines)) ($x+12) ($y+10) ($w-24) ($h-20) $size $ink $false
 $sh.TextFrame.TextRange.Font.Name='Consolas'; $sh.TextFrame.TextRange.ParagraphFormat.SpaceAfter=1
 return $sh
}
$imgDir=Join-Path $PSScriptRoot 'img'
function Pic($s,[string]$file,[double]$x,[double]$y,[double]$w,[double]$h) {
 $p=Join-Path $imgDir $file
 if(-not (Test-Path -LiteralPath $p)){ throw ('Missing masked image '+$p+' (untracked; see README)') }
 $pic=$s.Shapes.AddPicture($p,0,-1,[single]$x,[single]$y,[single]$w,[single]$h)
 $pic.Line.Visible=-1; $pic.Line.ForeColor.RGB=$line; $pic.Line.Weight=0.75
 return $pic
}

# ---------------------------------------------------------------- 1 What I built
$s=NewSlide 'Two weeks of work: an end-to-end IBKR Paper trading setup for the CB/CSC pair' 'What I built: the IBKR Paper pipeline' 1
$by=136; $bh=170; $gap=12
$steps=@(
 @('Databento data','Dated futures contracts, daily bars',100,$true),
 @('Daily signal','daily_signal.py / run_daily.ps1',118,$true),
 @('Order tickets','Contract, side, qty, limit',100,$true),
 @('ib_paper_trader.py','preview / place / requote / export. Paper-only: ports 7497/4002, DU account check, typed "yes"',176,$true),
 @('IBKR Paper (TWS)','Simulated account',104,$false),
 @('Export','Orders, fills, positions, NAV',100,$true),
 @('reconcile_ibkr.py','Our book vs IBKR',100,$true)
)
$x=44
for($i=0;$i -lt $steps.Count;$i++){
 $w=$steps[$i][2]
 $b=Box $s $steps[$i][0] $steps[$i][1] $x $by $w $bh $steps[$i][3]
 $b.TextFrame.TextRange.Paragraphs(1).Font.Size=13; $b.TextFrame.TextRange.Paragraphs(2).Font.Size=11.5
 if($i -lt $steps.Count-1){ Arrow $s ($x+$w+1) ($by+$bh/2) ($x+$w+$gap-1) }
 $x+=$w+$gap
}
[void](Txt $s 'Blue: our scripts. Orange: IBKR.' 44 318 872 18 12 $gray $false)
[void](Txt $s '40 tests passing; historical replay 1,188/1,188 decisions match the reviewed backtest.' 44 356 872 60 22 $navy $true)
Footer $s 'Sources: doc/paper/ib_paper_trader.md, daily_signal_validation.md; python -m pytest -q tests/paper (40 passed, 2026-11-27).'

# ---------------------------------------------------------------- 2 The scripts
$s=NewSlide 'One daily routine; the output below is the real run of 2026-11-25' 'The scripts' 2
[void](Txt $s 'Daily commands' 44 118 396 22 16 $navy $true)
[void](Mono $s @(
 '$runDate = ''2026-11-25''',
 './scripts/paper/run_daily.ps1 -RunDate $runDate',
 '',
 '& $py -B $trader preview --tickets $tickets',
 '& $py -B $trader place --tickets $tickets --yes',
 '',
 '# After the trading session',
 '& $py -B $trader export --run-dir $runDir'
) 44 144 396 320 13)
[void](Txt $s 'run_summary.md (trimmed)' 456 118 460 22 16 $navy $true)
[void](Mono $s @(
 '## main',
 'z -2.5416476688182708 from 2026-11-24',
 'Action none, block reason no_crossover',
 'Tickets 0',
 '## shadow',
 'Action hold, block reason holding',
 'Positions CBF7 1, CSCF7 -2',
 '## diag_d1',
 'Action initial_sync, block reason none',
 'Tickets 2',
 ' DIAG-20261125-CBCSC-A-CBF7',
 '   BUY 1 CBF7 LMT at reference 135.0',
 ' DIAG-20261125-CBCSC-B-CSCF7',
 '   SELL 2 CSCF7 LMT at reference 1.558'
) 456 144 460 320 13)
Footer $s ('diag_d1 is the D1 book. '+$D1+' Sources: doc/paper/ib_paper_trader.md; data/paper/runs/2026-11-25/run_summary.md.')

# ---------------------------------------------------------------- 3 IBKR running
$s=NewSlide 'Screenshots from IBKR Paper on 2026-11-25 (account identifiers removed)' 'IBKR Paper is running' 3
$ih=151; $iy=128
$w1=[math]::Round($ih*921/570); $w2=[math]::Round($ih*921/670); $w3=840-$w1-$w2
[void](Pic $s '10_crop.jpg' 44 $iy $w1 $ih)
[void](Pic $s '14_crop.jpg' (44+$w1+16) $iy $w2 $ih)
[void](Pic $s '8_crop.png' (44+$w1+$w2+32) $iy $w3 ($w3*365/940))
$cy=$iy+$ih+8
[void](Txt $s 'Mobile Orders: CSC sell 2 and CB buy 1, GTC' 44 $cy $w1 36 12 $gray $false)
[void](Txt $s 'Mobile Trades: the two CSC fills' (44+$w1+16) $cy $w2 36 12 $gray $false)
[void](Txt $s 'Desktop TWS with the Paper Trading banner (CB order entry)' (44+$w1+$w2+32) $cy $w3 36 12 $gray $false)
[void](Txt $s 'First D1 diagnostic orders 2026-11-25: CSC 2/2 filled (1.583, 1.582), CB order open at 135.975; IBKR position matches our book ({-}2 CSCF7).' 44 352 872 64 20 $navy $true)
Footer $s ($D1+' Position from the 2026-11-27 API export; reconciliation in doc/paper/d1_reconciliation_20261125.md.')

# ---------------------------------------------------------------- 4 Strategy
$s=NewSlide 'Next: the strategy I will paper-trade' 'Strategy for paper trading' 4
[void](Bullets $s @(
 'Pair: CB/CSC (CME butter vs cheese). Same CME session, stable hedge ratio, economic link.',
 'Rules (sponsor''s proxy code): cointegration mean reversion; 200-day estimation, refit every 50 days; z-score of the spread. Enter when |z| > 2 and turning back; exit |z| < 0.5; stop |z| > 4; 40-day time stop. Filters: Johansen 95%, half-life {<=} 15 days.',
 'Versions: main (all rules, trades on signal; no signal yet: 2026-11-25 z {-}2.54, Johansen fails). Shadow (Johansen off; tracked, not traded, window from 11-30). D1 diagnostic (shadow rules traded in Paper, pre-registered).',
 'Sizing: 1 CB lot, CSC = round(beta hedge), on raw contract prices.',
 'Process: run daily, place orders via the script, reconcile daily.'
) 120 356 17.5)
Footer $s ($D1+' Sources: doc/paper/audit_and_candidate.md; diagnostic_d1_preregistration.md.')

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
