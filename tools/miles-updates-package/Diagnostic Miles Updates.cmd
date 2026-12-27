@echo off
setlocal
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
set "LOG=%LOCALAPPDATA%\MilesUpdates\launch.log"
set "HERE=%~dp0"
set "PY="
if exist "%HERE%python-path.txt" set /p PY=<"%HERE%python-path.txt"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python314\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python314\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python310\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
if not defined PY (
  echo Python 3 est introuvable. Installez-le depuis python.org avec Tkinter puis relancez Installer Miles Updates.cmd.
  pause
  exit /b 1
)
echo ===== Diagnostic Miles Updates =====
echo Dossier application : %HERE%
echo Python : %PY%
"%PY%" --version
echo.
echo --- Verification des composants ---
"%PY%" -c "import sys, tkinter; print('Tkinter OK - Python', sys.version.split()[0])" 2>&1
if errorlevel 1 echo ATTENTION : Tkinter est indisponible ; reinstallez Python depuis python.org.
"%PY%" -c "import webview; print('Interface web pywebview OK')" 2>&1
if errorlevel 1 echo Interface web indisponible : le mode secours Tkinter sera utilise.
echo.
echo --- Journal de lancement (%LOG%) ---
if exist "%LOG%" type "%LOG%"
echo ------------------------------------------------
echo.
echo 1 = Lancer Miles Updates normalement
echo 2 = Lancer en mode secours Tkinter (si fenetre vide ou ne s'ouvre pas)
echo 3 = Quitter
set "CHOICE="
set /p CHOICE=Choix [1] : 
if "%CHOICE%"=="" set "CHOICE=1"
if "%CHOICE%"=="3" exit /b 0
if "%CHOICE%"=="2" set "MILES_UI=tk"
"%PY%" "%HERE%miles_launcher.py"
echo.
echo --- Journal apres fermeture ---
if exist "%LOG%" type "%LOG%"
pause
