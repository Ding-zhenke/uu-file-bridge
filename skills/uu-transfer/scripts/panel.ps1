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
