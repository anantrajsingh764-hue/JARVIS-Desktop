@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -File "packaging\build.ps1"
pause
