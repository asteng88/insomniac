; Inno Setup 6 installer script for Insomniac (Windows x64)
; Compiles via ISCC.exe in GitHub Actions with high-resolution insomniac.ico embedded.

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

#define AppName "Insomniac"
#define AppPublisher "Station 88 (asteng88)"
#define AppURL "https://github.com/asteng88/insomniac"
#define AppExeName "Insomniac.exe"

[Setup]
AppId={{8C9E5A1B-4D7E-4D12-9F2A-7E3A88A12001}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}/issues
AppUpdatesURL={#AppURL}/releases
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
LicenseFile=..\..\LICENSE
OutputDir=..\..\release-artifacts
OutputBaseFilename=Insomniac-{#AppVersion}-windows-x64-setup
SetupIconFile=..\..\insomniac\assets\insomniac.ico
UninstallDisplayIcon={app}\{#AppExeName}
UninstallDisplayName={#AppName}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "autostart"; Description: "Run {#AppName} automatically when Windows starts (minimized to system tray)"; GroupDescription: "Startup options:"; Flags: unchecked

[Files]
Source: "..\..\dist\Insomniac\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Parameters: "--minimized"; IconFilename: "{app}\{#AppExeName}"; Comment: "Keep your screen awake and prevent sleep"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Parameters: "--minimized"; IconFilename: "{app}\{#AppExeName}"; Tasks: desktopicon; Comment: "Keep your screen awake and prevent sleep"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Insomniac"; ValueData: """{app}\{#AppExeName}"" --minimized"; Flags: uninsdeletevalue; Tasks: autostart

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Run]
Filename: "{app}\{#AppExeName}"; Parameters: "--minimized"; Description: "Launch {#AppName} (minimized to system tray)"; Flags: nowait postinstall skipifsilent
