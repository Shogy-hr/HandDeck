; HandDeck setup (Inno Setup 6). Built by .github/workflows/setup.yml from build/stage (installer/stage.py).
; Installs for the current Windows user only: no administrator rights, no UAC prompt.

#ifndef HD_VERSION
  #define HD_VERSION "0.0.0"
#endif
#ifndef HD_NUMVER
  #define HD_NUMVER HD_VERSION
#endif

[Setup]
AppId={{8D3F2A61-5B7C-4E2A-9C1D-6F0B3E7A4C25}
AppName=HandDeck
AppVersion={#HD_VERSION}
AppVerName=HandDeck {#HD_VERSION}
AppPublisher=ShoGy-HR (unofficial Star Citizen fan project)
AppPublisherURL=https://shogy-hr.com/handdeck
AppSupportURL=https://shogy-hr.com/handdeck/feedback
AppUpdatesURL=https://github.com/Shogy-hr/HandDeck/releases
AppCopyright=HandDeck by ShoGy-HR, GPL-3.0. Not made or endorsed by Cloud Imperium Games.
VersionInfoVersion={#HD_NUMVER}.0
VersionInfoTextVersion={#HD_VERSION}
VersionInfoProductName=HandDeck
VersionInfoProductVersion={#HD_NUMVER}
VersionInfoProductTextVersion={#HD_VERSION}
VersionInfoDescription=HandDeck setup (Star Citizen finger panel for SteamVR)
VersionInfoCompany=ShoGy-HR
PrivilegesRequired=lowest
DefaultDirName={autopf}\HandDeck
DefaultGroupName=HandDeck
DisableProgramGroupPage=yes
UsePreviousAppDir=yes
InfoBeforeFile=..\build\stage\PRIVACY.txt
OutputDir=..\dist
OutputBaseFilename=HandDeck-Setup-{#HD_VERSION}
SetupIconFile=..\HandDeck\handdeck.ico
UninstallDisplayIcon={app}\handdeck.ico
UninstallDisplayName=HandDeck
WizardStyle=modern
WizardImageFile=wizard-164.bmp,wizard-205.bmp,wizard-246.bmp,wizard-328.bmp,wizard-410.bmp
; installing again where only the log was left is normal: no "folder exists" question
DirExistsWarning=no
WizardSmallImageFile=wizard-small-55.bmp,wizard-small-64.bmp,wizard-small-83.bmp,wizard-small-110.bmp,wizard-small-138.bmp
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; an update closes the running HandDeck (SteamVR and the game keep running); the setup starts the new one
CloseApplications=force
RestartApplications=no

[Messages]
UninstalledAll=HandDeck has been removed.%n%nOnly its log (HandDeck_log.txt) is left in the HandDeck folder, on purpose. Nothing was sent anywhere. If something went wrong, you can attach the log to a bug report at shogy-hr.com/handdeck/feedback. Otherwise just delete the folder.
UninstalledMost=HandDeck has been removed, but some files were still in use and could not be deleted.%n%nThe log (HandDeck_log.txt) is left in the HandDeck folder, on purpose. Nothing was sent anywhere. If something went wrong, you can attach the log to a bug report at shogy-hr.com/handdeck/feedback. You can delete the folder by hand.

[Tasks]
Name: "desktopicon"; Description: "Desktop shortcut ""SC HandDeck"""; GroupDescription: "Shortcuts:"

[InstallDelete]
; the program files are replaced whole on every update; config.ini, hand_offsets.json, logs and local\ stay
Type: filesandordirs; Name: "{app}\app\handdeck"
Type: filesandordirs; Name: "{app}\py"

[Files]
Source: "..\build\stage\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\HandDeck"; Filename: "{app}\py\HandDeck.exe"; Parameters: """{app}\app\handdeck\main.py"""; WorkingDir: "{app}"; IconFilename: "{app}\handdeck.ico"; Comment: "Star Citizen finger panel for SteamVR (unofficial)"
Name: "{group}\HandDeck demo (no game needed)"; Filename: "{app}\py\HandDeck.exe"; Parameters: """{app}\app\handdeck\main.py"" --demo"; WorkingDir: "{app}"; IconFilename: "{app}\handdeck.ico"
Name: "{group}\Stop HandDeck"; Filename: "{app}\py\HandDeck.exe"; Parameters: """{app}\app\handdeck\main.py"" --stop"; WorkingDir: "{app}"; IconFilename: "{app}\handdeck.ico"; Comment: "Closes HandDeck; SteamVR and the game keep running"
Name: "{group}\HandDeck folder (settings and log)"; Filename: "{app}"
Name: "{group}\Read me"; Filename: "{app}\README.txt"
Name: "{group}\Support HandDeck - Buy Me a Coffee"; Filename: "https://buymeacoffee.com/shogy_hr"; Comment: "Voluntary support for ShoGy-HR, the maker of HandDeck (opens the website)"
Name: "{group}\Uninstall HandDeck"; Filename: "{uninstallexe}"
Name: "{autodesktop}\SC HandDeck"; Filename: "{app}\py\HandDeck.exe"; Parameters: """{app}\app\handdeck\main.py"""; WorkingDir: "{app}"; IconFilename: "{app}\handdeck.ico"; Tasks: desktopicon

[Run]
; normal install: a "Start HandDeck" tick on the last page
Filename: "{app}\py\HandDeck.exe"; Parameters: """{app}\app\handdeck\main.py"""; WorkingDir: "{app}"; Description: "Start HandDeck"; Flags: nowait postinstall skipifsilent
; not ticked: opens the page only if the player ticks it
Filename: "https://buymeacoffee.com/shogy_hr"; Description: "Support HandDeck - Buy Me a Coffee (opens the website)"; Flags: postinstall shellexec skipifsilent unchecked nowait
; update from inside HandDeck (silent): start the new HandDeck straight away
Filename: "{app}\py\HandDeck.exe"; Parameters: """{app}\app\handdeck\main.py"" --updated"; WorkingDir: "{app}"; Flags: nowait; Check: SilentUpdate
; first install without questions (/SILENT): start it too
Filename: "{app}\py\HandDeck.exe"; Parameters: """{app}\app\handdeck\main.py"""; WorkingDir: "{app}"; Flags: nowait; Check: SilentFirst

[UninstallRun]
; close HandDeck first (also one still waiting for SteamVR); if it doesn't close, end it, so nothing stays locked
Filename: "{app}\py\HandDeck.exe"; Parameters: """{app}\app\handdeck\main.py"" --stop --force"; WorkingDir: "{app}"; Flags: runhidden waituntilterminated; RunOnceId: "StopHandDeck"

[UninstallDelete]
; everything HandDeck made is removed; only HandDeck_log.txt stays (for a bug report, see the note added to it),
; and files the player put here (layout.json, deck.json from the editor) and the blueprint lists (blueprints_*.json)
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\py"
Type: files; Name: "{app}\config.ini"
Type: files; Name: "{app}\config.ini.unreadable.txt"
Type: files; Name: "{app}\hand_offsets.json"
Type: files; Name: "{app}\finger_calibration.json"
Type: files; Name: "{app}\HandDeck_update_log.txt"
Type: files; Name: "{app}\update_url.txt"
Type: files; Name: "{app}\contracts_cache.json"
Type: files; Name: "{app}\opened.json"
Type: files; Name: "{app}\memory.json"
Type: files; Name: "{app}\memory\README.txt"
Type: dirifempty; Name: "{app}\memory"
; Node.js fetched for JavaScript plugins, and the plugins' logs (the plugins, icon packs and their settings are yours: they stay)
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\plugins\logs"
Type: filesandordirs; Name: "{localappdata}\ShoGy-HandDeck"

[Code]
var
  WasInstalled: Boolean;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Py, Main: String;
  Rc: Integer;
begin
  // a HandDeck that is running (an update, or installing again) is asked to close first, cleanly; SteamVR and the
  // game keep running. Only if it doesn't close does Windows' "close these applications" page come up.
  Py := ExpandConstant('{app}\py\pythonw.exe');
  Main := ExpandConstant('{app}\app\handdeck\main.py');
  if FileExists(Py) and FileExists(Main) then
    Exec(Py, '"' + Main + '" --stop', ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Rc);
  Result := '';
end;

function InitializeSetup(): Boolean;
begin
  WasInstalled := RegValueExists(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{8D3F2A61-5B7C-4E2A-9C1D-6F0B3E7A4C25}_is1', 'UninstallString');
  Result := True;
end;

function SilentUpdate(): Boolean;
begin
  Result := WizardSilent and WasInstalled;
end;

function SilentFirst(): Boolean;
begin
  Result := WizardSilent and not WasInstalled;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  LogPath, Note: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    LogPath := ExpandConstant('{app}\HandDeck_log.txt');
    if FileExists(LogPath) then
    begin
      Note := #13#10 + '==== HandDeck was uninstalled (' + GetDateTimeString('yyyy-mm-dd hh:nn', '-', ':') + ') ====' + #13#10 +
        'Everything else of HandDeck has been removed. This log was kept on purpose.' + #13#10 +
        'HandDeck never sends this log or anything else by itself.' + #13#10 +
        'If you uninstalled because something went wrong, you can attach this file to a bug report:' + #13#10 +
        '  https://shogy-hr.com/handdeck/feedback  (or https://github.com/Shogy-hr/HandDeck/issues)' + #13#10 +
        'Otherwise you can simply delete this file and its folder.' + #13#10;
      SaveStringToFile(LogPath, Note, True);
    end;
  end;
end;
