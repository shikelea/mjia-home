# Windows native build discovery. Dot-sourcing this file has no side effects.
# Keep discovery separate from environment activation and the compile/link probe.

function Get-MiHomeVisualStudioRoots {
    if ($env:VSINSTALLDIR) { $env:VSINSTALLDIR }
    $locators = @(
        "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe",
        "$env:ProgramFiles\Microsoft Visual Studio\Installer\vswhere.exe"
    )
    $locator = $locators | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } |
        Select-Object -First 1
    if ($locator) {
        # Inspect installed toolsets, not just a workload/component registration:
        # a VS installation can exist without its C++ compiler.
        # PowerShell 5.1 can otherwise decode UTF-8 native stdout as the system
        # code page. Decode the requested UTF-8 independently of the host shell.
        $process = New-Object Diagnostics.Process
        try {
            $process.StartInfo.FileName = $locator
            $process.StartInfo.Arguments = '-utf8 -all -prerelease -products * -format json'
            $process.StartInfo.UseShellExecute = $false
            $process.StartInfo.CreateNoWindow = $true
            $process.StartInfo.RedirectStandardOutput = $true
            $process.StartInfo.RedirectStandardError = $true
            $process.StartInfo.StandardOutputEncoding = [Text.Encoding]::UTF8
            $process.Start() | Out-Null
            $stdout = $process.StandardOutput.ReadToEndAsync()
            $stderr = $process.StandardError.ReadToEndAsync()
            if (-not $process.WaitForExit(10000)) {
                $process.Kill()
                throw 'vswhere timed out (10s)'
            }
            if ($process.ExitCode -ne 0) { throw "vswhere failed (exit $($process.ExitCode))" }
            $json = $stdout.GetAwaiter().GetResult()
            $stderr.GetAwaiter().GetResult() | Out-Null
        } finally {
            $process.Dispose()
        }
        foreach ($installation in @($json | ConvertFrom-Json)) {
            if ($installation.installationPath) { $installation.installationPath }
        }
    }
}

function Find-MiHomeMsvcToolchain {
    param(
        [string[]]$InstallationRoots = @(Get-MiHomeVisualStudioRoots),
        [version]$MinimumVersion = '14.30'
    )
    $candidates = @()
    $detected = @()
    foreach ($root in @($InstallationRoots | Select-Object -Unique)) {
        $vcvars = Join-Path $root 'VC\Auxiliary\Build\vcvars64.bat'
        $tools = Join-Path $root 'VC\Tools\MSVC'
        if (-not (Test-Path -LiteralPath $tools -PathType Container)) { continue }
        foreach ($folder in @(Get-ChildItem -LiteralPath $tools -Directory)) {
            $version = $null
            if (-not [version]::TryParse($folder.Name, [ref]$version)) { continue }
            $detected += $folder.Name
            $compiler = Join-Path $folder.FullName 'bin\Hostx64\x64\cl.exe'
            $required = @($vcvars, $compiler,
                (Join-Path $folder.FullName 'bin\Hostx64\x64\link.exe'),
                (Join-Path $folder.FullName 'include\vcruntime.h'),
                (Join-Path $folder.FullName 'lib\x64\libcmt.lib'))
            if ($version -lt $MinimumVersion -or
                @($required | Where-Object { -not (Test-Path -LiteralPath $_ -PathType Leaf) }).Count) {
                continue
            }
            $candidates += [pscustomobject]@{
                Version = $version
                VcVars = $vcvars
                Compiler = $compiler
                ToolsRoot = $folder.FullName
            }
        }
    }
    $best = $candidates | Sort-Object Version -Descending | Select-Object -First 1
    if (-not $best) {
        $found = if ($detected.Count) { $detected -join ', ' } else { 'none' }
        throw "MSVC $MinimumVersion+ x64 is required for the pinned Python/Nuitka build; found: $found. Install the Desktop development with C++ workload in VS 2022 or newer."
    }
    return $best
}

function Get-MiHomeWindowsSdkRoots {
    if ($env:WindowsSdkDir) { $env:WindowsSdkDir }
    # Both registry views are needed on machines with different VS/SDK layouts.
    foreach ($view in @([Microsoft.Win32.RegistryView]::Registry64,
                        [Microsoft.Win32.RegistryView]::Registry32)) {
        $registry = $null
        $key = $null
        try {
            $registry = [Microsoft.Win32.RegistryKey]::OpenBaseKey(
                [Microsoft.Win32.RegistryHive]::LocalMachine, $view)
            $key = $registry.OpenSubKey('SOFTWARE\Microsoft\Windows Kits\Installed Roots')
            if ($key) {
                $root = $key.GetValue('KitsRoot10')
                if ($root) { $root }
            }
        } finally {
            if ($key) { $key.Dispose() }
            if ($registry) { $registry.Dispose() }
        }
    }
    if (${env:ProgramFiles(x86)}) { Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10' }
}

function Find-MiHomeWindowsSdk {
    param([string[]]$Roots = @(Get-MiHomeWindowsSdkRoots))
    $candidates = @()
    foreach ($root in @($Roots | Select-Object -Unique)) {
        $include = Join-Path $root 'Include'
        if (-not (Test-Path -LiteralPath $include -PathType Container)) { continue }
        foreach ($folder in @(Get-ChildItem -LiteralPath $include -Directory)) {
            $version = $null
            if (-not [version]::TryParse($folder.Name, [ref]$version)) { continue }
            $required = @(
                "Include\$version\shared\sdkddkver.h",
                "Include\$version\um\Windows.h",
                "Include\$version\ucrt\stdlib.h",
                "Lib\$version\um\x64\kernel32.lib",
                "Lib\$version\ucrt\x64\ucrt.lib",
                "bin\$version\x64\rc.exe",
                "bin\$version\x64\mt.exe"
            )
            if (@($required | Where-Object {
                -not (Test-Path -LiteralPath (Join-Path $root $_) -PathType Leaf)
            }).Count) { continue }
            $candidates += [pscustomobject]@{ Root = $root; Version = $version }
        }
    }
    $best = $candidates | Sort-Object Version -Descending | Select-Object -First 1
    if (-not $best) {
        throw 'No complete Windows SDK found (x64 headers, UCRT/UM libraries, rc.exe and mt.exe). Install a Windows 10/11 SDK with the C++ workload.'
    }
    return $best
}

function Import-MiHomeMsvcEnvironment {
    param($Toolchain, $Sdk)
    # Keep vcvars and environment capture in one cmd process. Select exactly the
    # compiler and SDK that passed discovery, rather than its implicit defaults.
    $command = "call `"$($Toolchain.VcVars)`" $($Sdk.Version) -vcvars_ver=$($Toolchain.Version) >nul && set"
    $lines = & $env:ComSpec /d /c $command
    if ($LASTEXITCODE -ne 0) { throw "vcvars64 failed (exit $LASTEXITCODE)" }
    foreach ($line in $lines) {
        if ($line -match '^([^=]+)=(.*)$') {
            [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], 'Process')
        }
    }
    $actual = (Get-Command cl.exe -CommandType Application -ErrorAction Stop).Source
    if (-not [string]::Equals($actual, $Toolchain.Compiler, [StringComparison]::OrdinalIgnoreCase)) {
        throw "vcvars selected an unexpected compiler: $actual"
    }
}

function Test-MiHomeNativeCompiler {
    param([string]$Python, $Toolchain, [string]$OutputRoot)
    $configuration = & $Python -c "import json,sys; print(json.dumps({'root':sys.base_prefix,'library':f'python{sys.version_info.major}{sys.version_info.minor}.lib'}))"
    if ($LASTEXITCODE -ne 0) { throw 'Cannot read Python development library paths' }
    $configuration = $configuration | ConvertFrom-Json
    $probe = Join-Path $OutputRoot ([guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $probe -Force | Out-Null
    $source = Join-Path $probe 'probe.c'
    $executable = Join-Path $probe 'probe.exe'
    $log = Join-Path $probe 'compiler.log'
    $code = @'
#include <Python.h>
#include <windows.h>
int main(void) { return Py_IsInitialized() || GetCurrentProcessId() == 0; }
'@
    [IO.File]::WriteAllText($source, $code, [Text.Encoding]::ASCII)
    $arguments = @('/nologo', '/MD', "/I$($configuration.root)\include", $source,
        "/Fo$probe\probe.obj", "/Fe$executable", '/link',
        "/LIBPATH:$($configuration.root)\libs", $configuration.library)
    # Windows PowerShell 5.1 treats native stderr as ErrorRecord objects. Capture
    # diagnostics without letting that obscure the compiler's actual exit code.
    $previousPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        & $Toolchain.Compiler @arguments > $log 2>&1
        $compilerExit = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previousPreference
    }
    if ($compilerExit -ne 0 -or -not (Test-Path -LiteralPath $executable -PathType Leaf)) {
        throw "MSVC/Python/SDK compile-link probe failed (exit $compilerExit). See $log"
    }
    return $executable
}
