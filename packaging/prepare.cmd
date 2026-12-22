@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto ready
for %%V in (3.11 3.12 3.13) do (
  py -%%V -c "import sys" >nul 2>&1 && goto ready
)
python -c "import sys;sys.exit(0 if (3,11)<=sys.version_info[:2]<=(3,13) else 1)" >nul 2>&1 && goto ready
choice /C YN /M "Install Python 3.11 for this user via Windows Package Manager?"
if errorlevel 2 exit /b 1
winget install --exact --id Python.Python.3.11 --scope user --source winget
if errorlevel 1 goto failed
set "PATH=%LocalAppData%\Programs\Python\Python311;%LocalAppData%\Programs\Python\Launcher;%PATH%"
:ready
call install.bat
exit /b %errorlevel%
:failed
echo Install Python 3.11 x64 from python.org and run Prepare backend again.
pause
exit /b 1
