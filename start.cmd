@echo off
rem ============================================================
rem  Meta-Agent / 元·智体  -  double-click launcher
rem  Starts backend + frontend, then opens the browser.
rem  Equivalent to:  powershell .\scripts\start-all.ps1
rem ============================================================
chcp 65001 >nul
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start-all.ps1" %*
if errorlevel 1 (
  echo.
  echo Startup failed. Read the messages above.
  pause
)
