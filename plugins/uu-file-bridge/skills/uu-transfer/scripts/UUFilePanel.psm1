# Leave all history in place. Only completed bridge jobs are safe to reuse.
function Confirm-BridgeQueue($grid) {
 $count=$grid.Current.RowCount
 for($i=0;$i -lt $count;$i++){
  $file=$grid.GetItem($i,0).Current.Name
  if($file -cnotmatch '^uuf-([0-9a-f]{32})\.zip$' -or $grid.GetItem($i,1).Current.Name -cne '4'){return $false}
  $id=$Matches[1]
  $src=$grid.GetItem($i,3).Current.Name
  $dst=$grid.GetItem($i,4).Current.Name
  if(!$src.EndsWith(('\uuf-out-'+$id+'\'+$file),[StringComparison]::Ordinal) -or
     !$dst.TrimEnd('\').EndsWith(('\uuf-in-'+$id),[StringComparison]::Ordinal)){return $false}
 }
 return $grid.Current.RowCount -eq $count
}

function Read-Indicator($e,$width=500){
 $r=$e.Current.BoundingRectangle
 $area=$a.Current.BoundingRectangle
 $b=[Drawing.Bitmap]::new([int]$area.Width,[int]$area.Height)
 $g=[Drawing.Graphics]::FromImage($b)
 $p=[Quiet+Point]::new()
 $p.X=[int]$r.X;$p.Y=[int]$r.Y
 [void][Quiet]::ScreenToClient($h,[ref]$p)
 try{
  $dc=$g.GetHdc()
  try{$ok=[Quiet]::PrintWindow($h,$dc,3)}finally{$g.ReleaseHdc($dc)}
  if(!$ok){throw 'No panel render'}
  $count=0;$light=0
  for($y=0;$y -lt $r.Height;$y+=2){for($x=0;$x -lt [Math]::Min([double]$width,$r.Width);$x+=2){
    $color=$b.GetPixel($p.X+$x,$p.Y+$y)
    if($color.B-$color.R -gt 70 -or $color.G-$color.R -gt 70){$count++}
    if($color.B -gt 110){$light++}
  }}
  if(!$light){throw 'No usable panel rendering'}
  return $count
 }finally{$g.Dispose();$b.Dispose()}
}

function Deliver-Message([int]$message,[long]$w,[long]$lp) {
 $res=[IntPtr]::Zero
 [uint32]$ownerNow=0
 [void][Quiet]::GetWindowThreadProcessId($h,[ref]$ownerNow)
 if($ownerNow -notin $ids -or $a.Current.NativeWindowHandle -ne $h.ToInt64() -or
    $a.Current.ClassName -notmatch '(HomePageMainWindow|FileTransferMainWindow)$'){throw 'Unexpected window identity'}
 if($message -ne 514 -and ([Quiet]::AppHits -or ($script:panelGuard -and !$script:panelGuard.Healthy) -or [Quiet]::Hits -gt 0 -or ([Quiet]::GetForegroundWindow() -eq $h -and !($homeMinimized -and [Quiet]::IsIconic($h))))){throw 'panel became foreground'}
 if([Quiet]::SendMessageTimeoutW($h,$message,[IntPtr]$w,[IntPtr]$lp,2,1500,[ref]$res) -eq [IntPtr]::Zero){throw 'message not processed'}
}
function Target-Control($e,[int]$offset=-1) {
 Check-Window
 $r=$e.Current.BoundingRectangle
 if($r.IsEmpty -or !$e.Current.IsEnabled -or !$a.Current.BoundingRectangle.Contains($r)){throw 'control not available'}
 $p=[Quiet+Point]::new()
 if($offset -lt 0){$offset=[int]($r.Width/2)}
 $p.X=[int]($r.X+$offset);$p.Y=[int]($r.Y+$r.Height/2)
 if($homeMinimized -and $a.Current.ClassName -like '*HomePageMainWindow'){
    # A minimized Qt window reports a parked Win32 origin. Its UIA controls
    # and frameless root still use the same unminimized coordinate space.
    $bounds=$a.Current.BoundingRectangle
    $parent=$walker.GetParent($e).Current.ClassName
    if(![Quiet]::IsIconic($h) -or ($parent -notlike '*DeviceLeafItem' -and $e.Current.ClassName -notlike '*DesktopButton') -or
       !$bounds.Contains($r) -or $bounds.Width -lt 300 -or $bounds.Height -lt 200){throw 'bad position'}
    $p.X=[int]($p.X-$bounds.X)
    $p.Y=[int]($p.Y-$bounds.Y)
 }elseif(![Quiet]::ScreenToClient($h,[ref]$p)){throw 'bad position'}
 if($p.X -lt 1 -or $p.Y -lt 1 -or $p.X -gt 32767 -or $p.Y -gt 32767){throw 'bad position'}
 $lp=($p.Y -shl 16) -bor $p.X
 $pre=[Quiet]::GetForegroundWindow()
 $old=[Quiet+Point]::new()
 [void][Quiet]::GetCursorPos([ref]$old)
 Deliver-Message 513 1 $lp
 Deliver-Message 514 0 $lp
 $now=[Quiet+Point]::new()
 [void][Quiet]::GetCursorPos([ref]$now)
 if($now.X -ne $old.X -or $now.Y -ne $old.Y){$script:delta++;Write-Verbose "Cursor delta $($now.X-$old.X),$($now.Y-$old.Y)"}
 if($pre -ne [Quiet]::GetForegroundWindow()){$script:changed++}
 Start-Sleep -Milliseconds 140
 # After the one open message no more home input is needed. Let the
 # exact panel check handle a transient activation before any file input.
 if($script:openRequested -and $RestorePanel -and $a.Current.ClassName -like '*HomePageMainWindow' -and
    ![Quiet]::AppHits -and $script:panelGuard.Activations -gt 0 -and !$script:panelGuard.WasForeground($h)){return}
 Check-Window
}
function Set-Directory($i,$path) {
 Check-Window
 Target-Control $edits[$i]
 $old=Read-PathBox $i
 if(!$path -or $path -notmatch '\\(uubg-[0-9a-f]{32}|uuf-(in|out)-[0-9a-f]{32})$'){throw 'bad path'}
 Deliver-Message 256 35 5177345
 Deliver-Message 257 35 3226402817
 for($n=0;$n -lt $old.Length;$n++){
  Deliver-Message 256 8 917505
  Deliver-Message 257 8 3222142977
 }
 Start-Sleep -Milliseconds 220
 if((Read-PathBox $i).Length -ne 0){throw "path clearing failed, side=$i original=$($old.Length) current=$((Read-PathBox $i).Length)"}
 foreach($ch in $path.ToCharArray()){Deliver-Message 258 ([int]$ch) 1}
 Start-Sleep -Milliseconds 110
 if((Read-PathBox $i) -cne $path){throw 'value rejected'}
 Deliver-Message 256 13 1835009
 Deliver-Message 257 13 3223060481
 Start-Sleep -Milliseconds 850
 Check-Window
}

# Only use a uniquely identified UU window. Never activate it or generate system input.
function Find-HomeLabel([string]$text,[string]$parentClass) {
 $match=[Windows.Automation.PropertyCondition]::new($ae::NameProperty,$text)
 $a.FindAll([Windows.Automation.TreeScope]::Descendants,$match)|Where-Object {
  $_.Current.Name -ceq $text -and !$_.Current.IsOffscreen -and
   $walker.GetParent($_).Current.ClassName -like $parentClass
 }
}
function Wait-IdleFilePanel($candidate,[IntPtr]$ph,$owner) {
 $idle=0
 foreach($tick in 1..80){
     Start-Sleep -Milliseconds 250
     if([Quiet]::AppHits -or $candidate.Current.ProcessId -ne $owner -or
        $candidate.Current.NativeWindowHandle -ne $ph.ToInt64()){throw 'UU window changed'}
     if([Quiet]::GetForegroundWindow() -eq $ph){$idle=0;continue}
     $idle++
     if($idle -ge 12){break}
 }
 $idlePanels=@(Find-Panel)
 if($idle -lt 12 -or $idlePanels.Count -ne 1 -or $idlePanels[0].Current.NativeWindowHandle -ne $ph.ToInt64() -or
    $idlePanels[0].Current.ProcessId -ne $owner -or [Quiet]::GetForegroundWindow() -eq $ph){throw 'UU file panel not idle'}
 return $idlePanels[0]
}
function Open-TransferPanel {
 $mainWindows=@(Get-UURoots|Where-Object {$_.Current.ClassName -like '*HomePageMainWindow'})
 if($mainWindows.Count -ne 1){throw 'One logged-in UU main window is required'}
 $a=$mainWindows[0]
 $h=[IntPtr]$a.Current.NativeWindowHandle
 $owner=$a.Current.ProcessId
 Add-Type -Path (Join-Path $PSScriptRoot 'PanelGuard.cs')
 [Quiet]::WatchWindow($h)
 $homeMinimized=$RestorePanel -and [Quiet]::IsIconic($h)
 if($homeMinimized){
    $labels=$a.FindAll([Windows.Automation.TreeScope]::Descendants,[Windows.Automation.PropertyCondition]::new($ae::NameProperty,[string]$device))
    $targets=@($labels|Where-Object {$_.Current.Name -ceq $device -and $walker.GetParent($_).Current.ClassName -like '*DeviceLeafItem'})
    if($targets.Count -ne 1 -or !$a.Current.IsEnabled -or $a.Current.ProcessId -ne $owner -or
       $a.Current.ClassName -notlike '*HomePageMainWindow' -or [Quiet]::AppHits){throw 'UU home target unavailable'}
    $homeGuard=[PanelGuard]::new($h,[uint32]$owner,'UU',$true)
    $script:restoreGuard=$homeGuard
    $homeGuard.Arm()
    if(!$homeGuard.Protects($h) -or ![Quiet]::IsIconic($h)){throw 'UU home changed'}
    $script:homeKeptMinimized=$true
 }
 $script:panelGuard=[PanelGuard]::new($h,[uint32]$owner,'文件传输')
 function Check-Window {
    [uint32]$current=0
    [void][Quiet]::GetWindowThreadProcessId($h,[ref]$current)
    if(($script:restoreGuard -and !$script:restoreGuard.Protects($h)) -or !$script:panelGuard.Healthy -or [Quiet]::AppHits -or $current -ne $owner -or $a.Current.ClassName -notlike '*HomePageMainWindow' -or
       ([Quiet]::GetForegroundWindow() -eq $h -and !$homeMinimized) -or [Quiet]::IsIconic($h) -ne $homeMinimized -or !$a.Current.IsEnabled){
        throw 'UU home must be available in the background'
    }
 }
 Check-Window
 $selected=@(Find-HomeLabel $device '*DeviceInfoTitle')
 if(!$selected.Count){
    $rows=@(Find-HomeLabel $device '*DeviceLeafItem')
    if($rows.Count -ne 1){throw 'Target device must be uniquely visible in the UU device list'}
    Target-Control $rows[0]
    foreach($i in 1..20){
        Start-Sleep -Milliseconds 200
        if(@(Find-HomeLabel $device '*DeviceInfoTitle').Count -eq 1){break}
    }
    Start-Sleep -Milliseconds 450
 }
 if(@(Find-HomeLabel $device '*DeviceInfoTitle').Count -ne 1){throw 'UU selected device mismatch'}
 $entry=@(Find-HomeLabel '文件传输' '*DesktopButton')
 if($entry.Count -ne 1 -or !$walker.GetParent($entry[0]).Current.IsEnabled){throw 'UU transfer entry unavailable'}
 if(@(Find-Panel).Count -gt 0){throw 'Panel appeared while preparing the transfer'}
 if(@(Find-HomeLabel $device '*DeviceInfoTitle').Count -ne 1){throw 'UU selected device changed'}
 Check-Window
 $script:panelGuard.Arm([string]$device)
 $script:openRequested=$true
 $tile=$walker.GetParent($entry[0])
 $box=$tile.Current.BoundingRectangle
 $labelBox=$entry[0].Current.BoundingRectangle
 if(!$box.IntersectsWith($labelBox) -or $box.Width -lt 20){throw 'UU file button geometry changed'}
 Target-Control $tile
 foreach($i in 1..100){
    Start-Sleep -Milliseconds 300
    $found=@(Find-Panel)
    if($found.Count -gt 1){throw 'Ambiguous transfer windows'}
    if($found.Count -eq 1){
       if($found[0].Current.ProcessId -ne $owner){throw 'Unexpected transfer window owner'}
       $ph=[IntPtr]$found[0].Current.NativeWindowHandle
       $script:ownedPanel=$ph
       $script:ownedProcess=$owner
       if($RestorePanel -and ($script:panelGuard.WasForeground($ph) -or [Quiet]::GetForegroundWindow() -eq $ph)){
           # Some Qt builds expose only the device name before the first show.
           # Pause without sending input. Rebind only the same verified idle panel.
           $script:openingForeground=$true
           $script:openingProtected=$script:panelGuard.BeforeVisible
           $script:openingCount=[Math]::Max(1,$script:panelGuard.ForegroundCount($ph))
           $idlePanel=Wait-IdleFilePanel $found[0] $ph $owner
           $script:openingCount=[Math]::Max($script:openingCount,$script:panelGuard.ForegroundCount($ph))
           if($script:openingCount -gt 1){throw 'UU panel activated repeatedly. No transfer submitted.'}
           $script:panelGuard.Dispose()
           $script:panelGuard=$null
           return $idlePanel
       }
       if([Quiet]::GetForegroundWindow() -eq $ph -or !$script:panelGuard.Healthy){throw 'UU foreground change. No transfer submitted.'}
       $ready=@(Desc $found[0]|Where-Object {$_.Current.ClassName -like '*FileListTableView'})
       if($ready.Count -eq 2){
           Start-Sleep -Milliseconds 650
           if($RestorePanel -and $script:panelGuard.WasForeground($ph)){continue}
           $confirmed=@(Find-Panel)
           if($confirmed.Count -ne 1 -or $confirmed[0].Current.NativeWindowHandle -ne $ph.ToInt64() -or
              $confirmed[0].Current.ProcessId -ne $owner -or $confirmed[0].Current.IsOffscreen -or
              !$script:panelGuard.BindVerifiedPanel($ph)){throw "UU panel protection unavailable. No transfer submitted. matches=$($confirmed.Count) off=$($found[0].Current.IsOffscreen) $($script:panelGuard.Report($ph))"}
           return $found[0]
       }
    }
 }
 throw 'No matching transfer panel after opening. No retry was sent.'
}

function Initialize-UUFilePanel {
param([Parameter(Mandatory=$true)][string]$device,[switch]$OpenIfMissing,[long]$PanelHandle=0,[switch]$RestorePanel,[switch]$HoldExisting)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,WindowsBase
Add-Type -AssemblyName System.Drawing
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class Quiet {
 private static System.Threading.Timer sample;
 private static int n, hits;
 private static IntPtr panel;
 private static int appSamples, appHits;
 private static IntPtr monitored;
 public static void WatchWindow(IntPtr hwnd){
    monitored=hwnd;
    sample=new System.Threading.Timer(_=>{
       IntPtr front=GetForegroundWindow();
       System.Threading.Interlocked.Increment(ref appSamples);
       if(front==monitored && !IsIconic(monitored))System.Threading.Interlocked.Increment(ref appHits);
       if(panel==IntPtr.Zero)return;
       System.Threading.Interlocked.Increment(ref n);
       if(front==panel)System.Threading.Interlocked.Increment(ref hits);
    },null,0,12);
 }
 public static int AppSamples {get{return appSamples;}}
 public static int AppHits {get{return appHits;}}
 public static void Start(IntPtr h){
    monitored=h;
    panel=h;
 }
 public static int Samples {get{return n;}}
 public static int Hits {get{return hits;}}
 [DllImport("user32.dll")]public static extern bool PrintWindow(IntPtr h,IntPtr dc,uint mode);
 [DllImport("user32.dll")]public static extern IntPtr GetForegroundWindow();
 [DllImport("user32.dll")]public static extern bool IsIconic(IntPtr hwnd);
 [DllImport("user32.dll")]public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr mode);
 [DllImport("user32.dll")]public static extern uint GetWindowThreadProcessId(IntPtr hwnd,out uint pid);
 [DllImport("user32.dll")]public static extern bool GetCursorPos(out Point p);
 [DllImport("user32.dll")]public static extern bool ScreenToClient(IntPtr hwnd,ref Point p);
 [DllImport("user32.dll")]public static extern IntPtr SendMessageTimeoutW(IntPtr h,uint msg,IntPtr w,IntPtr l,uint f,uint timeout,out IntPtr r);
 public struct Point { public int X,Y; }
}
'@
[void][Quiet]::SetThreadDpiAwarenessContext([IntPtr](-4))
$ae=[Windows.Automation.AutomationElement]
$walker=[Windows.Automation.TreeWalker]::RawViewWalker
function Desc($e){$e.FindAll([Windows.Automation.TreeScope]::Descendants,[Windows.Automation.Condition]::TrueCondition)}
function Confirm-Target {
 $labels=$a.FindAll([Windows.Automation.TreeScope]::Descendants,[Windows.Automation.PropertyCondition]::new($ae::NameProperty,[string]$device))
 return (@($labels|Where-Object {$walker.GetParent($_).Current.ClassName -like '*RemoteTitleWidget'}).Count -eq 1)
}
$session=(Get-Process -Id $PID).SessionId
$ids=@(Get-Process -Name GameViewer|Where-Object {$_.SessionId -eq $session}|ForEach-Object Id)
if($ids.Count -ne 1){throw 'Require one UU desktop client in this session'}
function Get-UURoots {
 $ae::RootElement.FindAll([Windows.Automation.TreeScope]::Children,[Windows.Automation.Condition]::TrueCondition)|Where-Object {$_.Current.ProcessId -in $ids}
}
function Find-Panel {
 foreach($a in (Get-UURoots)){
  if($a.Current.ClassName -like '*FileTransferMainWindow' -and (Confirm-Target)){$a}
 }
}
if($HoldExisting){$script:panelGuard=$null}
try {
$before=[Quiet]::GetForegroundWindow()
$panel=@(Find-Panel)
if($PanelHandle){
 if($OpenIfMissing -or $panel.Count -ne 1 -or $panel[0].Current.NativeWindowHandle -ne $PanelHandle){throw 'Requested transfer panel does not match. Preserved.'}
}
if($HoldExisting -and !$panel.Count){
 [Console]::WriteLine('NONE')
 return
}
if(($OpenIfMissing -or $HoldExisting) -and $panel.Count -eq 1){
 $PanelHandle=$panel[0].Current.NativeWindowHandle
 if(!$PanelHandle){throw 'Existing transfer panel has no handle. Preserved.'}
}
$panelAction='inspect'
if(!$panel.Count -and $OpenIfMissing){
 $script:restoreGuard=$null
 try{$panel=@(Open-TransferPanel)}
 finally{if($script:restoreGuard){$script:restoreGuard.Dispose();$script:restoreGuard=$null}}
 $panelAction='opened'
 if($script:openingForeground){
    $PanelHandle=$script:ownedPanel.ToInt64()
    $panelAction='bound'
    [Quiet]::Start($script:ownedPanel)
 }
}
if($panel.Count -ne 1){throw 'One matching transfer window required'}
$a=$panel[0]
$h=[IntPtr]$a.Current.NativeWindowHandle
if($panelAction -eq 'inspect'){[Quiet]::WatchWindow($h)}
if($PanelHandle){$panelAction='bound'}
$all=@(Desc $a)
$edits=@($all|Where-Object {$_.Current.ClassName -eq 'QLineEdit'} |Sort-Object {$_.Current.BoundingRectangle.X})
$tables=@($all|Where-Object {$_.Current.ClassName -like '*FileListTableView'} |Sort-Object {$_.Current.BoundingRectangle.X})
$queue=@($all|Where-Object {$_.Current.ClassName -like '*TransferListTableView'})
$buttons=@($all|Where-Object {$_.Current.AutomationId -match '(^|\.)sendBtn$'} |Sort-Object {$_.Current.BoundingRectangle.X})
if($edits.Count -ne 2 -or $tables.Count -ne 2 -or $queue.Count -ne 1 -or $buttons.Count -ne 2){throw 'control count mismatch'}
$grids=@($tables|ForEach-Object {$_.GetCurrentPattern([Windows.Automation.GridPattern]::Pattern)})
$jobs=$queue[0].GetCurrentPattern([Windows.Automation.GridPattern]::Pattern)
if($PanelHandle){
 if(!(Confirm-BridgeQueue $jobs)){throw 'Requested panel has other tasks. Preserved.'}
 if([Quiet]::GetForegroundWindow() -eq $h -or [Quiet]::AppHits -or !$a.Current.IsEnabled -or
    ([Quiet]::IsIconic($h) -and !$RestorePanel) -or !(Confirm-Target)){throw 'Requested panel must be in the background'}
 if(!('PanelGuard' -as [type])){Add-Type -Path (Join-Path $PSScriptRoot 'PanelGuard.cs')}
 $script:panelGuard=[PanelGuard]::new($h,[uint32]$a.Current.ProcessId,'文件传输',$true)
 $script:panelGuard.Arm()
 if($RestorePanel -and [Quiet]::IsIconic($h)){
  if(!(Confirm-Target) -or !(Confirm-BridgeQueue $jobs)){throw 'Requested panel changed'}
  $script:panelGuard.RestoreBoundPanel()
  Start-Sleep -Milliseconds 850
  if([Quiet]::IsIconic($h) -or !$script:panelGuard.Protects($h)){throw 'Requested panel did not restore in background'}
  $edits=@($edits | Sort-Object {$_.Current.BoundingRectangle.X})
  $tables=@($tables | Sort-Object {$_.Current.BoundingRectangle.X})
  $buttons=@($buttons | Sort-Object {$_.Current.BoundingRectangle.X})
  $grids=@($tables|ForEach-Object {$_.GetCurrentPattern([Windows.Automation.GridPattern]::Pattern)})
 }
}
function Read-PathBox($i){$edits[$i].GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern).Current.Value}
function Check-Window {
 [uint32]$pidNow=0
 [void][Quiet]::GetWindowThreadProcessId($h,[ref]$pidNow)
 if($pidNow -notin $ids -or $a.Current.NativeWindowHandle -ne $h.ToInt64() -or
    $a.Current.ClassName -notlike '*FileTransferMainWindow' -or !$a.Current.IsEnabled -or
    $a.Current.IsOffscreen -or [Quiet]::AppHits){throw 'Transfer window changed or became active'}
 if($script:panelGuard -and (!$script:panelGuard.Protects($h) -or [Quiet]::AppHits)){throw 'Background protection interrupted'}
 if([Quiet]::Hits -gt 0 -or [Quiet]::GetForegroundWindow() -eq $h -or [Quiet]::IsIconic($h) -or !(Confirm-Target)){throw 'Panel must be open, in background, and match the device'}
}
if($HoldExisting){
 if(!$PanelHandle -or !$script:panelGuard){throw 'No verified file panel'}
 Check-Window
 $script:panelGuard.LowerBoundPanel()
 [Console]::WriteLine('HELD '+$h.ToInt64())
 [void][Console]::ReadLine()
 [Console]::WriteLine('EVENTS '+$script:panelGuard.Activations)
 Check-Window
}
} finally {
 if($HoldExisting -and $script:panelGuard){$script:panelGuard.Dispose()}
}
}

# Each call runs in a fresh PowerShell host. No paths or device names are
# interpolated into commands. The parent supplies them as environment data.
function Watch-UUFilePanel {
    Initialize-UUFilePanel -device $env:UU_BRIDGE_DEVICE -RestorePanel -HoldExisting
}

function Invoke-UUFileTransfer {
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$cfg=$env:UU_BRIDGE_TASK|ConvertFrom-Json
if($cfg.job -cnotmatch '^[0-9a-f]{32}$' -or !$cfg.device -or $cfg.direction -notin 'push','pull'){throw 'invalid job'}
$script:ownedPanel=[IntPtr]::Zero
$script:openRequested=$false
$script:homeRestored=$false
$script:homeKeptMinimized=$false
$script:openingForeground=$false
$script:openingProtected=$false
$script:openingCount=0
$script:panelGuard=$null
function Invoke-Transfer {
Check-Window
[Quiet]::Start($h)
$from=if($cfg.direction -eq 'push'){0}else{1}
$to=1-$from
$wire='uuf-'+$cfg.job+'.zip'
$sendbtn=$buttons[$from]
$kind=@('*LocalTitleWidget','*RemoteTitleWidget')[$from]
$source=$grids[$from]
$dest=$grids[$to]
if(!(($cfg.source).EndsWith('\uuf-out-'+$cfg.job)) -or !(($cfg.receive).EndsWith('\uuf-in-'+$cfg.job))){throw 'staging mismatch'}
function Confirm-Staging {
 Check-Window
 if($panelAction -eq 'bound' -and !(Confirm-BridgeQueue $jobs)){throw 'Requested panel queue changed'}
 if((Read-PathBox $from).TrimEnd('\') -ine $cfg.source -or (Read-PathBox $to).TrimEnd('\') -ine $cfg.receive){throw 'directory changed'}
 if($source.Current.RowCount -ne 1 -or $source.GetItem(0,0).Current.Name -cne $wire -or $dest.Current.RowCount -ne 0){throw 'unexpected staged items'}
 if($walker.GetParent($sendbtn).Current.ClassName -notlike $kind){throw 'send direction mismatch'}
}
function Confirm-Selection {
 Confirm-Staging
 if((Read-Indicator $cell $width) -lt 16 -or (Read-Indicator $sendbtn) -lt 95){throw 'not selected'}
}
Set-Directory $to $cfg.receive
Set-Directory $from $cfg.source
foreach($i in 1..35){
 if($source.Current.RowCount -eq 1 -and $source.GetItem(0,0).Current.Name -ceq $wire -and $dest.Current.RowCount -eq 0){break}
 Start-Sleep -Milliseconds 250
}
Confirm-Staging
$cell=$source.GetItem(0,0)
$width=[int]($cell.Current.BoundingRectangle.Height*0.83)
if((Read-Indicator $cell $width) -gt 8 -or (Read-Indicator $sendbtn) -gt 20){throw 'unexpected initial selection'}
Target-Control $cell ([int]($cell.Current.BoundingRectangle.Height*0.5))
Start-Sleep -Milliseconds 250
Confirm-Selection
[Console]::WriteLine('READY '+$cfg.job)
if([Console]::ReadLine() -cne 'SEND'){throw 'send authorization missing'}
Confirm-Selection
$clock=[Diagnostics.Stopwatch]::StartNew()
Target-Control $sendbtn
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
   [pscustomobject]@{job=$cfg.job;state=$status;seconds=$seconds;panelAction=$panelAction;homeRestored=$script:homeRestored;homeKeptMinimized=$script:homeKeptMinimized;openingForeground=$script:openingForeground;foregroundSame=($before -eq [Quiet]::GetForegroundWindow());foregroundChanges=[int]$script:changed;cursorChanges=[int]$script:delta;panelForegroundSamples=[Quiet]::Hits;foregroundSamples=[Quiet]::Samples;uuForegroundSamples=[Quiet]::AppHits;uuSamples=[Quiet]::AppSamples;uuActivationEvents=$script:panelGuard.Activations;openingActivationEvents=$script:openingCount;newPanel=$script:openRequested;guardBeforeVisible=($script:panelGuard.BeforeVisible -or $script:openingProtected)}|ConvertTo-Json -Compress
   return
  }
  if($status -match '失败|取消|异常|错误|^([5-9]|[1-9][0-9]+)$'){throw "Unexpected UU transfer status $status"}
 }elseif($clock.Elapsed.TotalSeconds -gt 12){throw 'No matching job. Review UU queue before retry.'}
 Start-Sleep -Milliseconds 90
}
throw 'UU timeout. Check queue before retry.'
}

function Close-OwnedPanel {
 if($script:openingForeground -or $panelAction -eq 'bound' -or $cfg.panelHandle -or ($cfg.preserve -and $script:ownedPanel -ne [IntPtr]::Zero)){return 'preserved'}
 if($script:ownedPanel -eq [IntPtr]::Zero){
    if($script:openRequested){return 'unconfirmed'}
    return 'not-opened'
 }
 $h=$script:ownedPanel
 $a=$ae::FromHandle($h)
 if($a.Current.ProcessId -ne $script:ownedProcess -or $a.Current.ClassName -notlike '*FileTransferMainWindow' -or !(Confirm-Target)){return 'unconfirmed'}
 if([Quiet]::AppHits -or $script:panelGuard.Activations -or [Quiet]::IsIconic($h)){return 'preserved'}
 $q=@(Desc $a|Where-Object {$_.Current.ClassName -like '*TransferListTableView'})
 if($q.Count -ne 1){return 'unconfirmed'}
 $grid=$q[0].GetCurrentPattern([Windows.Automation.GridPattern]::Pattern)
 $count=$grid.Current.RowCount
 # UU reloads earlier jobs for this device even on a newly opened panel.
 if(!(Confirm-BridgeQueue $grid)){return 'busy'}
 $ours=$false
 for($i=0;$i -lt $count;$i++){
    if($grid.GetItem($i,0).Current.Name -ceq ('uuf-'+$cfg.job+'.zip')){$ours=$true}
 }
 if($count -and !$ours){return 'preserved'}
 [uint32]$ownerId=0
 [void][Quiet]::GetWindowThreadProcessId($h,[ref]$ownerId)
 if($ownerId -ne $script:ownedProcess -or $grid.Current.RowCount -ne $count -or
    [Quiet]::Hits -or [Quiet]::GetForegroundWindow() -eq $h -or !$a.Current.IsEnabled){return 'preserved'}
 $res=[IntPtr]::Zero
 if(![Quiet]::SendMessageTimeoutW($h,16,[IntPtr]::Zero,[IntPtr]::Zero,2,2000,[ref]$res)){return 'unconfirmed'}
 foreach($i in 1..25){
    Start-Sleep -Milliseconds 120
    if(@(Find-Panel).Count -eq 0){return 'closed'}
 }
 return 'unconfirmed'
}

try {
 if($cfg.panelHandle){
   . Initialize-UUFilePanel -device $cfg.device -PanelHandle $cfg.panelHandle -RestorePanel:([bool]$cfg.restorePanel)
 }else{
   . Initialize-UUFilePanel -device $cfg.device -OpenIfMissing -RestorePanel:([bool]$cfg.restorePanel)
 }
 Invoke-Transfer
} catch {
 $why=$_.Exception.Message
 if($why -match '^(UU |path clearing failed|Requested |Transfer window|control |unexpected |value rejected|panel |One |Target device|not selected|Existing transfer|staging mismatch|directory changed|No matching|bad position|Background protection)'){
    [Console]::Error.WriteLine("PANEL_REASON=$why")
 }
 throw
} finally {
 try {$release=Close-OwnedPanel} catch {$release='unconfirmed'}
 if($script:panelGuard){
    [Console]::Error.WriteLine("UU_ACTIVATIONS=$($script:panelGuard.Activations)")
    $script:panelGuard.Dispose()
 }
 [Console]::Error.WriteLine('PANEL_RELEASE='+$release)
}
}

Export-ModuleMember -Function Watch-UUFilePanel,Invoke-UUFileTransfer
