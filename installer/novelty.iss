; Inno Setup recipe for the Windows installer, used by build.py.
[Setup]
AppId=WHJJN.Novelty
AppName=Novelty
AppVersion=1.0.0
AppPublisher=Team WHJJN
DefaultDirName={autopf}\Novelty
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=NoveltySetup
SetupIconFile=icon.ico
WizardSmallImageFile=wizard.bmp
UninstallDisplayIcon={app}\Novelty.exe

[Files]
Source: "..\dist\Novelty\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Novelty"; Filename: "{app}\Novelty.exe"
Name: "{autodesktop}\Novelty"; Filename: "{app}\Novelty.exe"

[Run]
Filename: "{app}\Novelty.exe"; Description: "Open Novelty"; Flags: postinstall nowait skipifsilent
