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
 . "$PSScriptRoot\panel.ps1"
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
