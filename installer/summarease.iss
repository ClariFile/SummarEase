; Inno Setup script: turns dist\SummarEase (from summarease.spec) into a setup for another Windows computer.
; Build: installer\build.cmd. Installs for the current user only (no administrator), with a Start-menu shortcut,
; an optional desktop shortcut and an uninstaller. With the AI model the files pass 2 GB, so the setup comes as
; SummarEase-Setup.exe plus .bin parts: copy the whole output folder.

#define AppName "SummarEase"
#define AppVersion "0.1"

[Setup]
AppId={{6C47FF00-5E4A-4E5A-9C1F-C1A41F11E000}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=ClariFile
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist\installer
OutputBaseFilename=SummarEase-Setup
SetupIconFile=..\assets\icons\summarease\summarease.ico
UninstallDisplayIcon={app}\SummarEase.exe
LicenseFile=..\LICENSE
Compression=lzma2/fast
SolidCompression=no
DiskSpanning=yes
DiskSliceSize=max
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\SummarEase\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\SummarEase.exe"; AppUserModelID: "ClariFile.SummarEase"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\SummarEase.exe"; AppUserModelID: "ClariFile.SummarEase"; Tasks: desktopicon

[Run]
Filename: "{app}\SummarEase.exe"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
