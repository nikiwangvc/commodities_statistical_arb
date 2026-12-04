# Build Pu's 8-slide final sponsor-meeting deck (Fri 2026-12-04) through PowerPoint COM.
# No installs, no broker connection. Reuses the helpers and visual style of build_deck_v2.ps1.
# Usage (Windows PowerShell 5.1, from the repo root):
#   powershell -NoProfile -ExecutionPolicy Bypass -File doc/paper/deck/build_deck_final.ps1
# Text tokens (kept ASCII in this file): {<=} leq, {->} arrow, {-} minus sign, {~} approx, {--} en dash, {x} times.
param(
 [string]$OutDir='C:\Users\25408\Downloads\paper_trading_update_20261127',
 [string]$PreviewDir='C:\Users\25408\AppData\Local\Temp\claude\584a030541954812\16c9f7a4-5aeb-4f04-b243-094edd02d0b4\scratchpad\deck_final',
 [string]$ImgDir=''
)
$ErrorActionPreference='Stop'
New-Item -ItemType Directory -Path $OutDir -Force | Out-Null
New-Item -ItemType Directory -Path $PreviewDir -Force | Out-Null
$final=Join-Path $OutDir 'p010_final_update_20261204.pptx'
$pdfPath=Join-Path $OutDir 'p010_final_update_20261204.pdf'
foreach($p in @($final,$pdfPath)){ if(Test-Path -LiteralPath $p){ Remove-Item -LiteralPath $p -Force } }

if(-not $ImgDir){
 $localImg=Join-Path $PSScriptRoot 'img'
 $fallbackImg='C:\Users\25408\orca\workspaces\commodities_statistical_arb\sauger\doc\paper\deck\img'
 if(Test-Path -LiteralPath $localImg){ $ImgDir=$localImg }
 elseif(Test-Path -LiteralPath $fallbackImg){ $ImgDir=$fallbackImg }
 else{ $ImgDir=$localImg }
}

$TOTAL=8
$DATE='4 December 2026'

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
 $t=Txt $s $title 44 24 872 44 28 $navy $false
 $t.TextFrame.TextRange.Font.Name='Georgia'
 if($section){ [void](Txt $s $section 44 72 872 28 14 $gray $false) }
 [void](Txt $s ('CB/CSC pair trading & IBKR Paper     '+$DATE+'     '+$number+' / '+$TOTAL) 460 514 456 16 9.5 $gray $false)
 $s.Shapes.Item($s.Shapes.Count).TextFrame.TextRange.ParagraphFormat.Alignment=3
 return $s
}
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
function Box($s,[string]$title,[string]$sub,[double]$x,[double]$y,[double]$w,[double]$h,[bool]$auto,[double]$titleSize=18,[double]$bodySize=15) {
 $sh=$s.Shapes.AddShape(5,[single]$x,[single]$y,[single]$w,[single]$h)
 $sh.Name='Box_'+$s.Shapes.Count
 $sh.Fill.Solid(); $sh.Fill.ForeColor.RGB=$(if($auto){$autoFill}else{$manFill})
 $sh.Line.ForeColor.RGB=$(if($auto){$autoLine}else{$manLine}); $sh.Line.Weight=1.35
 if(-not $auto){ $sh.Line.DashStyle=4 }
 $sh.Adjustments.Item(1)=0.05
 $tf=$sh.TextFrame; $tf.MarginLeft=12; $tf.MarginRight=12; $tf.MarginTop=12; $tf.MarginBottom=12; $tf.WordWrap=-1; $tf.AutoSize=0; $tf.VerticalAnchor=3
 $tr=$tf.TextRange; $tr.Text=(Fx ($title+"`r"+$sub)); $tr.Font.Name='Calibri'; $tr.Font.Size=$bodySize; $tr.Font.Color.RGB=$ink; $tr.Font.Bold=0
 $tr.ParagraphFormat.Alignment=2; $tr.ParagraphFormat.SpaceAfter=10
 $p1=$tr.Paragraphs(1); $p1.Font.Bold=-1; $p1.Font.Size=$titleSize; $p1.Font.Color.RGB=$navy
 MarkTbd $tr
 return $sh
}
function Arrow($s,[double]$x1,[double]$y,[double]$x2) {
 $ln=$s.Shapes.AddLine([single]$x1,[single]$y,[single]$x2,[single]$y)
 $ln.Line.ForeColor.RGB=$gray; $ln.Line.Weight=1.85; $ln.Line.EndArrowheadStyle=2
}
function Bullets($s,[string[]]$items,[double]$y=120,[double]$h=340,[double]$size=18.5,[double]$space=12,[bool]$boldPrefix=$true,[double]$x=44,[double]$w=872) {
 $sh=Txt $s ([string]::Join("`r",$items)) $x $y $w $h $size $ink $false
 $tr=$sh.TextFrame.TextRange
 $tr.ParagraphFormat.Bullet.Visible=-1; $tr.ParagraphFormat.Bullet.Character=8226
 $tr.ParagraphFormat.SpaceAfter=$space
 $sh.TextFrame.Ruler.Levels(1).FirstMargin=0; $sh.TextFrame.Ruler.Levels(1).LeftMargin=22
 if($boldPrefix) {
  $pCount=$tr.Paragraphs().Count
  for($i=1;$i -le $pCount;$i++){
   $p=$tr.Paragraphs($i); $pt=$p.Text; $idx=$pt.IndexOf(':')
   if($idx -gt 0 -and $idx -lt 36){
    $pref=$p.Characters(1,$idx+1); $pref.Font.Bold=-1; $pref.Font.Color.RGB=$navy
   }
  }
 }
 MarkTbd $tr
 return $sh
}
function Callout($s,[string]$text,[double]$x,[double]$y,[double]$w,[double]$h,[double]$size=16,[bool]$warm=$false,[bool]$dashed=$false,[int]$align=1) {
 $bg=$s.Shapes.AddShape(5,[single]$x,[single]$y,[single]$w,[single]$h)
 $bg.Name='Callout_'+$s.Shapes.Count
 $bg.Fill.Solid(); $bg.Fill.ForeColor.RGB=$(if($warm){$manFill}else{$head})
 $bg.Line.ForeColor.RGB=$(if($warm){$manLine}else{$navy}); $bg.Line.Weight=1.15
 if($dashed){ $bg.Line.DashStyle=4 }
 $bg.Adjustments.Item(1)=$(if($h -gt 80){0.06}else{0.15})
 $tf=$bg.TextFrame; $tf.MarginLeft=14; $tf.MarginRight=14; $tf.MarginTop=6; $tf.MarginBottom=6; $tf.WordWrap=-1; $tf.AutoSize=0; $tf.VerticalAnchor=3
 $tr=$tf.TextRange; $tr.Text=(Fx $text); $tr.Font.Name='Calibri'; $tr.Font.Size=$size; $tr.Font.Color.RGB=$navy; $tr.Font.Bold=-1
 $tr.ParagraphFormat.Alignment=$align; $tr.ParagraphFormat.SpaceAfter=0
 MarkTbd $tr
 return $bg
}
function Pic($s,[string]$file,[double]$x,[double]$y,[double]$w,[double]$h) {
 $p=Join-Path $ImgDir $file
 if(-not (Test-Path -LiteralPath $p)){ throw ('Missing masked image '+$p+' (untracked; see README)') }
 $pic=$s.Shapes.AddPicture($p,0,-1,[single]$x,[single]$y,[single]$w,[single]$h)
 $pic.Line.Visible=-1; $pic.Line.ForeColor.RGB=$line; $pic.Line.Weight=0.85
 return $pic
}

# ---------------------------------------------------------------- 1 Title
$s=$pres.Slides.Add($pres.Slides.Count+1,12)
$s.FollowMasterBackground=0; $s.Background.Fill.Solid(); $s.Background.Fill.ForeColor.RGB=$paper
$bar=$s.Shapes.AddShape(1,[single]44,[single]148,[single]76,[single]4)
$bar.Fill.Solid(); $bar.Fill.ForeColor.RGB=$navy; $bar.Line.Visible=0
$t=Txt $s 'CB/CSC pair trading: results and an automated IBKR paper-trading workflow' 44 170 872 112 34 $navy $false
$t.TextFrame.TextRange.Font.Name='Georgia'
[void](Txt $s 'Strategy results come from the model; execution was tested live on IBKR Paper.' 44 298 872 60 21 $ink $false)
[void](Txt $s ('Sponsor meeting update   {--}   Friday, '+$DATE) 44 402 872 28 15 $gray $false)
[void](Txt $s ('CB/CSC pair trading & IBKR Paper     '+$DATE+'     1 / '+$TOTAL) 460 514 456 16 9.5 $gray $false)
$s.Shapes.Item($s.Shapes.Count).TextFrame.TextRange.ParagraphFormat.Alignment=3

# ---------------------------------------------------------------- 2 Main version vs D1
$s=NewSlide 'Same cointegration mean-reversion rules, separated only by the Johansen 95% gate' 'Main version vs D1' 2
[void](Bullets $s @(
 'Core strategy: CB/CSC (CME butter vs cheese) cointegration mean reversion; 200-day estimation window, refit every 50 days.',
 'Entry & exits: enter when |z| > 2 and turning back; exit |z| < 0.5; stop |z| > 4; 40-day time stop; half-life filter.',
 'Johansen 95% gate (main): passed on 8.4% of historical days and blocked 14 of 14 CB/CSC entry crossings ({~}1.6% 2-week signal chance vs {~}21% without).'
) 114 192 18 12 $true)
$rows2=@(
 @('Version','Johansen 95%','This week','Role & pre-registration'),
 @('main','On','No signal: on Nov 30 the spread turned back inside the threshold, but Johansen failed and blocked entry','Primary strategy version'),
 @('D1','Off (same rules minus Johansen)','Traded on IBKR Paper','Pre-registered on 2026-11-25 before any order')
)
$t2=Table $s $rows2 @(110,176,346,240) 44 320 162 15 36

# ---------------------------------------------------------------- 3 Backtest (full rules, Johansen on)
$s=NewSlide '2023-11-20 to 2026-04-10, separate $10m account per pair, 5% risk, 200/50 windows' 'Backtest results vs sponsor report' 3
$rows3=@(
 @('Pair','Backtest (Johansen on)','Trades','Sponsor report claim'),
 @('CB/CSC','{-}3.29%','1 trade (40-day time exit at a loss)','+2.1%'),
 @('CSC/ZO','{-}3.84%','2 trades','+5.6%')
)
$t3=Table $s $rows3 @(130,220,322,200) 44 122 162 16 40
$b3=Bullets $s @(
 'Negative returns: under the full rules (Johansen on), both CB/CSC and CSC/ZO lost money.',
 'Johansen off: turning the filter off did not reproduce the sponsor''s report either {--} none of 16 settings matched.'
) 304 104 18 12 $true
$c3=Callout $s 'Conclusion from replication: neither Johansen on nor 16 sensitivity settings reproduced +2.1% (CB/CSC) or +5.6% (CSC/ZO).' 44 420 872 58 16 $true $false 1
$script:qa.Add([pscustomobject]@{Slide=3;Shape='Table3VsBullets';Height=($b3.Top-8);TextHeight=($t3.Top+$t3.Height);Text='table bottom vs bullets'})

# ---------------------------------------------------------------- 4 Model result over the paper window
$s=NewSlide 'Late paper start: simulated from Oct 22 signal, Oct 23 close entry, to Dec 2 (40-day stop); Databento closes' 'Model result over the paper window (D1 rules)' 4
[void](Bullets $s @(
 'Position: long 1 CB, short 2 CSC {--} hedge h = 2.23 {x} (142.00 {x} 200) / (1.566 {x} 20000) {~} 2.02, rounded to 2.',
 'Contract rolls: CBZ6 {->} CBF7 on Oct 30; CSCZ6 {->} CSCF7 on Nov 20 (closes from Databento).'
) 110 74 15.5 6 $true)
$rows4L=@(
 @('Leg','Contract','Entry {->} Exit','P&L ($)'),
 @('Long 1 CB','CBZ6 (to Oct 30)','142.000 {->} 141.150','{-}170'),
 @('Long 1 CB','CBF7 (to Dec 2)','144.200 {->} 135.000','{-}1,840'),
 @('Short 2 CSC','CSCZ6 (to Nov 20)','1.566 {->} 1.575','{-}360'),
 @('Short 2 CSC','CSCF7 (to Dec 2)','1.550 {->} 1.590','{-}1,600')
)
$t4L=Table $s $rows4L @(114,138,176,104) 44 192 168 14.5 32
$rows4R=@(
 @('Date','Cumulative gross ($)'),
 @('Oct 30','{-}410'),
 @('Nov 20','{-}2,170'),
 @('Nov 25','{-}3,660'),
 @('Dec 2 (exit)','{-}3,970')
)
$t4R=Table $s $rows4R @(162,158) 596 192 168 14.5 32
$c4a=Callout $s 'Gross: {-}3,970   |   Commissions: {-}35.52 (12 contract-sides {x} 2.96)   |   Net: {-}4,005.52 (about {-}0.4% of $1m)' 44 374 872 42 15.5 $true $false 2
$c4b=Callout $s 'The spread kept diverging (CB fell {~}7 cents, CSC rose {~}2.4 cents) and hit the time stop. Main stayed out (P&L 0), so Johansen avoided a loss here {--} yet one trade is not evidence about the strategy.' 44 424 872 62 15 $false $false 1
$script:qa.Add([pscustomobject]@{Slide=4;Shape='Table4LVsCallout';Height=($c4a.Top-6);TextHeight=($t4L.Top+$t4L.Height);Text='left table vs totals callout'})
$script:qa.Add([pscustomobject]@{Slide=4;Shape='Table4RVsCallout';Height=($c4a.Top-6);TextHeight=($t4R.Top+$t4R.Height);Text='right table vs totals callout'})

# ---------------------------------------------------------------- 5 Live execution via my script on IBKR Paper
$s=NewSlide 'Real fills, exact broker reconciliation, and automated-exit bugs caught safely' 'Live execution via my script on IBKR Paper' 5
[void](Bullets $s @(
 'Real fills: CSC SELL 2 at 1.583 & 1.582 (Nov 25); CB BUY 1 at 135.975 (Nov 30, 5 days later {--} one leg unhedged for 5 days); commission $2.96 per contract-side.',
 'Exact reconciliation: our ledger positions and P&L match IBKR {--} on Dec 2, both show {-}168.88 unrealized including commissions.'
) 112 172 15.5 10 $true 44 606)
$ih5=150; $iw5=[math]::Round($ih5*921/670)
[void](Pic $s '14_crop.jpg' (916-$iw5) 112 $iw5 $ih5)
$cap5=Txt $s 'Nov 25 IBKR Paper fills (account ID absent)' (916-$iw5-20) (112+$ih5+4) ($iw5+20) 20 11.5 $gray $false
$cap5.TextFrame.TextRange.ParagraphFormat.Alignment=2
$rows5=@(
 @('Date','Automated exit (due Dec 2) issue','Fix deployed'),
 @('Dec 1','Scheduled task console window was closed','Tasks now run hidden, with recovery'),
 @('Dec 2','Delayed-only data; no two-sided CSC quote','Quote retries + pre-registered fallback'),
 @('Dec 3','CB limit off 0.025 tick (rejected); competing login took market data; rejected orders broke export','Tick rounding fixed; competing session detected & alerted; export fixed')
)
$t5=Table $s $rows5 @(72,418,382) 44 292 144 13.5 28
$c5=Callout $s 'The automated exit did not execute on Dec 2 or 3 {--} every failure stopped safely, with no wrong trades.' 44 450 872 44 15.5 $false $false 2
$script:qa.Add([pscustomobject]@{Slide=5;Shape='Table5VsCallout';Height=($c5.Top-6);TextHeight=($t5.Top+$t5.Height);Text='table bottom vs safety callout'})

# ---------------------------------------------------------------- 6 Script workflow (daily loop diagram)
$s=NewSlide 'Daily schedule via Windows Task Scheduler (hidden), covered by about 120 automated tests' 'The script workflow: daily paper-trading loop' 6
$by=124; $bh=190; $bw=270; $gap=31
$steps6=@(
 @('15:30   Data & Signal','Pull Databento closes, compute spread signal and z-score, and prepare tickets.',$true),
 @('~16:40   Order Placement','IBKR Paper only: ports 7497/4002, DU account check, no duplicates, kill switch.',$false),
 @('17:30   Export & Reconcile','Export fills & positions, reconcile ledger, and write daily summary with IBKR P&L.',$true)
)
$x=44
for($i=0;$i -lt $steps6.Count;$i++){
 [void](Box $s $steps6[$i][0] $steps6[$i][1] $x $by $bw $bh $steps6[$i][2] 18 15)
 if($i -lt $steps6.Count-1){ Arrow $s ($x+$bw+2) ($by+$bh/2) ($x+$bw+$gap-2) }
 $x+=$bw+$gap
}
[void](Txt $s 'Blue: automated local Python / PowerShell scripts.   Orange: paper-only broker submission to IBKR.' 44 322 872 22 13 $gray $false)
[void](Callout $s 'Automation & verification: Windows Task Scheduler (hidden), backed by about 120 automated tests.' 44 354 872 52 16.5 $false $false 2)
$ph=Callout $s 'End-to-end test 2026-12-04: [TBD]' 44 420 872 58 18.5 $true $true 2
$ph.Name='Placeholder_EndToEndTest_20261204'

# ---------------------------------------------------------------- 7 What live trading revealed that backtests cannot
$s=NewSlide 'Real market microstructure and operational frictions hidden in idealized backtests' 'What live trading revealed that backtests cannot' 7
[void](Bullets $s @(
 'Severe CB illiquidity: 3 to 47 contracts a day; its "close" can differ from settlement by about 1 cent ($200 per contract).',
 'Wide bid-ask spread: about $490 per contract observed vs $2 assumed.',
 'Commissions: $2.96 per contract-side.',
 'One-leg fill risk: legs can fill days apart when one contract is illiquid.',
 'Separate P&L reporting: execution delays change results, so model and actual P&L must be reported separately.'
) 116 220 18.5 11 $true)
$ih7=136; $iw7=[math]::Round($ih7*940/365)
[void](Pic $s '8_crop.png' 44 348 $iw7 $ih7)
[void](Callout $s 'Live IBKR TWS paper quote (account ID absent): CB Jan''27 shows the wide bid-ask spread ({~}$490 per contract vs $2 assumed in backtests).' (44+$iw7+18) 348 (872-$iw7-18) $ih7 16 $true $false 1)

# ---------------------------------------------------------------- 8 Conclusions and handoff
$s=NewSlide 'Strategy findings, delivered workflow & code, and next steps' 'Conclusions and handoff' 8
[void](Bullets $s @(
 'Strategy returns: the sponsor''s reported returns could not be reproduced; with or without the Johansen filter, CB/CSC loses money.',
 'Core problem: the spread often does not revert within 40 days, and trades are too rare to judge.',
 'Delivered: an automated, reconciled IBKR paper-trading workflow, plus the replication and audit code.',
 'Next steps: evaluate on a longer history and on all pairs; get real-time data; run paper trading for months, not days.'
) 118 280 18.5 16 $true)
[void](Callout $s 'GitHub handoff: nikiwangvc/commodities_statistical_arb   |   branch pu/paper-trading' 44 414 872 62 17 $false $false 2)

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
   $script:qa.Add([pscustomobject]@{Slide=$slide.SlideIndex;Shape='TableBottom';Height=496;TextHeight=$shape.Top+$shape.Height;Text='table bottom vs slide bottom'})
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
$overflow=@($script:qa | Where-Object { $_.TextHeight -gt $_.Height })
$tbd=@($script:qa | Where-Object { $_.Shape -notlike 'TableBottom*' -and $_.Text -like '*[[]TBD*' })
Write-Output ('Slides: '+$pres.Slides.Count)
Write-Output ('Text overflow candidates: '+$overflow.Count)
$overflow | Select-Object Slide,Shape,Height,TextHeight,Text | Format-List
Write-Output ('Shapes/cells containing [TBD]: '+$tbd.Count)
$tbd | ForEach-Object { 'slide '+$_.Slide+' '+$_.Shape+': '+$_.Text }
$pres.Close()
if($app.Presentations.Count -eq 0){ $app.Quit() }
[void][Runtime.InteropServices.Marshal]::ReleaseComObject($pres)
[void][Runtime.InteropServices.Marshal]::ReleaseComObject($app)
[GC]::Collect(); [GC]::WaitForPendingFinalizers()
Get-Item -LiteralPath $final,$pdfPath | Select-Object FullName,Length
if($overflow.Count -gt 0){ exit 1 }
