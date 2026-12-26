function Start-UUCheck {
# Elevation is limited to explicit installation or an explicit temporary diagnostic.
param([switch]$Activate,[ValidateSet('Diagnostic','Install','Remove','Verify')][string]$Policy='Diagnostic',[switch]$ConfirmInstall)
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
if($Activate -and $Policy -ne 'Diagnostic'){throw 'Conflicting actions'}
if($ConfirmInstall -and $Policy -ne 'Install'){throw 'Expected explicit install'}
if(!$ConfirmInstall -and $Policy -in 'Install','Remove'){
    $principal=[Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
    if(!$principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)){throw 'Run setup in an administrator terminal'}
}
if($Policy -ne 'Remove'){
$cfg=$env:UU_ROUTE_CONFIG|ConvertFrom-Json
$ports=[string]$cfg.ports
if($ports -notmatch '^\d{4,5}(,\d{4,5}){0,2}$'){throw 'Invalid local ports'}
$session=(Get-Process -Id $PID).SessionId
$apps=@(Get-Process -Name GameViewer | Where-Object {$_.SessionId -eq $session})
if($apps.Count -ne 1 -or !$apps[0].Path){throw 'Open one UU desktop client in this session'}
$bin=Split-Path -Parent $apps[0].Path
if($bin -ne $cfg.bin -or [IO.Path]::GetFileName($bin) -ne 'bin'){throw 'UU installation changed'}
foreach($name in 'GameViewer.exe','GameViewerServer.exe','GameViewerHealthd.exe','GameViewerService.exe','GameViewerLauncher.exe','uuyc-cli.exe','uuyc-mux.exe'){
    $file=Join-Path $bin $name
    $sig=Get-AuthenticodeSignature -LiteralPath $file
    if($sig.Status -ne 'Valid' -or $sig.SignerCertificate.GetNameInfo('SimpleName',$false) -cne 'NetEase (Hangzhou) Network Co., Ltd'){throw 'Unverified UU binary'}
}
}
$src=Join-Path $PSScriptRoot 'UUIsolation.cs'
$compiler=Join-Path ([Environment]::GetFolderPath('Windows')) 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$tag='Local\UUCheck-'+[guid]::NewGuid().ToString('N')
$work=Join-Path ([IO.Path]::GetTempPath()) ('uuf-wfp-'+[Guid]::NewGuid().ToString('N'))
$helper=Join-Path $work 'UUIsolation.exe'
$proc=$null
$ready=$null
$end=$null
$sourceLock=$null
$binaryLock=$null
[void](New-Item -ItemType Directory -Path $work -ErrorAction Stop)
try {
    $sourceLock=[IO.File]::OpenRead($src)
    $h=[Security.Cryptography.SHA256]::Create()
    try {
        $hash=[BitConverter]::ToString($h.ComputeHash([Text.Encoding]::UTF8.GetBytes([IO.File]::ReadAllText($src).Replace([string][char]13,'')))).Replace('-','')
    } finally {$h.Dispose()}
    if($hash -ne '153cb3ed8e0b5a9e021a3f0bf9d696b12ab965b390593576d9e060be7051d810'){throw 'Unexpected WFP source'}
    & $compiler /nologo /noconfig /r:System.dll /platform:x64 /target:exe "/out:$helper" $src | Out-Null
    if($LASTEXITCODE -ne 0){throw 'Local WFP build failed'}
    $binaryLock=[IO.File]::OpenRead($helper)
    if($Policy -eq 'Remove'){
        & $helper --remove | Out-Null
        if($LASTEXITCODE -ne 0){throw 'Rule removal failed'}
        [Console]::WriteLine('REMOVED');return
    }
    & $helper --check $bin $ports | Out-Null
    if($LASTEXITCODE -ne 0){throw 'WFP layout check failed'}
    if($Policy -eq 'Diagnostic'){
        if(!$Activate){[Console]::WriteLine('CHECKED');return}
    }
    if($Policy -eq 'Install'){
        if($ConfirmInstall){
            $installer=Start-Process -FilePath $helper -ArgumentList ('--install "'+$bin+'" '+$ports) -WorkingDirectory ([Environment]::SystemDirectory) -WindowStyle Hidden -Verb RunAs -PassThru -Wait
            $code=$installer.ExitCode
        }else{
            & $helper --install $bin $ports | Out-Null
            $code=$LASTEXITCODE
        }
        if($code -ne 0){[Console]::WriteLine("FAILED $code");throw 'Rule setup failed'}
        [Console]::WriteLine('INSTALLED');return
    }
    $ready=[Threading.EventWaitHandle]::new($false,[Threading.EventResetMode]::ManualReset,"$tag-ready")
    $end=[Threading.EventWaitHandle]::new($false,[Threading.EventResetMode]::ManualReset,"$tag-end")
    $argLine='--hold "'+$bin+'" '+$ports+' '+($tag.Split('-')[-1])
    if($Policy -eq 'Verify'){
        $argLine='--verify "'+$bin+'" '+$ports+' '+($tag.Split('-')[-1])+' '+$PID
        $proc=Start-Process -FilePath $helper -ArgumentList $argLine -WorkingDirectory ([Environment]::SystemDirectory) -WindowStyle Hidden -PassThru
    }else{
        $proc=Start-Process -FilePath $helper -ArgumentList $argLine -WorkingDirectory ([Environment]::SystemDirectory) -WindowStyle Hidden -Verb RunAs -PassThru
    }
    foreach($i in 1..60){
        if($ready.WaitOne(250)){break}
        if($proc.HasExited){break}
    }
    if(!$ready.WaitOne(0) -or $proc.HasExited){throw 'Filters unavailable'}
    [Console]::WriteLine("ACTIVE $($proc.Id)")
    [void][Console]::ReadLine()
} finally {
    if($end){[void]$end.Set()}
    if($proc -and !$proc.WaitForExit(8000)){throw 'WFP helper still active until the three-minute limit'}
    if($ready){$ready.Dispose()}
    if($end){$end.Dispose()}
    if($binaryLock){$binaryLock.Dispose()}
    if($sourceLock){$sourceLock.Dispose()}
    if(Test-Path -LiteralPath $helper){Remove-Item -LiteralPath $helper -Force}
    if(Test-Path -LiteralPath $work){[IO.Directory]::Delete($work,$false)}
}
if($proc -and $proc.ExitCode -ne 0){throw 'WFP helper returned an error'}
[Console]::WriteLine('CLOSED')
}

Export-ModuleMember -Function Start-UUCheck
