; Installer of Wodzik, compiled by tools/build_exe.py with Inno Setup 6 (ISCC.exe).
; Per-user install: no administrator rights, files in %LOCALAPPDATA%\Programs\Wodzik.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\Wodzik"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist"
#endif
#ifndef IconFile
  #define IconFile "..\build\wodzik.ico"
#endif

[Setup]
AppId={{7B0D3E7C-5A4E-4C1B-9E35-6F2B8D9A1C42}
AppName=Wodzik
AppVersion={#AppVersion}
AppVerName=Wodzik {#AppVersion}
AppPublisher=Paweł Giziński
AppPublisherURL=https://wodzik.app
AppCopyright=(c) 2026 Paweł Giziński
; file version of the setup exe: product name and version on every file that gets code signed
VersionInfoVersion={#AppVersion}
VersionInfoProductName=Wodzik
VersionInfoProductVersion={#AppVersion}
VersionInfoDescription=Wodzik - instalator
DefaultDirName={autopf}\Wodzik
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={#OutputDir}
OutputBaseFilename=Wodzik-{#AppVersion}-setup
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\Wodzik.exe
UninstallDisplayName=Wodzik
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; the running keyboard holds this mutex; setup and uninstall ask to close it first
AppMutex=Wodzik.SingleInstance
CloseApplications=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "polish"; MessagesFile: "compiler:Languages\Polish.isl"

[Tasks]
Name: "autostart"; Description: "Uruchamiaj Wodzika razem z systemem Windows"; GroupDescription: "Dodatkowo:"
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; files of the previous version that the new one no longer has
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\Wodzik"; Filename: "{app}\Wodzik.exe"
Name: "{autodesktop}\Wodzik"; Filename: "{app}\Wodzik.exe"; Tasks: desktopicon

[Registry]
; the same value the program writes when "start with Windows" is switched on in its settings
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Wodzik"; ValueData: """{app}\Wodzik.exe"" --minimized"; Tasks: autostart
; removed on uninstall also when it was switched on later in the settings
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "Wodzik"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\Wodzik.exe"; Description: "{cm:LaunchProgram,Wodzik}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; dictionary indexes: derived data, rebuilt on the next start
Type: filesandordirs; Name: "{localappdata}\Wodzik"

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Data: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    Data := ExpandConstant('{userappdata}\Wodzik');
    if DirExists(Data) and (SuppressibleMsgBox(
        'Usunąć także słownik osobisty, makra i ustawienia Wodzika?' + #13#10 + #13#10 +
        'Jeśli je zostawisz, wrócą po ponownej instalacji.',
        mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES) then
      DelTree(Data, True, True, True);
  end;
end;
