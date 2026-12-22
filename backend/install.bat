@echo off
setlocal
title JARVIS Mark II - installer
cd /d "%~dp0"
echo.
echo   =============================================
echo     J.A.R.V.I.S.  Mark II  -  installer
echo   =============================================
echo.

rem ---- find Python 3.13 / 3.12 / 3.11 ----
set "PY="
for %%V in (3.13 3.12 3.11) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"
  )
)
if not defined PY (
  python -c "import sys; sys.exit(0 if (3,11)<=sys.version_info[:2]<=(3,13) else 1)" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo   Python 3.11, 3.12 or 3.13 is needed. Get it from https://www.python.org/downloads/
  echo   ^(tick "Add python.exe to PATH" during install^), then run this again.
  pause
  exit /b 1
)
echo   Using: %PY%

rem ---- virtual environment ----
if not exist ".venv\Scripts\python.exe" (
  echo   Creating virtual environment...
  %PY% -m venv .venv || (echo   Could not create .venv & pause & exit /b 1)
)
set "VPY=.venv\Scripts\python.exe"
"%VPY%" -m pip install --upgrade pip --disable-pip-version-check -q

echo   Installing packages (first time takes a few minutes)...
"%VPY%" -m pip install -r requirements.txt --disable-pip-version-check
if errorlevel 1 (
  echo.
  echo   Some packages failed. If you are in mainland China, try a mirror:
  echo   .venv\Scripts\python.exe -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
  pause
  exit /b 1
)

rem ---- NVIDIA GPU speech recognition ----
where nvidia-smi >nul 2>&1
if %errorlevel%==0 (
  echo   NVIDIA GPU found: installing GPU speech recognition libraries...
  "%VPY%" -m pip install -r requirements-gpu.txt --disable-pip-version-check || goto failed
)

echo   The optional Hey Jarvis model is licensed CC BY-NC-SA 4.0 for non-commercial use.
choice /C YN /N /M "Download wake word and speech models now? [Y/N] "
if errorlevel 2 goto configure
if errorlevel 1 goto models
goto failed
:models
"%VPY%" -c "from openwakeword import utils; utils.download_models(['hey_jarvis'])" || goto failed
"%VPY%" -c "import faster_whisper as f; f.download_model('medium.en'); f.download_model('small.en')" || goto failed
:configure
"%VPY%" setup_wizard.py || goto failed
"%VPY%" -m pip check || goto failed
"%VPY%" main.py --no-remote --no-voice --help >nul || goto failed
echo   Backend dependencies installed. Voice and desktop integration are untested.
echo   Run Start JARVIS.bat for console mode.
pause
exit /b 0
:failed
echo   Setup did not complete. Review the error above.
pause
exit /b 1
