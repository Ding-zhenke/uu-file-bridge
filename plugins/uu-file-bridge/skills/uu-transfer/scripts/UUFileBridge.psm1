function Invoke-UUBridge {
# Invoke the bridge using a per-user runtime. Leave PATH and the user's Python untouched.
$ErrorActionPreference='Stop'
$runtime=Join-Path $env:LOCALAPPDATA 'UUFileBridge\runtime'
$python=Join-Path $runtime 'Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) {
    $candidates=@("$HOME\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe")
    $candidates+=@(Get-Command python.exe,python3.exe -All -CommandType Application -ErrorAction SilentlyContinue | ForEach-Object Source)
    foreach($exe in $candidates) {
        if ($exe -match 'WindowsApps' -or !(Test-Path -LiteralPath $exe -PathType Leaf)){continue}
        if ((& $exe -I -c 'import sys,venv;print(int(sys.version_info >= (3,9) and sys.maxsize>2**32))') -ne '1'){continue}
        & $exe -I -m venv $runtime
        if (!$LASTEXITCODE){break}
    }
}
if (!(Test-Path -LiteralPath $python)){throw 'Python 3.9+ x64 with venv is required. Install Codex primary runtime or Python.'}
$probe='import importlib.util as u;print(int(all(u.find_spec(x) for x in (''psutil'',''winpty''))))'
if ((& $python -I -c $probe) -ne '1'){
    & $python -I -m pip install --disable-pip-version-check --only-binary=:all: -r "$PSScriptRoot\..\..\..\requirements.txt"
    if ($LASTEXITCODE){throw 'Dependency installation failed. No UU job was submitted.'}
}
& $python -E -s -B "$PSScriptRoot\bridge.py" @args
}

Export-ModuleMember -Function Invoke-UUBridge
