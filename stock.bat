@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
start "" powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0stock.ps1" %*
endlocal
exit /b
