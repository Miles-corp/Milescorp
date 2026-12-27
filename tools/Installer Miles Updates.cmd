@echo off
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-miles-updates.ps1"
if errorlevel 1 (
  echo.
  echo Installation impossible : lire le message ci-dessus.
)
echo.
pause
