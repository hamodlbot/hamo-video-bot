@echo off
chcp 65001 >nul 2>nul
title Hamo Video Bot
cd /d "%~dp0"

echo.
echo   ============================================
echo     HAMO VIDEO BOT
echo   ============================================
echo.

set "PYEXE="
py -3 -c "import sys" >nul 2>nul
if not errorlevel 1 set "PYEXE=py -3"
if not defined PYEXE (
  python -c "import sys" >nul 2>nul
  if not errorlevel 1 set "PYEXE=python"
)
if not defined PYEXE goto :nopython

if not exist ".venv\Scripts\python.exe" goto :setup
".venv\Scripts\python.exe" -c "import yt_dlp" >nul 2>nul
if errorlevel 1 goto :setup
goto :run

:setup
echo   First run: installing what the bot needs (2-3 minutes)...
echo.
%PYEXE% -m venv .venv
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :fail

:run
".venv\Scripts\python.exe" run.py
if errorlevel 1 goto :fail
exit /b 0

:nopython
echo   [!] Python is not installed on this computer.
echo.
echo       1. A download page will open.
echo       2. Get "Windows installer (64-bit)" and run it.
echo       3. IMPORTANT: tick "Add python.exe to PATH", then Install.
echo       4. When it finishes, double-click start.bat again.
echo.
start "" "https://www.python.org/downloads/windows/"
pause
exit /b 1

:fail
echo.
echo   Something went wrong. Read the lines above.
echo   Full details are in the black window text.
pause
exit /b 1
