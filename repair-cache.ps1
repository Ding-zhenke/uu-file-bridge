# Run only after Codex registered the Git marketplace but Windows blocked activation.
$ErrorActionPreference = 'Stop'
$base = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$market = 'uu-file-bridge-local'
$source = Join-Path $base ".tmp\marketplaces\$market"
$gitUrl = 'https://github.com/Ding-zhenke/uu-file-bridge.git'
$rev = git -C $source rev-parse HEAD
if ($LASTEXITCODE -or !$rev) { throw 'Missing marketplace checkout' }
$head = git ls-remote $gitUrl refs/heads/main
if ($LASTEXITCODE -or !$head -or ($head -split '\s+')[0] -ne $rev) { throw 'Refresh the official marketplace first' }
$changes = git -C $source status --porcelain --untracked-files=no
if ($LASTEXITCODE -or $changes) { throw 'Modified marketplace checkout' }
$meta = Get-Content -Raw -Encoding UTF8 "$source\.codex-plugin\plugin.json" | ConvertFrom-Json
if ($meta.name -ne 'uu-file-bridge' -or $meta.version -notmatch '^\d+\.\d+\.\d+$') { throw 'Unexpected plugin' }
$target = Join-Path $base "plugins\cache\$market\uu-file-bridge\$($meta.version)"
$files = git -C $source -c core.quotepath=false ls-files
if ($LASTEXITCODE -or !$files) { throw 'Missing tracked files' }
foreach ($file in $files) {
    if ($file -match '(^/|:|(^|/)\.\.(/|$))') { throw 'Unsafe path' }
    $from = Join-Path $source $file
    $to = Join-Path $target $file
    foreach ($path in @($from,$to)) {
        $p = $path
        while ($p -and $p -ne $base) {
            if ((Test-Path -LiteralPath $p) -and ((Get-Item -Force -LiteralPath $p).Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Unexpected link' }
            $p = Split-Path $p -Parent
        }
    }
    if (!(Test-Path -LiteralPath $to)) {
        [IO.Directory]::CreateDirectory((Split-Path $to -Parent)) | Out-Null
        [IO.File]::Copy($from,$to,$false)
    }
    if ((Get-FileHash -LiteralPath $from).Hash -ne (Get-FileHash -LiteralPath $to).Hash) { throw "Cache conflict: $file" }
}
$installed = (codex plugin list -m $market --json | ConvertFrom-Json).installed | Where-Object pluginId -eq "uu-file-bridge@$market"
if (!$installed -or $installed.version -ne $meta.version -or !$installed.enabled) {
    throw 'Cache verified. Enable UU File Bridge in Codex and recheck the installed version.'
}
$installed | Select-Object pluginId,version,enabled
