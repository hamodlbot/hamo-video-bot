@echo off
chcp 65001 >nul 2>nul
title Hamo Video Bot - autostart
cd /d "%~dp0"

echo This adds the bot to Windows startup (runs minimised when you log in).
echo.
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ws = New-Object -ComObject WScript.Shell; $lnk = $ws.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Startup')) 'HamoVideoBot.lnk')); $lnk.TargetPath = '%~dp0start.bat'; $lnk.WorkingDirectory = '%~dp0'; $lnk.WindowStyle = 7; $lnk.Description = 'Hamo Video Bot'; $lnk.Save()"

if errorlevel 1 (
  echo Could not add it. You can still start the bot by double-clicking start.bat.
) else (
  echo Done. The bot will start automatically the next time you log in to Windows.
)
echo.
pause
