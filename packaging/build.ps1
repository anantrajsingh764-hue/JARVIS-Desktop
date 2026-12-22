$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot)
$fx = Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Reference Assemblies\Microsoft\Framework\.NETFramework\v4.8'
$kits = Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Windows Kits\10\UnionMetadata'
$meta = Get-ChildItem $kits -Filter Windows.winmd -Recurse | Where-Object FullName -NotMatch 'Facade' | Sort-Object FullName -Descending | Select-Object -First 1
if (!$meta) {throw 'Windows 10 SDK metadata missing'}
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$refs = 'System','Microsoft.CSharp','System.Core','System.Drawing','System.Windows.Forms','System.Xaml','System.Speech','System.Web.Extensions','System.Xml','System.Xml.Linq','WindowsBase','PresentationCore','PresentationFramework','UIAutomationTypes','UIAutomationClient','System.Runtime.WindowsRuntime','Facades\System.Runtime','Facades\System.Runtime.InteropServices.WindowsRuntime','Facades\System.Threading.Tasks'
$options = @('/unsafe+','/noconfig','/nologo','/target:winexe','/main:JarvisOrb','/platform:x64','/codepage:65001','/optimize+','/out:out\Jarvis-Fusion-6.5.1.exe',"/reference:$($meta.FullName)")
foreach ($ref in $refs) {
  $item = Join-Path $fx "$ref.dll"
  if ($ref -eq 'System.Runtime.WindowsRuntime') { $item = Join-Path (Split-Path (Split-Path $fx)) '.NETCore\v4.5\System.Runtime.WindowsRuntime.dll'
    if (!(Test-Path $item)) { $item = (Get-ChildItem "$env:windir\Microsoft.NET\assembly" -Recurse -Filter System.Runtime.WindowsRuntime.dll | Select-Object -First 1).FullName }
  }
  if (!(Test-Path $item)) {throw "Missing reference $item"}
  $options += "/reference:$item"
}
$options += '/resource:Orb.xaml,view','/resource:Buttons.xaml,buttons54','/resource:AuroraWindow.xaml,auroraview','/resource:StarkHud.xaml,starkview','/resource:bridge.py,bridge'
$options += (Get-ChildItem -File -Filter '*.cs' | Where-Object Name -NE 'Probe.cs' | Select-Object -ExpandProperty Name)
New-Item -ItemType Directory -Force out | Out-Null
& $csc @options
if ($LASTEXITCODE) {throw 'C# compilation failed'}
$compiler = Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Inno Setup 6\ISCC.exe'
if (!(Test-Path $compiler)) {throw 'Inno Setup 6 is required'}
& $compiler packaging\setup.iss
if ($LASTEXITCODE) {throw 'Inno Setup failed'}
Get-FileHash out\JARVIS-Setup.exe
