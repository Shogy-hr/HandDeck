; HandDeck setup (Inno Setup 6). Built by .github/workflows/setup.yml from build/stage (installer/stage.py).
; Installs for the current Windows user only: no administrator rights, no UAC prompt.

#ifndef HD_VERSION
  #define HD_VERSION "0.0.0"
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
VersionInfoVersion={#HD_VERSION}.0
VersionInfoProductName=HandDeck
VersionInfoProductVersion={#HD_VERSION}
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
WizardSmallImageFile=wizard-small-55.bmp,wizard-small-64.bmp,wizard-small-83.bmp,wizard-small-110.bmp,wizard-small-138.bmp
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; an update closes the running HandDeck (SteamVR and the game keep running); the setup starts the new one
CloseApplications=force
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "Desktop shortcut ""SC HandDeck"""; GroupDescription: "Shortcuts:"

[InstallDelete]
; the program files are replaced whole on every update; config.ini, hand_offsets.json, logs and local\ stay
Type: filesandordirs; Name: "{app}\app\handdeck"
Type: filesandordirs; Name: "{app}\py"

[Files]
Source: "..\build\stage\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\HandDeck"; Filename: "{app}\py\pythonw.exe"; Parameters: """{app}\app\handdeck\main.py"""; WorkingDir: "{app}"; IconFilename: "{app}\handdeck.ico"; Comment: "Star Citizen finger panel for SteamVR (unofficial)"
Name: "{group}\HandDeck demo (no game needed)"; Filename: "{app}\py\pythonw.exe"; Parameters: """{app}\app\handdeck\main.py"" --demo"; WorkingDir: "{app}"; IconFilename: "{app}\handdeck.ico"
Name: "{group}\Stop HandDeck"; Filename: "{app}\py\pythonw.exe"; Parameters: """{app}\app\handdeck\main.py"" --stop"; WorkingDir: "{app}"; IconFilename: "{app}\handdeck.ico"; Comment: "Closes HandDeck; SteamVR and the game keep running"
Name: "{group}\HandDeck folder (settings and log)"; Filename: "{app}"
Name: "{group}\Read me"; Filename: "{app}\README.txt"
Name: "{group}\Support HandDeck - Buy Me a Coffee"; Filename: "https://buymeacoffee.com/shogy_hr"; Comment: "Voluntary support for ShoGy-HR, the maker of HandDeck (opens the website)"
Name: "{group}\Uninstall HandDeck"; Filename: "{uninstallexe}"
Name: "{autodesktop}\SC HandDeck"; Filename: "{app}\py\pythonw.exe"; Parameters: """{app}\app\handdeck\main.py"""; WorkingDir: "{app}"; IconFilename: "{app}\handdeck.ico"; Tasks: desktopicon

[Run]
; normal install: a "Start HandDeck" tick on the last page
Filename: "{app}\py\pythonw.exe"; Parameters: """{app}\app\handdeck\main.py"""; WorkingDir: "{app}"; Description: "Start HandDeck"; Flags: nowait postinstall skipifsilent
; not ticked: opens the page only if the player ticks it
Filename: "https://buymeacoffee.com/shogy_hr"; Description: "Support HandDeck - Buy Me a Coffee (opens the website)"; Flags: postinstall shellexec skipifsilent unchecked nowait
; update from inside HandDeck (silent): start the new HandDeck straight away
Filename: "{app}\py\pythonw.exe"; Parameters: """{app}\app\handdeck\main.py"" --updated"; WorkingDir: "{app}"; Flags: nowait; Check: SilentUpdate
; first install without questions (/SILENT): start it too
Filename: "{app}\py\pythonw.exe"; Parameters: """{app}\app\handdeck\main.py"""; WorkingDir: "{app}"; Flags: nowait; Check: SilentFirst

[UninstallRun]
Filename: "{app}\py\pythonw.exe"; Parameters: """{app}\app\handdeck\main.py"" --stop"; WorkingDir: "{app}"; Flags: runhidden waituntilterminated; RunOnceId: "StopHandDeck"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\py"

[Code]
var
  WasInstalled: Boolean;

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
