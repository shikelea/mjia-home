# Local Python/QML distribution. Never invokes Nuitka/MSVC or Git remotes.
[CmdletBinding()]
param([string]$Python = '', [string]$Wheelhouse = '', [switch]$SkipInstall)
$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$BuildLock = $null
Push-Location $Root
try {
    [IO.Directory]::CreateDirectory((Join-Path $Root '.tmp')) | Out-Null
    $BuildLock = [IO.File]::Open((Join-Path $Root '.tmp\portable-build.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    if (-not $Python) {
        if (Test-Path -LiteralPath (Join-Path $Root '.venv\Scripts\python.exe')) {
            $Python = Join-Path $Root '.venv\Scripts\python.exe'
        } else {
            $Python = (& py -3.13 -c 'import sys; print(sys.executable)' | Select-Object -Last 1)
            if ($LASTEXITCODE -ne 0) { throw 'Install Windows x64 Python 3.13, or pass -Python <path>.' }
        }
    }
    & $Python -c "import sys,struct; assert sys.platform=='win32' and sys.version_info[:2]==(3,13) and struct.calcsize('P')==8, 'Windows x64 Python 3.13 is required'"
    if ($LASTEXITCODE -ne 0) { throw 'Unsupported Python interpreter.' }
    $Environment = Join-Path $Root '.tmp\portable-venv'
    $Builder = Join-Path $Environment 'Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $Builder)) {
        if ($SkipInstall) { throw 'No portable build environment. Run without -SkipInstall first.' }
        & $Python -m venv $Environment
        if ($LASTEXITCODE -ne 0) { throw 'Could not create isolated packaging environment.' }
    }
    if (-not $SkipInstall) {
        $PipArgs = @('-m', 'pip', 'install', '--disable-pip-version-check', '--index-url', 'https://pypi.org/simple',
                     '--only-binary=:all:', '--timeout', '30', '--retries', '1',
                     '-r', 'requirements/runtime.lock', '-r', 'requirements/portable.lock')
        if (Test-Path -LiteralPath (Join-Path $Root '.wheels')) { $PipArgs += @('--find-links', '.wheels') }
        if ($Wheelhouse) {
            $PipArgs += @('--no-index', '--find-links', (Resolve-Path -LiteralPath $Wheelhouse).Path)
        }
        & $Builder @PipArgs
        if ($LASTEXITCODE -ne 0) { throw 'Could not install locked binary wheels; no compiler fallback is allowed.' }
    }
    & $Builder -m pip check
    if ($LASTEXITCODE -ne 0) { throw 'Packaging dependency check failed.' }
    & $Builder -X utf8 -m tools.portable_distribution
    if ($LASTEXITCODE -ne 0) { throw 'Portable packaging/verification failed. See .tmp/portable for evidence.' }
} finally {
    if ($BuildLock) { $BuildLock.Dispose() }
    Pop-Location
}
