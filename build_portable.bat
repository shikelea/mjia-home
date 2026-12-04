@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_portable.ps1"
if errorlevel 1 (
    echo Packaging failed. Read the error above.
    pause
    exit /b 1
)
echo Portable ZIP is ready under dist\portable.
pause
