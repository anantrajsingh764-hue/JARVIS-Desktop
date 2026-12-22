@echo off
title JARVIS setup
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo JARVIS isn't installed yet. Double-click install.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" setup_wizard.py %*
pause
