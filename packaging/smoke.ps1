$ErrorActionPreference = 'Stop'
$root = Join-Path $env:RUNNER_TEMP 'Fusion Review'
$setup = Start-Process -FilePath '.\out\JARVIS-Setup.exe' -ArgumentList ('/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR="' + $root + '"') -Wait -PassThru
if ($setup.ExitCode) {throw "Setup returned $($setup.ExitCode)"}
foreach ($path in 'Fusion\Jarvis-Fusion-6.5.1.exe','Fusion\backend\jarvis\app.py','Fusion\engine63\tools\__init__.py','jarvis-mark-ii-main\main.py','jarvis-mark-ii-main\jarvis\web\hud.html','jarvis-mark-ii-main\requirements.txt','jarvis-mark-ii-main\LICENSE') {
  if (!(Test-Path (Join-Path $root $path))) {throw "Missing $path"}
}
$env:FUSION632_PROFILE = Join-Path $env:RUNNER_TEMP 'DummyProfile'
$wizard = Join-Path $root 'jarvis-mark-ii-main\setup_wizard.py'
python -c "import sys,runpy,unittest.mock as m; w=runpy.run_path(sys.argv[1]); m.patch('builtins.input',return_value='1').start(); m.patch('getpass.getpass',return_value='dummy-test-only').start(); assert w['main']()==0; assert w['main']()==0" $wizard
if ($LASTEXITCODE) {throw 'Setup wizard check failed'}
$uninstall = Start-Process -FilePath (Join-Path $root 'unins000.exe') -ArgumentList '/VERYSILENT /NORESTART' -Wait -PassThru
if ($uninstall.ExitCode -or (Test-Path (Join-Path $root 'Fusion\Jarvis-Fusion-6.5.1.exe'))) {throw 'Uninstall check failed'}
