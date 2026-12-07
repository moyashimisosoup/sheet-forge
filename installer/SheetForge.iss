#ifndef PublishDir
  #error PublishDir is required
#endif
#ifndef OutputDirPath
  #error OutputDirPath is required
#endif
#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif
#ifndef VersionRank
  #define VersionRank "100"
#endif

[Setup]
AppId={{5A8E4072-6D31-4C51-BB58-EF64343A38C7}
AppName=Sheet Forge
AppVersion={#AppVersion}
AppVerName=Sheet Forge {#AppVersion} evaluation
AppPublisher=Sheet Forge
DefaultDirName={localappdata}\Programs\Sheet Forge
DefaultGroupName=Sheet Forge
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
DisableDirPage=no
DisableProgramGroupPage=no
AllowRootDirectory=no
AllowNetworkDrive=no
AllowUNCPath=no
AppendDefaultDirName=no
AppMutex=Local\SheetForge.App
SetupMutex=Local\SheetForge.Setup
CloseApplications=no
RestartApplications=no
UninstallDisplayIcon={app}\versions\{#AppVersion}\SheetForge.exe
OutputDir={#OutputDirPath}
OutputBaseFilename=SheetForge-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
VersionInfoVersion={#AppVersion}.0
VersionInfoProductName=Sheet Forge
VersionInfoProductVersion={#AppVersion}.0
VersionInfoDescription=Sheet Forge Setup
#ifdef SignedBuild
SignTool=sheetforge
SignedUninstaller=yes
#endif

[Languages]
Name: "japanese"; MessagesFile: "compiler:Languages\Japanese.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
japanese.Desktop=デスクトップにショートカットを作成
japanese.Startup=Windowsサインイン時に起動
japanese.Launch=Sheet Forgeを起動
japanese.SafePath=LocalAppData\Programs配下の専用の空フォルダーを選択してください。リンク先や他のデータ領域は使用できません。
japanese.Existing=既存のインストール先を使用してください。同版・旧版の上書きはできません。
japanese.Uninstall=更新候補・設定・ユーザーのExcelは保持されます。インストール済みプログラムとショートカットを削除します。
english.Desktop=Create a desktop shortcut
english.Startup=Start when signing in
english.Launch=Launch Sheet Forge
english.SafePath=Choose an empty dedicated directory under LocalAppData\Programs. Links are not allowed.
english.Existing=Use the registered directory and a strictly newer version.
english.Uninstall=User workbooks, settings and update inbox are retained.

[Tasks]
Name: "desktopicon"; Description: "{cm:Desktop}"
Name: "startup"; Description: "{cm:Startup}"; Flags: unchecked

[Files]
Source: "{#PublishDir}\*"; DestDir: "{app}\versions\{#AppVersion}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Sheet Forge"; Filename: "{app}\versions\{#AppVersion}\SheetForge.exe"; WorkingDir: "{app}\versions\{#AppVersion}"
Name: "{userdesktop}\Sheet Forge"; Filename: "{app}\versions\{#AppVersion}\SheetForge.exe"; Tasks: desktopicon
Name: "{userstartup}\Sheet Forge"; Filename: "{app}\versions\{#AppVersion}\SheetForge.exe"; Tasks: startup

[Registry]
Root: HKCU; Subkey: "Software\Sheet Forge\Installer"; ValueType: string; ValueName: "InstallDir"; ValueData: "{app}"; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKCU; Subkey: "Software\Sheet Forge\Installer"; ValueType: string; ValueName: "Version"; ValueData: "{#AppVersion}"; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Sheet Forge\Installer"; ValueType: dword; ValueName: "VersionRank"; ValueData: "{#VersionRank}"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\versions\{#AppVersion}\SheetForge.exe"; Description: "{cm:Launch}"; Flags: nowait postinstall skipifsilent runasoriginaluser unchecked

[Code]
function GetFileAttributesW(Path: String): LongWord;
  external 'GetFileAttributesW@kernel32.dll stdcall';
function GetDriveTypeW(Path: String): Integer;
  external 'GetDriveTypeW@kernel32.dll stdcall';

function GetLongPathNameW(ShortPath: String; LongPath: String; BufferLen: LongWord): LongWord;
  external 'GetLongPathNameW@kernel32.dll stdcall';

function Canonical(Path: String): String;
var Buf: String; N: LongWord;
begin
  Result := Lowercase(ExpandFileName(Path));
  SetLength(Buf,32768);
  N := GetLongPathNameW(Result,Buf,32768);
  if (N > 0) and (N < 32768) then begin
    SetLength(Buf,N);
    Result := Lowercase(Buf);
  end;
  while (Length(Result) > 3) and (Result[Length(Result)] = '\') do
    Delete(Result, Length(Result), 1);
end;

function NoLinks(Path: String): Boolean;
var Attr: LongWord; Parent: String;
begin
  Result := False;
  Path := Canonical(Path);
  while Length(Path) >= 3 do begin
    Attr := GetFileAttributesW(Path);
    if Attr <> $FFFFFFFF then begin
      if ((Attr and $400) <> 0) or ((Attr and $10) = 0) then Exit;
    end;
    Parent := ExtractFileDir(Path);
    if (Parent = Path) or (Length(Parent) < 3) then Break;
    Path := Parent;
  end;
  Result := True;
end;

function EmptyDir(Path: String): Boolean;
var R: TFindRec;
begin
  Result := True;
  if not DirExists(Path) then Exit;
  if FindFirst(AddBackslash(Path) + '*', R) then begin
    try
      repeat
        if (R.Name <> '.') and (R.Name <> '..') then begin
          Result := False;
          Exit;
        end;
      until not FindNext(R);
    finally
      FindClose(R);
    end;
  end;
end;

function SafeTree(Path: String; Depth: Integer; var Count: Integer): Boolean;
var R: TFindRec; Child: String; Attr: LongWord;
begin
  Result := False;
  if Depth > 40 then Exit;
  if FindFirst(AddBackslash(Path) + '*', R) then begin
    try
      repeat
        if (R.Name <> '.') and (R.Name <> '..') then begin
          Count := Count + 1;
          if Count > 20000 then Exit;
          Child := AddBackslash(Path) + R.Name;
          Attr := GetFileAttributesW(Child);
          if (Attr = $FFFFFFFF) or ((Attr and $400) <> 0) then Exit;
          if ((Attr and $10) <> 0) and (not SafeTree(Child, Depth+1, Count)) then Exit;
        end;
      until not FindNext(R);
    finally
      FindClose(R);
    end;
  end;
  Result := True;
end;

function RegisteredDir(var Path: String): Boolean;
begin
  Result := RegQueryStringValue(HKCU, 'Software\Sheet Forge\Installer', 'InstallDir', Path);
end;

function CheckDestination(Path: String): String;
var Existing, Programs, Drive, NewVersionDir: String; Rank: Cardinal; Count: Integer;
begin
  Result := CustomMessage('SafePath');
  Path := Canonical(Path);
  Programs := Canonical(ExpandConstant('{localappdata}\Programs'));
  Drive := ExtractFileDrive(Path);
  if (Length(Drive) <> 2) or (GetDriveTypeW(AddBackslash(Drive)) <> 3) then Exit;
  if (Pos(AddBackslash(Programs), Path) <> 1) or (Length(Path) > 180) then Exit;
  if Pos(':', Copy(Path, 3, Length(Path))) <> 0 then Exit;
  if not NoLinks(Path) then Exit;
  NewVersionDir := AddBackslash(Path) + 'versions\{#AppVersion}';
  if not NoLinks(NewVersionDir) then Exit;
  if RegisteredDir(Existing) then begin
    Result := CustomMessage('Existing');
    if Canonical(Existing) <> Path then Exit;
    if not RegQueryDWordValue(HKCU, 'Software\Sheet Forge\Installer', 'VersionRank', Rank) then Exit;
    if Rank >= {#VersionRank} then Exit;
    Count := 0;
    if not SafeTree(Path,0,Count) then Exit;
    if DirExists(NewVersionDir) or FileExists(NewVersionDir) then Exit;
  end else if not EmptyDir(Path) then Exit;
  Result := '';
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var S: String;
begin
  Result := True;
  if CurPageID = wpSelectDir then begin
    S := CheckDestination(WizardDirValue);
    if S <> '' then begin
      if not WizardSilent then MsgBox(S, mbError, MB_OK);
      Result := False;
    end;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := CheckDestination(WizardDirValue);
end;

function OwnShortcut(LinkPath, Root: String): Boolean;
var Shell, Link: Variant; Target: String;
begin
  Result := False;
  if not FileExists(LinkPath) then Exit;
  try
    Shell := CreateOleObject('WScript.Shell');
    Link := Shell.CreateShortcut(LinkPath);
    Target := Canonical(Link.TargetPath);
    Result := (Pos(AddBackslash(Canonical(Root)) + 'versions\', Target) = 1) and
      (ExtractFileName(Target) = 'sheetforge.exe');
  except
    Result := False;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var Existing: String;
begin
  if (CurStep = ssInstall) and RegisteredDir(Existing) then begin
    if (not WizardIsTaskSelected('startup')) and OwnShortcut(ExpandConstant('{userstartup}\Sheet Forge.lnk'),Existing) then DeleteFile(ExpandConstant('{userstartup}\Sheet Forge.lnk'));
    if (not WizardIsTaskSelected('desktopicon')) and OwnShortcut(ExpandConstant('{userdesktop}\Sheet Forge.lnk'),Existing) then DeleteFile(ExpandConstant('{userdesktop}\Sheet Forge.lnk'));
  end;
end;

procedure InitializeUninstallProgressForm;
begin
  if not UninstallSilent then MsgBox(CustomMessage('Uninstall'), mbInformation, MB_OK);
end;
