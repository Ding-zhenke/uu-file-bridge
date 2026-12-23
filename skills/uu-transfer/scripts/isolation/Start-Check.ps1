# Local diagnostic only. No administrative prompt without -Activate.
param([switch]$Activate)
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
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
    if($hash -ne '378d65576f7161dc3554a2c0c9f7d997c4e53e38bfdf5c2dbb38e5c915c2d369'){throw 'Unexpected WFP source'}
    & $compiler /nologo /noconfig /platform:x64 /target:exe "/out:$helper" $src | Out-Null
    if($LASTEXITCODE -ne 0){throw 'Local WFP build failed'}
    $binaryLock=[IO.File]::OpenRead($helper)
    & $helper --check $bin $ports | Out-Null
    if($LASTEXITCODE -ne 0){throw 'WFP layout check failed'}
    if(!$Activate){[Console]::WriteLine('CHECKED');return}
    $ready=[Threading.EventWaitHandle]::new($false,[Threading.EventResetMode]::ManualReset,"$tag-ready")
    $end=[Threading.EventWaitHandle]::new($false,[Threading.EventResetMode]::ManualReset,"$tag-end")
    $argLine='--hold "'+$bin+'" '+$ports+' '+($tag.Split('-')[-1])
    $proc=Start-Process -FilePath $helper -ArgumentList $argLine -WorkingDirectory ([Environment]::SystemDirectory) -WindowStyle Hidden -Verb RunAs -PassThru
    foreach($i in 1..60){
        if($ready.WaitOne(250)){break}
        if($proc.HasExited){break}
    }
    if(!$ready.WaitOne(0) -or $proc.HasExited){throw 'Temporary filters unavailable'}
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
