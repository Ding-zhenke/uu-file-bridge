param([Parameter(Mandatory=$true)][string]$device,[switch]$OpenIfMissing)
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
 public static void WatchApp(uint process){
    sample=new System.Threading.Timer(_=>{
       IntPtr front=GetForegroundWindow();
       uint owner;
       GetWindowThreadProcessId(front,out owner);
       System.Threading.Interlocked.Increment(ref appSamples);
       if(owner==process)System.Threading.Interlocked.Increment(ref appHits);
       if(panel==IntPtr.Zero)return;
       System.Threading.Interlocked.Increment(ref n);
       if(front==panel)System.Threading.Interlocked.Increment(ref hits);
    },null,0,12);
 }
 public static int AppSamples {get{return appSamples;}}
 public static int AppHits {get{return appHits;}}
 public static void Start(IntPtr h){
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
$before=[Quiet]::GetForegroundWindow()
$panel=@(Find-Panel)
if($OpenIfMissing -and $panel.Count){throw 'Existing transfer panel belongs to another task. Preserved.'}
$panelAction='inspect'
if(!$panel.Count -and $OpenIfMissing){
 . "$PSScriptRoot\open.ps1"
 $panel=@(Open-TransferPanel)
 $panelAction='opened'
}
if($panel.Count -ne 1){throw 'One matching transfer window required'}
$a=$panel[0]
if($panelAction -eq 'inspect'){[Quiet]::WatchApp($a.Current.ProcessId)}
$h=[IntPtr]$a.Current.NativeWindowHandle
$all=@(Desc $a)
$edits=@($all|Where-Object {$_.Current.ClassName -eq 'QLineEdit'} |Sort-Object {$_.Current.BoundingRectangle.X})
$tables=@($all|Where-Object {$_.Current.ClassName -like '*FileListTableView'} |Sort-Object {$_.Current.BoundingRectangle.X})
$queue=@($all|Where-Object {$_.Current.ClassName -like '*TransferListTableView'})
$buttons=@($all|Where-Object {$_.Current.AutomationId -match '(^|\.)sendBtn$'} |Sort-Object {$_.Current.BoundingRectangle.X})
if($edits.Count -ne 2 -or $tables.Count -ne 2 -or $queue.Count -ne 1 -or $buttons.Count -ne 2){throw 'control count mismatch'}
$grids=@($tables|ForEach-Object {$_.GetCurrentPattern([Windows.Automation.GridPattern]::Pattern)})
$jobs=$queue[0].GetCurrentPattern([Windows.Automation.GridPattern]::Pattern)
function Read-PathBox($i){$edits[$i].GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern).Current.Value}
function Check-Window {
 if($script:panelGuard -and (!$script:panelGuard.Protects($h) -or [Quiet]::AppHits)){throw 'Background protection interrupted'}
 if([Quiet]::Hits -gt 0 -or [Quiet]::GetForegroundWindow() -eq $h -or [Quiet]::IsIconic($h) -or !(Confirm-Target)){throw 'Panel must be open, in background, and match the device'}
}
function State {
 "fg=$([Quiet]::GetForegroundWindow() -eq $h) minimized=$([Quiet]::IsIconic($h)) queue=$($jobs.Current.RowCount)"
 foreach($i in 0,1){
 $path=Read-PathBox $i
 if($path -notmatch '\\uuf-(out|in)-[0-9a-f]+|\\uubg-'){$path='(other)'}
 $n=$grids[$i].Current.RowCount
 $name=if($n){$grids[$i].GetItem(0,0).Current.Name}else{''}
 if($name -notmatch '^uuf-|^uubg-'){$name='(other)'}
 "$i $path rows=$n first=$name editFocused=$($edits[$i].Current.HasKeyboardFocus) btnEnabled=$($buttons[$i].Current.IsEnabled) button=$($buttons[$i].Current.ClassName)"
 }
}
if($MyInvocation.InvocationName -ne '.'){State}
