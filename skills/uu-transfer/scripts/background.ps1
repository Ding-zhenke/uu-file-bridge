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
. "$PSScriptRoot\panel.ps1"
. "$PSScriptRoot\colors.ps1"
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
 . "$PSScriptRoot\queue.ps1"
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
   . "$PSScriptRoot\read.ps1" -device $cfg.device -PanelHandle $cfg.panelHandle -RestorePanel:([bool]$cfg.restorePanel)
 }else{
   . "$PSScriptRoot\read.ps1" -device $cfg.device -OpenIfMissing -RestorePanel:([bool]$cfg.restorePanel)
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
