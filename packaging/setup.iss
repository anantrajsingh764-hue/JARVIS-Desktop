[Setup]
AppName=JARVIS Fusion Review
AppVersion=6.5.1
DefaultDirName={localappdata}\Programs\JarvisFusionReview
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
OutputDir=..\out
OutputBaseFilename=JARVIS-Setup
Compression=lzma2
SolidCompression=yes
InfoBeforeFile=notice.txt
[Files]
Source: "..\out\Jarvis-Fusion-6.5.1.exe"; DestDir: "{app}\Fusion"
Source: "..\engine63\*.py"; DestDir: "{app}\Fusion\engine63"; Flags: recursesubdirs
Source: "..\backend\jarvis\*.py"; DestDir: "{app}\Fusion\backend\jarvis"; Flags: recursesubdirs
Source: "..\backend\jarvis\web\*"; DestDir: "{app}\Fusion\backend\jarvis\web"
Source: "..\backend\jarvis\*.py"; DestDir: "{app}\jarvis-mark-ii-main\jarvis"; Flags: recursesubdirs
Source: "..\backend\jarvis\web\*"; DestDir: "{app}\jarvis-mark-ii-main\jarvis\web"
Source: "..\backend\*.py"; DestDir: "{app}\jarvis-mark-ii-main"
Source: "..\backend\*.bat"; DestDir: "{app}\jarvis-mark-ii-main"
Source: "..\backend\requirements*.txt"; DestDir: "{app}\jarvis-mark-ii-main"
Source: "..\backend\LICENSE"; DestDir: "{app}\jarvis-mark-ii-main"
Source: "prepare.cmd"; DestDir: "{app}\jarvis-mark-ii-main"
[Icons]
Name: "{group}\JARVIS Fusion"; Filename: "{app}\Fusion\Jarvis-Fusion-6.5.1.exe"
Name: "{group}\Prepare backend"; Filename: "{app}\jarvis-mark-ii-main\prepare.cmd"
Name: "{group}\Provider setup"; Filename: "{app}\jarvis-mark-ii-main\JARVIS Setup.bat"
[Run]
Filename: "{cmd}"; Parameters: "/D /C """"{app}\jarvis-mark-ii-main\prepare.cmd"""""; Description: "Prepare Python and install dependencies"; Flags: postinstall skipifsilent waituntilterminated
