; Installer for one user, so no administrator password is needed.
; iscc /DVersion=1.2.3 /DSource=C:\folder\from\build_windows.py packaging\windows\setup.iss
[Setup]
AppId={{6E0B5B0C-4C2E-4C55-9B0B-0C8B9C7D1A52}
AppName=PiMC Launcher
AppVersion={#Version}
AppPublisher=chezz24133
AppPublisherURL=https://github.com/chezz24133/pi-mc-launcher
DefaultDirName={localappdata}\Programs\PiMC Launcher
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
SetupIconFile={#Source}\share\pimc-launcher\icon.ico
UninstallDisplayIcon={app}\bin\PiMC-Launcher.exe
OutputDir=..\..\dist
OutputBaseFilename=PiMC-Launcher-{#Version}-windows-x86_64-setup

[Tasks]
Name: desktopicon; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[InstallDelete]
; files that a new version no longer has
Type: filesandordirs; Name: "{app}\bin"
Type: filesandordirs; Name: "{app}\lib"
Type: filesandordirs; Name: "{app}\share"

[Files]
Source: "{#Source}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\PiMC Launcher"; Filename: "{app}\bin\PiMC-Launcher.exe"; AppUserModelID: "dev.local.PiMcLauncher"
Name: "{autodesktop}\PiMC Launcher"; Filename: "{app}\bin\PiMC-Launcher.exe"; AppUserModelID: "dev.local.PiMcLauncher"; Tasks: desktopicon

[Run]
Filename: "{app}\bin\PiMC-Launcher.exe"; Description: "{cm:LaunchProgram,PiMC Launcher}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\bin\PiMC-Launcher.exe"; Flags: nowait; Check: IsUpdate

[Registry]
; the launcher sets it itself, for links to parties
Root: HKCU; Subkey: "Software\Classes\pimc"; Flags: dontcreatekey uninsdeletekey

[UninstallDelete]
Type: files; Name: "{userstartup}\PiMC Launcher.lnk"

[Code]
function IsUpdate: Boolean;
begin
  Result := ExpandConstant('{param:update|no}') = 'yes';
end;

{ It may run in the background, without a window }
procedure QuitLauncher;
var
  Code, Tries: Integer;
begin
  if not CheckForMutexes('PiMCLauncherRunning') then
    Exit;
  Exec(ExpandConstant('{app}\bin\PiMC-Launcher.exe'), '--quit', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Tries := 0;
  while CheckForMutexes('PiMCLauncherRunning') and (Tries < 50) do
  begin
    Sleep(200);
    Tries := Tries + 1;
  end;
end;

function InitializeUninstall: Boolean;
begin
  QuitLauncher;
  Result := True;
end;

{ The launcher starts this installer to update itself, and then closes }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Tries: Integer;
begin
  if not IsUpdate then
    QuitLauncher;
  Tries := 0;
  while CheckForMutexes('PiMCLauncherRunning') and (Tries < 150) do
  begin
    Sleep(200);
    Tries := Tries + 1;
  end;
  if CheckForMutexes('PiMCLauncherRunning') then
    Result := 'PiMC Launcher is still open. Close it, then try again.';
end;
