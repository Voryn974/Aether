; A separate uninstall entry, directory and Start menu item for each edition.
; The user's model library and settings live outside this entire directory.
#define Product "Aether " + Edition
[Setup]
AppId=local.aether.desktop.{#Edition}
AppName={#Product}
AppVersion={#Version}
AppPublisher=Aether contributors
VersionInfoVersion={#Version}.0
VersionInfoDescription={#Product} installer
DefaultDirName={localappdata}\Programs\{#Product}
DefaultGroupName={#Product}
DisableProgramGroupPage=yes
DisableDirPage=auto
DirExistsWarning=auto
UninstallDisplayIcon={app}\Aether\Aether.exe
SetupIconFile=..\assets\aether.ico
OutputDir={#Destination}
OutputBaseFilename={#Filename}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
WizardStyle=modern
Compression=lzma2/normal
SolidCompression=yes
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "{#Payload}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\{#Product}"; Filename: "{app}\Aether\Aether.exe"; WorkingDir: "{app}\Aether"
Name: "{userdesktop}\{#Product}"; Filename: "{app}\Aether\Aether.exe"; WorkingDir: "{app}\Aether"; Tasks: desktopicon

[Run]
Filename: "{app}\Aether\Aether.exe"; WorkingDir: "{app}\Aether"; Description: "Open {#Product}"; Flags: nowait postinstall skipifsilent
