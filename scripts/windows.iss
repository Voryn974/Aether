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
; The same dark look as the app and its uninstaller window. Windows high contrast
; still takes over. The colors match aether/uninstall.py.
WizardStyle=modern dark hidebevels includetitlebar
WizardBackColor=#0b0c11
WizardImageFile=..\assets\setup\side.png
WizardSmallImageFile=..\assets\setup\mark.png
WizardSmallImageBackColor=#0b0c11
DisableWelcomePage=no
DisableReadyPage=yes
Compression=lzma2/normal
SolidCompression=yes
CloseApplications=yes
RestartApplications=no

[Messages]
SetupWindowTitle={#Product} Setup
WelcomeLabel1=Install {#Product}
WelcomeLabel2=Version {#DisplayVersion}%n%nYour private AI workspace. It installs for your Windows account only and needs no administrator password.
WizardSelectDir=Choose a folder
SelectDirDesc=Aether creates its own folder there.
SelectDirLabel3=Setup installs {#Product} in this folder.
SelectDirBrowseLabel=Choose Browse to pick another one.
WizardInstalling=Installing {#Product}
InstallingLabel=This usually takes a minute or two.
FinishedHeadingLabel={#Product} is ready
FinishedLabelNoIcons=Find it in the Start menu whenever you need it.
FinishedLabel=Find it in the Start menu whenever you need it.
ClickNext=
ClickFinish=
ConfirmUninstall=Remove %1 from this computer?%n%nYour profiles, settings, records and downloaded models are kept.
UninstallAppFullTitle=Uninstall %1
UninstallStatusLabel=Removing %1.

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

// Aether passes its process ID when it starts Setup or the uninstaller. Wait for
// it to save and exit. Never close it by force.
function AetherClosed: Boolean;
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
  Result := Waited = 0;
end;

function InitializeSetup: Boolean;
begin
  Result := AetherClosed;
  if not Result then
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

// The first page holds every choice: the folder, the shortcut and Install. The
// standard folder page opens only on request, and keeps all of Setup's checks.
var
  FolderLabel, NoteLabel: TNewStaticText;
  FolderButton, RuntimeButton: TNewButton;
  ShortcutBox: TNewCheckBox;
  PreviousVersion, FolderBefore: String;
  ChoosingFolder: Boolean;

procedure OpenRuntimePage(Sender: TObject);
var
  ErrorCode: Integer;
begin
  if not ShellExec('open',
    'https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist',
    '', '', SW_SHOWNORMAL, ewNoWait, ErrorCode) then
    Log(SysErrorMessage(ErrorCode));
end;

procedure ChooseFolder(Sender: TObject);
begin
  ChoosingFolder := True;
  FolderBefore := WizardForm.DirEdit.Text;
  WizardForm.NextButton.OnClick(WizardForm.NextButton);
end;

procedure InitializeWizard;
var
  Page: TNewNotebookPage;
  Left, Width, Bottom: Integer;
  Key, Tasks: String;
begin
  Key := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\local.aether.desktop.{#Edition}_is1';
  RegQueryStringValue(HKCU, Key, 'DisplayVersion', PreviousVersion);
  RegQueryStringValue(HKCU, Key, 'Inno Setup: Selected Tasks', Tasks);

  Page := WizardForm.WelcomePage;
  Left := WizardForm.WelcomeLabel1.Left;
  Width := WizardForm.WelcomeLabel1.Width;
  Bottom := Page.ClientHeight - ScaleY(16);
  WizardForm.WelcomeLabel1.Font.Size := 18;
  WizardForm.FinishedHeadingLabel.Font.Size := 18;

  // Setup adds blank lines to this title and text. The layout below spaces them.
  WizardForm.WelcomeLabel1.Caption := Trim(WizardForm.WelcomeLabel1.Caption);
  WizardForm.WelcomeLabel2.Caption := Trim(WizardForm.WelcomeLabel2.Caption);
  if PreviousVersion <> '' then
  begin
    if PreviousVersion = '{#DisplayVersion}' then
    begin
      WizardForm.WelcomeLabel1.Caption := 'Reinstall {#Product}';
      WizardForm.WelcomeLabel2.Caption := 'Version {#DisplayVersion} is already installed. ' +
        'Setup puts its files back.';
    end
    else
    begin
      WizardForm.WelcomeLabel1.Caption := 'Update {#Product}';
      WizardForm.WelcomeLabel2.Caption := 'Version ' + PreviousVersion +
        ' is installed. Setup replaces it with {#DisplayVersion}.';
    end;
    WizardForm.WelcomeLabel2.Caption := WizardForm.WelcomeLabel2.Caption + #13#10#13#10 +
      'Your saved chats, profiles, settings and models stay where they are.';
  end;
  WizardForm.WelcomeLabel1.AdjustHeight;
  WizardForm.WelcomeLabel2.Top := WizardForm.WelcomeLabel1.Top +
    WizardForm.WelcomeLabel1.Height + ScaleY(8);
  WizardForm.WelcomeLabel2.AdjustHeight;

  ShortcutBox := TNewCheckBox.Create(Page);
  ShortcutBox.Parent := Page;
  ShortcutBox.Checked := Pos('desktopicon', Tasks) > 0;
  ShortcutBox.Caption := 'Create a &desktop shortcut';
  ShortcutBox.SetBounds(Left, Bottom - ScaleY(20), Width, ScaleY(20));
  ShortcutBox.Anchors := [akLeft, akRight, akBottom];

  FolderButton := TNewButton.Create(Page);
  FolderButton.Parent := Page;
  FolderButton.Caption := '&Change...';
  FolderButton.SetBounds(Left + Width - ScaleX(75), ShortcutBox.Top - ScaleY(50),
    ScaleX(75), WizardForm.NextButton.Height);
  FolderButton.Anchors := [akRight, akBottom];
  FolderButton.OnClick := @ChooseFolder;
  // An update stays in the folder it is already in.
  FolderButton.Visible := PreviousVersion = '';

  FolderLabel := TNewStaticText.Create(Page);
  FolderLabel.Parent := Page;
  FolderLabel.AutoSize := False;
  FolderLabel.WordWrap := True;
  FolderLabel.ShowAccelChar := False;
  FolderLabel.SetBounds(Left, ShortcutBox.Top - ScaleY(56),
    Width - ScaleX(87), ScaleY(44));
  FolderLabel.Anchors := [akLeft, akRight, akBottom];

  // Shown at the end only when Microsoft's runtime is missing.
  Page := WizardForm.FinishedPage;
  RuntimeButton := TNewButton.Create(Page);
  RuntimeButton.Parent := Page;
  RuntimeButton.Caption := '&Get it from Microsoft';
  RuntimeButton.SetBounds(Left, Bottom - WizardForm.NextButton.Height,
    ScaleX(150), WizardForm.NextButton.Height);
  RuntimeButton.Anchors := [akLeft, akBottom];
  RuntimeButton.OnClick := @OpenRuntimePage;
  RuntimeButton.Visible := False;

  NoteLabel := TNewStaticText.Create(Page);
  NoteLabel.Parent := Page;
  NoteLabel.AutoSize := False;
  NoteLabel.WordWrap := True;
  NoteLabel.Caption := 'To run models on this computer, Aether also needs the Microsoft Visual C++ ' +
    'runtime (x64, 14.44 or later). It is missing or out of date.';
  NoteLabel.SetBounds(Left, RuntimeButton.Top - ScaleY(64), Width, ScaleY(56));
  NoteLabel.Anchors := [akLeft, akRight, akBottom];
  NoteLabel.Visible := False;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  // A silent update keeps every standard page, so nothing about it changes.
  Result := False;
  if WizardSilent then Exit;
  if PageID = wpSelectDir then
    Result := not ChoosingFolder
  else if PageID = wpSelectTasks then
  begin
    // Setup fills its task list just before this call. An earlier choice is lost.
    if ShortcutBox.Checked then
      WizardSelectTasks('desktopicon')
    else
      WizardSelectTasks('!desktopicon');
    Result := True;
  end;
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpWelcome then
  begin
    ChoosingFolder := False;
    FolderLabel.Caption := 'Installs to' + #13#10 + MinimizePathName(
      WizardForm.DirEdit.Text, FolderLabel.Font, FolderLabel.Width - ScaleX(4)) + #13#10 +
      'Uses about {#PayloadText}';
    WizardForm.ActiveControl := WizardForm.NextButton;
    if PreviousVersion <> '' then
      WizardForm.NextButton.Caption := '&Update'
    else
      WizardForm.NextButton.Caption := '&Install';
  end
  else if CurPageID = wpSelectDir then
    WizardForm.NextButton.Caption := '&Install'
  else if CurPageID = wpFinished then
  begin
    // Cancel is gone here, so Finish takes its place.
    WizardForm.NextButton.Left := WizardForm.CancelButton.Left;
    NoteLabel.Visible := not RuntimeReady;
    RuntimeButton.Visible := NoteLabel.Visible;
  end;
end;

function BackButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  // Going back drops a folder that Setup has not checked yet.
  if CurPageID = wpSelectDir then WizardForm.DirEdit.Text := FolderBefore;
end;

function EnoughSpace: Boolean;
var
  Free, Total: Int64;
begin
  Result := not GetSpaceOnDisk64(ExtractFileDrive(WizardForm.DirEdit.Text), Free, Total) or
    (Free >= {#PayloadSize});
  if not Result then
    Result := MsgBox('This drive may not have enough free space. {#Product} needs about ' +
      '{#PayloadText}.' + #13#10#13#10 + 'Continue anyway?',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if WizardSilent or (CurPageID <> wpWelcome) then Exit;
  // The folder page has its own check. An update mostly reuses its space.
  if not ChoosingFolder and (PreviousVersion = '') then Result := EnoughSpace;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  // The last page explains this. Never fetch or run Microsoft's installer.
  if not RuntimeReady then
    Log('The bundled engines need the Microsoft Visual C++ v14 Redistributable for x64 (14.44 or later).');
end;

// Installed apps runs unins000.exe. Let Aether's own window show what is stored
// and ask what to remove. It deletes nothing without a second confirmation, and
// then calls this uninstaller again with /SILENT for the program itself. If the
// window cannot open, the standard uninstaller continues and keeps all data.
function InitializeUninstall: Boolean;
var
  Program_: String;
  ErrorCode, Attempt: Integer;
begin
  if UninstallSilent then
  begin
    Result := AetherClosed;
    Exit;
  end;
  Result := True;
  Program_ := ExpandConstant('{app}\Aether\Aether.exe');
  if not FileExists(Program_) or
    not Exec(Program_, '--uninstall', GetEnv('USERPROFILE'), SW_SHOWNORMAL, ewNoWait, ErrorCode) then
    Exit;
  for Attempt := 1 to 300 do
  begin
    if CheckForMutexes('AetherUninstall{#Edition}') then
    begin
      Result := False;
      Exit;
    end;
    Sleep(100);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Notice: String;
begin
  // Aether's window has closed by now, so report the result here.
  if (CurUninstallStep <> usDone) or (ExpandConstant('{param:AETHERPID|0}') = '0') then Exit;
  Notice := '{#Product} was removed.';
  if FileExists(ExpandConstant('{app}\Aether\Aether.exe')) then
    Notice := 'Windows could not remove all of {#Product}. Restart your computer, then ' +
      'uninstall it again from Installed apps.'
  else if DirExists(AddBackslash(GetEnv('USERPROFILE')) + '.aether') then
    Notice := Notice + #13#10#13#10 + 'The data you kept is in ' +
      AddBackslash(GetEnv('USERPROFILE')) + '.aether.';
  SuppressibleMsgBox(Notice, mbInformation, MB_OK, IDOK);
end;
