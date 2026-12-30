; A separate uninstall entry, directory and Start menu item for each edition.
; The user's model library and settings live outside this entire directory.
#define Product "Aether " + Edition
[Setup]
AppId=local.aether.desktop.{#Edition}
AppName={#Product}
AppVersion={#DisplayVersion}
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
; An update started inside Aether opens the new version when Setup finishes.
Filename: "{app}\Aether\Aether.exe"; WorkingDir: "{app}\Aether"; Flags: nowait skipifnotsilent; Check: OpenAfterUpdate

[Code]
function OpenProcess(Access: DWORD; Inherit: BOOL; Pid: DWORD): THandle;
  external 'OpenProcess@kernel32.dll stdcall';
function WaitForSingleObject(Handle: THandle; Milliseconds: DWORD): DWORD;
  external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(Handle: THandle): BOOL;
  external 'CloseHandle@kernel32.dll stdcall';

function OpenAfterUpdate: Boolean;
begin
  Result := ExpandConstant('{param:AETHEROPEN|0}') = '1';
end;

// Aether passes its process ID when it starts an update. Wait for it to save
// and exit. Never close it by force.
function InitializeSetup: Boolean;
var
  Pid: Integer;
  Handle: THandle;
  Waited: DWORD;
begin
  Result := True;
  Pid := StrToIntDef(ExpandConstant('{param:AETHERPID|0}'), 0);
  if Pid <= 0 then Exit;
  Handle := OpenProcess($00100000, False, Pid);
  if Handle = 0 then Exit;
  Waited := WaitForSingleObject(Handle, 120000);
  CloseHandle(Handle);
  if Waited = 0 then Exit;
  Result := False;
  SuppressibleMsgBox('Aether is still closing, so nothing was changed. ' +
    'Open Aether and install the update again.', mbError, MB_OK, IDOK);
end;

// The x64 image engine was linked with MSVC 14.44 and uses OpenMP.
// Microsoft services this runtime separately. Never fetch or run another
// installer, and only open the documentation after an explicit request.
function RuntimeReady: Boolean;
var
  Major, Minor, Revision, Build: Word;
begin
  Result := False;
  if not GetVersionComponents(ExpandConstant('{sys}\msvcp140.dll'),
    Major, Minor, Revision, Build) then Exit;
  Result :=
    (Major = 14) and (Minor >= 44) and
    FileExists(ExpandConstant('{sys}\vcruntime140.dll')) and
    FileExists(ExpandConstant('{sys}\vcruntime140_1.dll')) and
    FileExists(ExpandConstant('{sys}\msvcp140_codecvt_ids.dll')) and
    FileExists(ExpandConstant('{sys}\vcomp140.dll'));
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ErrorCode: Integer;
  Notice: String;
begin
  Result := '';
  if RuntimeReady then Exit;
  Notice :=
    'The bundled chat and image engines need Microsoft Visual C++ v14 Redistributable for x64 (14.44 or later).' + #13#10 +
    'Setup can continue. Install or repair the latest x64 package from Microsoft before starting Aether.' + #13#10 +
    'https://aka.ms/vc14/vc_redist.x64.exe';
  Log(Notice);
  if WizardSilent then Exit;
  if SuppressibleMsgBox(Notice + #13#10#13#10 +
    'Open the Microsoft download instructions in your browser?', mbConfirmation,
    MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
  begin
    if not ShellExec('open',
      'https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist',
      '', '', SW_SHOWNORMAL, ewNoWait, ErrorCode) then
      Log(SysErrorMessage(ErrorCode));
  end;
end;
