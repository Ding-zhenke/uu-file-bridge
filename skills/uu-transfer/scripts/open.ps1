# Only use a uniquely identified UU window. Never activate it or generate system input.
function Find-HomeLabel([string]$text,[string]$parentClass) {
 $match=[Windows.Automation.PropertyCondition]::new($ae::NameProperty,$text)
 $a.FindAll([Windows.Automation.TreeScope]::Descendants,$match)|Where-Object {
  $_.Current.Name -ceq $text -and !$_.Current.IsOffscreen -and
   $walker.GetParent($_).Current.ClassName -like $parentClass
 }
}
function Open-TransferPanel {
 $mainWindows=@(Get-UURoots|Where-Object {$_.Current.ClassName -like '*HomePageMainWindow'})
 if($mainWindows.Count -ne 1){throw 'One logged-in UU main window is required'}
 $a=$mainWindows[0]
 $h=[IntPtr]$a.Current.NativeWindowHandle
 $owner=$a.Current.ProcessId
 Add-Type -Path (Join-Path $PSScriptRoot 'PanelGuard.cs')
 $script:panelGuard=[PanelGuard]::new($h,[uint32]$owner,'文件传输')
 [Quiet]::WatchWindow($h)
 . "$PSScriptRoot\panel.ps1"
 function Check-Window {
    [uint32]$current=0
    [void][Quiet]::GetWindowThreadProcessId($h,[ref]$current)
    if(!$script:panelGuard.Healthy -or [Quiet]::AppHits -or $current -ne $owner -or $a.Current.ClassName -notlike '*HomePageMainWindow' -or
       [Quiet]::GetForegroundWindow() -eq $h -or [Quiet]::IsIconic($h) -or !$a.Current.IsEnabled){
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
 $script:panelGuard.Arm()
 $script:openRequested=$true
 Target-Control $entry[0]
 foreach($i in 1..100){
    Start-Sleep -Milliseconds 300
    $found=@(Find-Panel)
    if($found.Count -gt 1){throw 'Ambiguous transfer windows'}
    if($found.Count -eq 1){
       if($found[0].Current.ProcessId -ne $owner){throw 'Unexpected transfer window owner'}
       $ph=[IntPtr]$found[0].Current.NativeWindowHandle
       $script:ownedPanel=$ph
       $script:ownedProcess=$owner
       if([Quiet]::GetForegroundWindow() -eq $ph -or !$script:panelGuard.Healthy){throw 'UU foreground change. No transfer submitted.'}
       $ready=@(Desc $found[0]|Where-Object {$_.Current.ClassName -like '*FileListTableView'})
       if($ready.Count -eq 2){
           Start-Sleep -Milliseconds 650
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
