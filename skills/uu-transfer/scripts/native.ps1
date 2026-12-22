Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class UUClick {
 [DllImport("user32.dll")] public static extern void keybd_event(byte k,byte s,uint f,UIntPtr b);
 [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
 [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h,int mode);
 [StructLayout(LayoutKind.Sequential)] public struct Point{ public int X,Y; }
 [DllImport("user32.dll")] public static extern bool GetCursorPos(out Point pt);
 [DllImport("user32.dll")] public static extern bool SetCursorPos(int x,int y);
 [DllImport("user32.dll")] public static extern IntPtr WindowFromPoint(Point pt);
 [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
 [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr mode);
 [DllImport("user32.dll")] public static extern void mouse_event(uint f,uint x,uint y,uint a,UIntPtr b);
}
'@
Add-Type -AssemblyName WindowsBase
[void][UUClick]::SetThreadDpiAwarenessContext([IntPtr](-4))
$ErrorActionPreference='Stop'

Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
Add-Type @'
using System;
using System.Runtime.InteropServices;
using System.Text;
public static class WinUU {
public delegate bool Callback(IntPtr h,IntPtr p);
[DllImport("user32.dll")] public static extern bool EnumWindows(Callback cb, IntPtr p);
[DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h,out uint p);
[DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
[DllImport("user32.dll")] public static extern bool IsIconic(IntPtr h);
[DllImport("user32.dll",CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr h,StringBuilder s,int len);
[DllImport("user32.dll",CharSet=CharSet.Unicode)] public static extern int GetClassName(IntPtr h,StringBuilder s,int len);
[DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h,out Rect r);
public struct Rect{public int l,t,r,b;}
}
'@
$ids=@(Get-Process -Name GameViewer -ErrorAction SilentlyContinue | ForEach-Object Id)
$wins=[Collections.Generic.List[object]]::new()
$cb=[WinUU+Callback]{param($h,$data)
[uint32]$owner=0;[void][WinUU]::GetWindowThreadProcessId($h,[ref]$owner)
if($ids -contains $owner){
$rect=[WinUU+Rect]::new();[void][WinUU]::GetWindowRect($h,[ref]$rect)
$sb=[Text.StringBuilder]::new(512); [void][WinUU]::GetWindowText($h,$sb,512);$title=$sb.ToString()
[void][WinUU]::GetClassName($h,$sb,512)
if(([WinUU]::IsWindowVisible($h) -or ($rect.r-$rect.l -gt 300 -and $rect.b-$rect.t -gt 200)) -or $title -match '文件传输'){
$wins.Add([pscustomobject]@{Handle=$h;Owner=$owner;WindowClass=$sb.ToString();Visible=[WinUU]::IsWindowVisible($h);Minimized=[WinUU]::IsIconic($h);Width=($rect.r-$rect.l);Height=($rect.b-$rect.t);Title=if($title -match '文件传输'){'文件传输'}elseif($title -match 'UU远程'){'UU远程'}elseif($title){'other'}else{''}})
}}
return $true}


$ae=[Windows.Automation.AutomationElement]
$walker=[Windows.Automation.TreeWalker]::RawViewWalker
function Focus-Panel{
 if([WinUU]::IsIconic($h)){[void][UUClick]::ShowWindow($h,9)}
 [void][UUClick]::SetForegroundWindow($h)
 Start-Sleep -Milliseconds 250
 if([UUClick]::GetForegroundWindow() -ne $h){throw 'panel not foreground'}
}
function Press-Control($e,[int]$dx=-1) {
 $r=$e.Current.BoundingRectangle
 if(!$e.Current.IsEnabled -or $r.IsEmpty -or !$a.Current.BoundingRectangle.Contains($r)){throw 'control not actionable'}
 $p=[UUClick+Point]::new()
 if($dx -lt 0){$dx=[int]($r.Width/2)}
 $p.X=[int]($r.X+$dx); $p.Y=[int]($r.Y+$r.Height/2)
 $old=[UUClick+Point]::new()
 [void][UUClick]::GetCursorPos([ref]$old)
 try{
 if([UUClick]::WindowFromPoint($p) -ne $h -or [UUClick]::GetForegroundWindow() -ne $h){throw 'window covered'}
 [void][UUClick]::SetCursorPos($p.X,$p.Y)
 Start-Sleep -Milliseconds 110
 $hit=$ae::FromPoint([Windows.Point]::new($p.X,$p.Y))
 $same=$false
 foreach($k in 1..4){if(!$hit){break};if([Windows.Automation.Automation]::Compare($hit,$e)){$same=$true;break};$hit=$walker.GetParent($hit)}
 $now=[UUClick+Point]::new();[void][UUClick]::GetCursorPos([ref]$now)
 if(!$same -or $now.X -ne $p.X -or $now.Y -ne $p.Y -or [UUClick]::WindowFromPoint($p) -ne $h){throw 'unexpected hit'}
 $script:clicktime=[Diagnostics.Stopwatch]::StartNew()
 [UUClick]::mouse_event(2,0,0,0,[UIntPtr]::Zero)
 [UUClick]::mouse_event(4,0,0,0,[UIntPtr]::Zero)
 Start-Sleep -Milliseconds 60
 }finally{[void][UUClick]::SetCursorPos($old.X,$old.Y)}
}
function Set-PathBox($i,$dest){
 if(!$dest){throw 'empty path'}
 if((Read-PathBox $i).TrimEnd('\') -eq $dest.TrimEnd('\')){return}
 Press-Control $edits[$i]
 Start-Sleep -Milliseconds 120
 $v=$edits[$i].GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern)
 $v.SetValue($dest)
 Start-Sleep -Milliseconds 160
 if($v.Current.Value -ne $dest -or !$edits[$i].Current.HasKeyboardFocus -or [UUClick]::GetForegroundWindow() -ne $h){throw 'path not focused or set'}
 [UUClick]::keybd_event(13,0,0,[UIntPtr]::Zero)
 [UUClick]::keybd_event(13,0,2,[UIntPtr]::Zero)
 Start-Sleep -Milliseconds 1100
}

Add-Type -AssemblyName System.Drawing
function Measure-Color($e,[int]$width){
 $r=$e.Current.BoundingRectangle
 $w=[math]::Min($width,[int]$r.Width)
 $b=[Drawing.Bitmap]::new($w,[int]$r.Height)
 $g=[Drawing.Graphics]::FromImage($b)
 try{
 $g.CopyFromScreen([int]$r.Left,[int]$r.Top,0,0,$b.Size)
 $n=0;$cx=0;$cy=0;$color=@{}
 for($y=0;$y -lt $b.Height;$y+=2){for($x=0;$x -lt $w;$x+=2){
 $c=$b.GetPixel($x,$y)
 if(($c.B-$c.R) -gt 70 -or ($c.G-$c.R) -gt 70){$n++;$cx+=$x;$cy+=$y}
 $code=$c.Name;$color[$code]++
 }}
 $top=($color.GetEnumerator()|Sort-Object Value -Descending|Select-Object -First 3|ForEach-Object Key) -join ','
 [pscustomobject]@{rgb=$top;colored=$n;x=if($n){[int]($cx/$n)};y=if($n){[int]($cy/$n)};width=$r.Width;height=$r.Height}
 }finally{$g.Dispose();$b.Dispose()}
}

function Refresh-Windows {
 $wins.Clear()
 [void][WinUU]::EnumWindows($cb,[IntPtr]::Zero)
}
function Children($root){
 $root.FindAll([Windows.Automation.TreeScope]::Descendants,[Windows.Automation.Condition]::TrueCondition)
}
function Find-Panel {
 Refresh-Windows
 foreach($w in $wins | Where-Object Visible){
  $root=$ae::FromHandle($w.Handle)
  if(!$root -or $root.Current.ClassName -notlike '*FileTransferMainWindow'){continue}
  $labels=$root.FindAll([Windows.Automation.TreeScope]::Descendants,[Windows.Automation.PropertyCondition]::new($ae::NameProperty,[string]$cfg.device))
  if(@($labels|Where-Object {$walker.GetParent($_).Current.ClassName -like '*RemoteTitleWidget'}).Count -eq 1){return $root}
 }
}
function Is-CurrentDevice($nodes){
 return (@($nodes|Where-Object {$_.Current.Name -ceq $cfg.device -and $walker.GetParent($_).Current.ClassName -like '*DeviceInfoTitle'}).Count -eq 1)
}
function Open-Panel{
 $a=Find-Panel
 if($a){return $a}
 $main=@($wins|Where-Object Visible|ForEach-Object {$ae::FromHandle($_.Handle)}|Where-Object {$_.Current.ClassName -like '*HomePageMainWindow'})
 if($main.Count -ne 1){throw 'Open the UU desktop app first'}
 $a=$main[0]
 $h=[IntPtr]$a.Current.NativeWindowHandle
 Focus-Panel
 $nodes=@(Children $a)
 if(!(Is-CurrentDevice $nodes)){
  $rows=@($nodes|Where-Object {$_.Current.Name -ceq $cfg.device -and $walker.GetParent($_).Current.ClassName -like '*DeviceLeafItem' -and !$_.Current.IsOffscreen})
  if($rows.Count -ne 1){throw 'Select the requested computer in UU first'}
  Press-Control $rows[0]
  Start-Sleep -Milliseconds 850
  $nodes=@(Children $a)
 }
 if(!(Is-CurrentDevice $nodes)){throw 'Selected device mismatch'}
 $entry=@($nodes|Where-Object {$_.Current.Name -eq '文件传输' -and !$_.Current.IsOffscreen -and $walker.GetParent($_).Current.ClassName -like '*DesktopButton'})
 if($entry.Count -ne 1){throw 'UU file entry unavailable'}
 Press-Control $entry[0]
 foreach($i in 1..35){
  Start-Sleep -Milliseconds 400
  $panel=Find-Panel
  if($panel){return $panel}
 }
 throw 'Opening UU panel timed out'
}
$cfg=$env:UU_BRIDGE_TASK | ConvertFrom-Json
if($cfg.job -notmatch '^[a-f0-9]{32}$' -or $cfg.direction -notin 'push','pull' -or !$cfg.device){throw 'invalid job'}
$wire='uuf-'+$cfg.job+'.zip'
$from=if($cfg.direction -eq 'push'){0}else{1}
$to=1-$from
$parentKind=@('*LocalTitleWidget','*RemoteTitleWidget')[$from]
$a=Open-Panel
$h=[IntPtr]$a.Current.NativeWindowHandle
Focus-Panel
Start-Sleep -Milliseconds 550
$all=@(Children $a)
$edits=@($all|Where-Object {$_.Current.ClassName -eq 'QLineEdit'} |Sort-Object {$_.Current.BoundingRectangle.X})
$tables=@($all|Where-Object {$_.Current.ClassName -like '*FileListTableView'} |Sort-Object {$_.Current.BoundingRectangle.X})
$queue=@($all|Where-Object {$_.Current.ClassName -like '*TransferListTableView'})
$sendbtn=@($all|Where-Object {$_.Current.AutomationId -match '(^|\.)sendBtn$' -and $walker.GetParent($_).Current.ClassName -like $parentKind})
if($edits.Count -ne 2 -or $tables.Count -ne 2 -or $queue.Count -ne 1 -or $sendbtn.Count -ne 1){throw 'ambiguous controls'}
$sendbtn=$sendbtn[0]
$grid0=$tables[0].GetCurrentPattern([Windows.Automation.GridPattern]::Pattern)
$grid1=$tables[1].GetCurrentPattern([Windows.Automation.GridPattern]::Pattern)
$jobs=$queue[0].GetCurrentPattern([Windows.Automation.GridPattern]::Pattern)
function Read-PathBox($i){$edits[$i].GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern).Current.Value}

$sourceGrid=@($grid0,$grid1)[$from]
$destGrid=@($grid0,$grid1)[$to]
function Check-Transfer {
 if((Read-PathBox $from).TrimEnd('\') -ne $cfg.source -or (Read-PathBox $to).TrimEnd('\') -ne $cfg.receive){throw 'Unexpected path'}
 if($sourceGrid.Current.RowCount -ne 1 -or $destGrid.Current.RowCount -ne 0 -or $sourceGrid.GetItem(0,0).Current.Name -cne $wire){throw 'Expected a unique staged item and an empty destination'}
 if($walker.GetParent($sendbtn).Current.ClassName -notlike $parentKind -or !(Confirm-Target)){throw 'Direction or remote changed'}
}
function Confirm-Target {
 $labels=$a.FindAll([Windows.Automation.TreeScope]::Descendants,[Windows.Automation.PropertyCondition]::new($ae::NameProperty,[string]$cfg.device))
 return (@($labels|Where-Object {$walker.GetParent($_).Current.ClassName -like '*RemoteTitleWidget'}).Count -eq 1)
}
Set-PathBox $to $cfg.receive
Set-PathBox $from $cfg.source
foreach($i in 1..40){
 if($sourceGrid.Current.RowCount -eq 1 -and $sourceGrid.GetItem(0,0).Current.Name -ceq $wire -and $destGrid.Current.RowCount -eq 0){break}
 Start-Sleep -Milliseconds 250
}
Check-Transfer
$cell=$sourceGrid.GetItem(0,0)
$width=[int]($cell.Current.BoundingRectangle.Height*0.83)
if((Measure-Color $cell $width).colored -gt 8 -or (Measure-Color $sendbtn 512).colored -gt 20){throw 'Unexpected initial selection'}
Press-Control $cell ([int]($cell.Current.BoundingRectangle.Height*0.5))
Start-Sleep -Milliseconds 350
if((Measure-Color $cell $width).colored -lt 16 -or (Measure-Color $sendbtn 512).colored -lt 95){throw 'Selection not confirmed'}
Check-Transfer
[Console]::WriteLine('READY '+$cfg.job)
if([Console]::ReadLine() -cne 'SEND'){throw 'Send authorization missing'}
Check-Transfer
Press-Control $sendbtn
$clock=$script:clicktime
$idx=-1
while($clock.Elapsed.TotalSeconds -lt $cfg.timeout){
 $num=$jobs.Current.RowCount
 if($idx -lt 0 -or $idx -ge $num -or $jobs.GetItem($idx,0).Current.Name -cne $wire){
  $idx=-1
  for($j=0;$j -lt $num;$j++){
    if($jobs.GetItem($j,0).Current.Name -ceq $wire){$idx=$j;break}
  }
 }
 if($idx -ge 0){
  $status=$jobs.GetItem($idx,1).Current.Name
  if($status -eq '4'){
   $seconds=[math]::Round($clock.Elapsed.TotalSeconds,5)
   if(!$jobs.GetItem($idx,4).Current.Name.Contains($cfg.job) -or !$jobs.GetItem($idx,3).Current.Name.Contains($wire)){throw 'Queue path mismatch'}
   [pscustomobject]@{job=$cfg.job;state=$status;seconds=$seconds}|ConvertTo-Json -Compress
   return
  }
  if($status -match '失败|取消|异常|错误|^([5-9]|[1-9][0-9]+)$'){throw "Unexpected UU transfer status $status"}
 }elseif($clock.Elapsed.TotalSeconds -gt 20){throw 'No matching job. Review UU queue before retry.'}
 Start-Sleep -Milliseconds 100
}
throw 'UU timeout. Check queue before retry.'
