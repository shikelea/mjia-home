# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 MiHome-Windows contributors
<#
.SYNOPSIS
    mjia-home 一键构建脚本
.DESCRIPTION
    自动完成：venv 创建 → 依赖安装 → Nuitka 编译（MSVC）
    发布构建需要：CPython 3.13、Visual Studio 生成工具（MSVC）、Windows 10/11 SDK
    源码运行最低 Python 3.10；requirements/runtime.lock 面向 Windows CPython 3.13
    注意：项目路径必须纯 ASCII，否则依赖扫描阶段必崩
.EXAMPLE
    .\build.ps1
    .\build.ps1 -CheckOnly
    .\build.ps1 -Clean
#>

param(
    [switch]$Clean,
    [switch]$CheckOnly
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$BuildLock = $null
Push-Location -LiteralPath $Root
try {

# ============================================================
# 0. 路径检查：必须是纯 ASCII 路径
# ============================================================
# Nuitka 在 Windows 上要调用 depends.exe 分析 DLL 依赖，而该工具会把
# 路径里的非 ASCII 字符写成 0x04 占位字节（实测中文目录名会变成
# 一串 \x04），随后 Nuitka 校验文件是否存在必然失败、当场断言崩溃。
# 这个限制没法用编码设置绕过，只能让构建发生在英文路径下。
if ($Root -match '[^\x20-\x7E]') {
    Write-Host "[ERROR] 项目路径包含非 ASCII 字符，Nuitka 无法在此路径下构建" -ForegroundColor Red
    Write-Host "        当前路径: $Root" -ForegroundColor Red
    Write-Host ""
    Write-Host "原因：Nuitka 依赖的 depends.exe 不支持非 ASCII 路径，构建会崩在依赖扫描阶段。" -ForegroundColor Yellow
    Write-Host ""
    Write-Host "解决办法（任选其一）：" -ForegroundColor Yellow
    Write-Host "  1) 把整个项目复制/移动到纯英文路径再构建，例如：" -ForegroundColor Yellow
    Write-Host "       E:\build\mihome     （不要放在含中文的目录里）" -ForegroundColor Yellow
    Write-Host "  2) 把当前文件夹改名成英文（如 mjia-home）后重开终端再构建" -ForegroundColor Yellow
    Write-Host ""
    Write-Host "  复制后记得把 .venv 一起带上（或在目标目录重新跑一次本脚本让它自动装依赖）" -ForegroundColor Gray
    exit 1
}

# ============================================================
# 1. 自动创建 venv 并安装依赖
# ============================================================
$Pip = Join-Path $Root ".venv\Scripts\pip.exe"
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Pip)) {
    if ($CheckOnly) { throw "缺少 .venv；请先用 CPython 3.13 创建构建环境" }
    Write-Host "[1/3] Creating virtual environment..." -ForegroundColor Cyan

    # 发布构建固定 CPython 3.13，不跟随机器最新 Python 隐式升级。
    $PyCmd = Get-Command py -ErrorAction SilentlyContinue
    if ($PyCmd) {
        & py -3.13 -m venv (Join-Path $Root ".venv")
    } else {
        & python -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 13) else 1)"
        if ($LASTEXITCODE -ne 0) { throw "发布构建需要 CPython 3.13；请安装后重试" }
        & python -m venv (Join-Path $Root ".venv")
    }
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[ERROR] 创建 venv 失败，请确认 CPython 3.13 已安装并加入 PATH" -ForegroundColor Red
        exit 1
    }
} else {
    Write-Host "[OK] Virtual environment ready" -ForegroundColor Green
}
& $Python -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 13) and sys.maxsize > 2**32 else 1)"
if ($LASTEXITCODE -ne 0) {
    throw "当前 .venv 不是 64 位 CPython 3.13。请用 x64 3.13 创建构建环境；源码运行仍支持 3.10+"
}

# ============================================================
# 2. 检查并激活 MSVC / SDK；在安装依赖与生成 C 代码之前失败
# ============================================================
. (Join-Path $Root 'tools\windows_build_env.ps1')
$PreflightErrors = @()
try { $Toolchain = Find-MiHomeMsvcToolchain } catch { $PreflightErrors += $_.Exception.Message }
try {
    $Sdk = Find-MiHomeWindowsSdk
    Write-Host "Windows SDK $($Sdk.Version): $($Sdk.Root)" -ForegroundColor Green
} catch { $PreflightErrors += $_.Exception.Message }
if ($PreflightErrors.Count) { throw ($PreflightErrors -join [Environment]::NewLine) }
Write-Host "Activating MSVC $($Toolchain.Version): $($Toolchain.VcVars)" -ForegroundColor Cyan
Import-MiHomeMsvcEnvironment -Toolchain $Toolchain -Sdk $Sdk
$Probe = Test-MiHomeNativeCompiler -Python $Python -Toolchain $Toolchain -OutputRoot (Join-Path $Root '.tmp\build-preflight')
Write-Host "MSVC / Windows SDK / Python compile-link probe passed: $Probe" -ForegroundColor Green
if ($CheckOnly) { return }

# Serialize local builds, including environment mutation and output promotion.
$TempRoot = Join-Path $Root '.tmp'
$NativeBuildRoot = Join-Path $TempRoot 'nuitka'
foreach ($Path in @($TempRoot, $NativeBuildRoot)) {
    if ((Test-Path -LiteralPath $Path) -and
        ((Get-Item -LiteralPath $Path -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "构建目录不能是符号链接或联接点: $Path"
    }
}
New-Item -ItemType Directory -Force -Path $TempRoot | Out-Null
$BuildLock = [IO.File]::Open((Join-Path $TempRoot 'nuitka-build.lock'),
    [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)

# Respect an explicit cache location; create it only for a real compilation.
if (-not $env:NUITKA_CACHE_DIR) { $env:NUITKA_CACHE_DIR = Join-Path $Root '.nuitka-cache' }
New-Item -ItemType Directory -Force -Path $env:NUITKA_CACHE_DIR | Out-Null

# ============================================================
# 3. 前置检查（Nuitka 缺失即补装，兼容先跑过 start.bat 的旧 venv）
# ============================================================
# 注意：探测必须经 cmd /c 在 cmd 层丢弃 stderr。脚本开头
# $ErrorActionPreference = "Stop" 时，PowerShell 会把带 2>$null 的
# 原生命令 stderr 转成终止性错误——全新 venv 没装 Nuitka，探测
# 必然失败，脚本会在「Installing Nuitka」分支之前直接死掉。

function Get-NuitkaVersion {
    $code = "from nuitka.Version import getNuitkaVersion; print(getNuitkaVersion())"
    $out = cmd /c "`"$Python`" -c `"$code`" 2>nul"
    if ($LASTEXITCODE -ne 0) {
        return $null
    }
    return ($out | Out-String).Trim()
}

# Release inputs are versioned. The vswhere adapter runs inside the build
# process only; never modify the compiler installed in site-packages.
& $Python -m pip install -r (Join-Path $Root "requirements\build.lock")
if ($LASTEXITCODE -ne 0) { throw "安装锁定构建工具链失败" }
& $Python -m pip install -r (Join-Path $Root "requirements\runtime.lock") --no-build-isolation -e $Root
if ($LASTEXITCODE -ne 0) { throw "安装锁定运行依赖失败" }
& $Python -m pip check
if ($LASTEXITCODE -ne 0) { throw "发布环境依赖不一致，请使用干净的 CPython 3.13 虚拟环境" }
$NuitkaVer = Get-NuitkaVersion
Write-Host "Nuitka $NuitkaVer" -ForegroundColor Green
& $Python tools/check_project.py
if ($LASTEXITCODE -ne 0) { throw "架构检查失败" }

# ============================================================
# 4. 清理构建暂存；保留上一次通过检查的 dist
# ============================================================
$DistTarget = [System.IO.Path]::GetFullPath((Join-Path $Root "dist"))
if ($NativeBuildRoot -ne [IO.Path]::GetFullPath((Join-Path $Root '.tmp\nuitka'))) {
    throw '构建暂存路径无效'
}
$StagedDistTarget = Join-Path $NativeBuildRoot 'run.dist'
# The shared checker rejects personal data and reparse points before deletion.
& $Python -c "import shutil,sys; from pathlib import Path; from tools.verify_executable import inventory; p=Path(sys.argv[1]); inventory(p) if p.exists() else None; shutil.rmtree(p) if p.exists() else None" $(if ($Clean) { $NativeBuildRoot } else { $StagedDistTarget })
if ($LASTEXITCODE -ne 0) { throw '无法清理构建暂存；原 dist 保持不变' }
New-Item -ItemType Directory -Force -Path $NativeBuildRoot | Out-Null

# ============================================================
# 5. 构建
# ============================================================

# Qt 自带控件的翻译目录（取色板/消息框按钮等）：Nuitka 默认不复制
# translations，打包版会整屏英文；显式带进 dist/PySide6/translations，
# run.py 的加载逻辑会优先在那里找
$PySide6Translations = (& $Python -c "from PySide6.QtCore import QLibraryInfo; print(QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath))" |
    Where-Object { $_ -match 'translations' } | Select-Object -Last 1).Trim()
if (-not (Test-Path $PySide6Translations)) {
    Write-Host "[ERROR] 找不到 PySide6 translations 目录: $PySide6Translations" -ForegroundColor Red
    exit 1
}
Write-Host "  Translations: $PySide6Translations" -ForegroundColor Gray

$NuitkaArgs = @(
    "run.py"
    "--standalone"
    "--enable-plugin=pyside6"
    "--user-plugin=tools/nuitka_utf8_plugin.py"
    "--windows-console-mode=disable"
    "--windows-icon-from-ico=app\ui\mihome-logo.ico"
    "--include-package=app.siui"
    "--include-package=qtawesome"
    "--include-package-data=qtawesome"
    "--include-data-dir=app\qml=app/qml"
    "--include-data-files=app\ui\icon.png=app/ui/icon.png"
    "--include-data-files=app\ui\icon.ico=app/ui/icon.ico"
    "--include-data-files=app\ui\mihome-logo.png=app/ui/mihome-logo.png"
    "--include-data-files=app\ui\mihome-logo.ico=app/ui/mihome-logo.ico"
    "--include-data-files=app\ui\tray_icon.png=app/ui/tray_icon.png"
    "--include-data-files=app\ui\tray_icon_light.png=app/ui/tray_icon_light.png"
    "--include-data-dir=$PySide6Translations=PySide6/translations"
    "--nofollow-import-to=tkinter,unittest,pytest"
    # tools/ 与 tests/ 不参与打包：Nuitka 只跟随 run.py 的 import 链，
    # 它们本来就不会被带进去；这里显式排除以防将来被间接引用
    "--nofollow-import-to=tools,tests"
    "--noinclude-dlls=qt6datavisualization.dll"
    "--noinclude-dlls=qt6pdf.dll"
    "--jobs=4"
    "--assume-yes-for-downloads"
    "--output-dir=$NativeBuildRoot"
    "--report=$NativeBuildRoot\compilation-report.xml"
    "--output-filename=mjia-home.exe"
    # 版本号自动从 app/__init__.py 的 __version__ 读取，单一信源
    $AppVersion = (Select-String -Path "app\__init__.py" -Pattern '^__version__\s*=\s*"(.+?)"').Matches[0].Groups[1].Value
    Write-Host "  Version: $AppVersion" -ForegroundColor Gray
    "--product-name=mjia-home"
    "--product-version=$AppVersion"
    "--file-version=$AppVersion"
    "--copyright=Copyright (C) 2026 MiHome-Windows contributors"
)

# 强制用 MSVC（与上游作者一致）。不加这条时，Nuitka 一旦发现 MSVC/SDK
# 不可用会自行回退到自带的备用工具链（还会联网下载），既慢又掩盖真正的
# 环境问题；加上之后它会直接报错退出，问题一眼可见。
$NuitkaArgs += "--msvc=latest"

Write-Host "`nBuilding mjia-home..." -ForegroundColor Cyan
Write-Host "(这是最耗时的一步，通常需要几分钟；期间会输出 Nuitka 各阶段进度，请勿关闭窗口)`n" -ForegroundColor Yellow
$BuildStart = Get-Date
& $Python -m nuitka @NuitkaArgs

if ($LASTEXITCODE -ne 0) {
    Write-Host "[ERROR] 构建失败" -ForegroundColor Red
    exit 1
}
$Elapsed = (Get-Date) - $BuildStart
Write-Host ("`n编译耗时 {0:00}:{1:00}" -f [int]$Elapsed.TotalMinutes, $Elapsed.Seconds) -ForegroundColor Gray

# ============================================================
# 6. 完整校验后替换目录；不合并旧 DLL，替换失败回滚
# ============================================================
& $Python -X utf8 -m tools.verify_executable $StagedDistTarget --publish-to $DistTarget --report (Join-Path $NativeBuildRoot 'verification.json')
if ($LASTEXITCODE -ne 0) { throw '新构建的可执行目录未通过校验或替换失败；请查看上述诊断' }

$Exe = "dist\mjia-home.exe"
if (Test-Path $Exe) {
    Write-Host "资源、x64 运行库与隐私检查通过；dist 已替换为本次构建" -ForegroundColor Green

    $Size = [math]::Round((Get-Item $Exe).Length / 1MB, 1)
    Write-Host "`n构建成功! $Exe ($Size MB)" -ForegroundColor Green
} else {
    Write-Host "[ERROR] 找不到输出文件" -ForegroundColor Red
    exit 1
}
} finally {
    if ($BuildLock) { $BuildLock.Dispose() }
    Pop-Location
}
