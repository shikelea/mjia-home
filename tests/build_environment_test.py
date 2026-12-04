"""Exercise Windows build discovery without installing tools or using app data."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


SCRIPT = r'''
param([string]$Repository, [string]$Python)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
. (Join-Path $Repository 'tools\windows_build_env.ps1')

function Assert-True($Condition, [string]$Message) {
    if (-not $Condition) { throw $Message }
}
function Write-FixtureFile([string]$Path, [string]$Text = '') {
    [IO.Directory]::CreateDirectory((Split-Path -Parent $Path)) | Out-Null
    [IO.File]::WriteAllText($Path, $Text)
}
function Add-Toolset([string]$Root, [string]$Version) {
    Write-FixtureFile (Join-Path $Root 'VC\Auxiliary\Build\vcvars64.bat')
    foreach ($relative in @('bin\Hostx64\x64\cl.exe', 'bin\Hostx64\x64\link.exe',
                            'include\vcruntime.h', 'lib\x64\libcmt.lib')) {
        Write-FixtureFile (Join-Path $Root "VC\Tools\MSVC\$Version\$relative")
    }
}
function Add-Sdk([string]$Root, [string]$Version) {
    foreach ($relative in @("Include\$Version\shared\sdkddkver.h",
            "Include\$Version\um\Windows.h", "Include\$Version\ucrt\stdlib.h",
            "Lib\$Version\um\x64\kernel32.lib", "Lib\$Version\ucrt\x64\ucrt.lib",
            "bin\$Version\x64\rc.exe", "bin\$Version\x64\mt.exe")) {
        Write-FixtureFile (Join-Path $Root $relative)
    }
}

$oldVs = Join-Path $PSScriptRoot 'old VS'
$newVs = Join-Path $PSScriptRoot '中文 VS & tools'
$noCppVs = Join-Path $PSScriptRoot 'VS without C++'
Add-Toolset $oldVs '14.29.30133'
Add-Toolset $newVs '14.30.30705'
Add-Toolset $newVs '14.44.35207'
Add-Toolset $newVs '14.50.1'
# A newer incomplete toolset must not hide a usable older installation.
Remove-Item -LiteralPath (Join-Path $newVs 'VC\Tools\MSVC\14.50.1\include\vcruntime.h')
$toolchain = Find-MiHomeMsvcToolchain -InstallationRoots @($oldVs, $noCppVs, $newVs, $newVs)
Assert-True ($toolchain.Version -eq [version]'14.44.35207') 'wrong MSVC selection'
$caught = $false
try { Find-MiHomeMsvcToolchain -InstallationRoots @($oldVs, $noCppVs) | Out-Null }
catch { $caught = $_.Exception.Message -like '*14.30*x64*14.29.30133*' }
Assert-True $caught 'old MSVC did not produce an actionable failure'
$caught = $false
try { Find-MiHomeMsvcToolchain -InstallationRoots @($noCppVs) | Out-Null }
catch { $caught = $_.Exception.Message -like '*found: none*' }
Assert-True $caught 'VS without C++ was accepted'
Write-Output 'MSVC selection, missing/old/partial toolsets PASS'

$sdkRoot = Join-Path $PSScriptRoot 'other drive SDK 中文'
Add-Sdk $sdkRoot '10.0.9999.0'
Add-Sdk $sdkRoot '10.0.10000.0'
Add-Sdk $sdkRoot '10.0.26000.0'
Remove-Item -LiteralPath (Join-Path $sdkRoot 'bin\10.0.26000.0\x64\mt.exe')
$sdk = Find-MiHomeWindowsSdk -Roots @((Join-Path $PSScriptRoot 'missing SDK'), $sdkRoot)
Assert-True ($sdk.Version -eq [version]'10.0.10000.0') 'SDK numeric ordering/completeness failed'
Assert-True ($sdk.Root -eq $sdkRoot) 'non-default SDK path lost'
$caught = $false
try { Find-MiHomeWindowsSdk -Roots @($noCppVs) | Out-Null }
catch { $caught = $_.Exception.Message -like '*No complete Windows SDK*' }
Assert-True $caught 'missing SDK was accepted'
Write-Output 'SDK alternate path, numeric ordering and incomplete-install rejection PASS'

$batch = "@echo off`r`nset `"PATH=$(Split-Path -Parent $toolchain.Compiler);%PATH%`"`r`nset `"MIHOME_TEST_VC_ARGS=%*`"`r`nexit /b 0`r`n"
Write-FixtureFile $toolchain.VcVars $batch
Import-MiHomeMsvcEnvironment -Toolchain $toolchain -Sdk $sdk
Assert-True ($env:MIHOME_TEST_VC_ARGS -eq '10.0.10000.0 -vcvars_ver=14.44.35207') 'vcvars arguments lost'
Write-FixtureFile $toolchain.VcVars "@exit /b 7`r`n"
$caught = $false
try { Import-MiHomeMsvcEnvironment -Toolchain $toolchain -Sdk $sdk }
catch { $caught = $_.Exception.Message -like '*vcvars64 failed (exit 7)*' }
Assert-True $caught 'vcvars failure was ignored'
Write-Output 'vcvars quoted paths, toolset/SDK pinning and activation failure PASS'

function Invoke-FakeCompiler {
    $outputArgument = $args | Where-Object { $_ -like '/Fe*' } | Select-Object -First 1
    Write-FixtureFile ($outputArgument.Substring(3)) 'fixture executable'
    $global:LASTEXITCODE = 0
}
$probeRoot = Join-Path $PSScriptRoot 'probe output'
$probe = Test-MiHomeNativeCompiler -Python $Python -Toolchain ([pscustomobject]@{
    Compiler = 'Invoke-FakeCompiler'
}) -OutputRoot $probeRoot
Assert-True (Test-Path -LiteralPath $probe -PathType Leaf) 'compile/link result missing'
Assert-True ((Get-Content -LiteralPath (Join-Path (Split-Path $probe) 'probe.c') -Raw) -like '*Python.h*windows.h*') 'probe does not exercise Python and SDK'
function Invoke-FailingCompiler { Write-Output 'fixture link failure'; $global:LASTEXITCODE = 2 }
$caught = $false
try {
    Test-MiHomeNativeCompiler -Python $Python -Toolchain ([pscustomobject]@{
        Compiler = 'Invoke-FailingCompiler'
    }) -OutputRoot $probeRoot | Out-Null
} catch { $caught = $_.Exception.Message -like '*compile-link probe failed (exit 2)*compiler.log*' }
Assert-True $caught 'compile/link failure was ignored'
function Invoke-EmptyCompiler { $global:LASTEXITCODE = 0 }
$caught = $false
try {
    Test-MiHomeNativeCompiler -Python $Python -Toolchain ([pscustomobject]@{
        Compiler = 'Invoke-EmptyCompiler'
    }) -OutputRoot $probeRoot | Out-Null
} catch { $caught = $_.Exception.Message -like '*compile-link probe failed (exit 0)*' }
Assert-True $caught 'missing executable was accepted as a successful probe'
Write-Output 'compile/link probe diagnostics and output-existence contract PASS'

$tokens = $null
$parseErrors = $null
[Management.Automation.Language.Parser]::ParseFile(
    (Join-Path $Repository 'build.ps1'), [ref]$tokens, [ref]$parseErrors) | Out-Null
Assert-True (-not $parseErrors.Count) ($parseErrors | Out-String)
Assert-True ([IO.File]::ReadAllBytes((Join-Path $Repository 'build.ps1'))[0] -eq 0xef) 'build.ps1 must carry its UTF-8 BOM for Windows PowerShell 5.1'
Write-Output 'build.ps1 parsing/encoding PASS'
'''


def main():
    if sys.platform != "win32":
        print("Windows native build environment contracts SKIP (non-Windows)")
        return
    shells = [shutil.which("pwsh"), shutil.which("powershell")]
    shells = list(dict.fromkeys(shell for shell in shells if shell))
    assert shells, "PowerShell is required to validate the Windows build scripts"
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="mihome-build-env-") as folder:
        fixture = Path(folder) / "check.ps1"
        fixture.write_text(SCRIPT, encoding="utf-8-sig")
        for shell in shells:
            result = subprocess.run(
                [shell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                 "-File", str(fixture), str(root), sys.executable],
                cwd=folder, env=dict(os.environ, PYTHONUTF8="1"),
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                encoding="utf-8", errors="replace", timeout=60, check=False)
            print(f"{Path(shell).name}:\n{result.stdout}", flush=True)
            assert result.returncode == 0, f"build environment contracts failed: {shell}"
    print("WINDOWS BUILD ENVIRONMENT CONTRACTS PASS")


if __name__ == "__main__":
    main()
