; Inno Setup script for KAOS. Built by packaging/build.py on Windows:
;   iscc /DAppVersion=3.0.0 /DSourceDir=dist\KAOS /DOutputDir=dist packaging\windows\kaos.iss
; Installs for the current user (no administrator prompt), adds the `kaos`
; command to the user's PATH, and offers to run the first-time check.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\..\dist\KAOS"
#endif
#ifndef OutputDir
  #define OutputDir "..\..\dist"
#endif

[Setup]
AppId={{6B1E3C0A-7C2B-4E55-9A52-4B41C0F5D2A1}
AppName=KAOS
AppVersion={#AppVersion}
AppPublisher=KAOS
AppPublisherURL=https://github.com/canivel/kaos
DefaultDirName={localappdata}\Programs\KAOS
DefaultGroupName=KAOS
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={#OutputDir}
OutputBaseFilename=KAOS-Setup-{#AppVersion}
SetupIconFile={#SourceDir}\_internal\kaos\ui\static\kaos.ico
UninstallDisplayIcon={app}\kaos-app.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ChangesEnvironment=yes
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "addtopath"; Description: "Add the kaos command to my PATH (for terminals)"; GroupDescription: "Command line:"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\KAOS"; Filename: "{app}\kaos-app.exe"
Name: "{group}\KAOS check and fix"; Filename: "{cmd}"; Parameters: "/k ""{app}\kaos.exe"" doctor fix"
Name: "{userdesktop}\KAOS"; Filename: "{app}\kaos-app.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Environment"; ValueType: expandsz; ValueName: "Path"; \
    ValueData: "{olddata};{app}"; Tasks: addtopath; Check: NeedsAddPath(ExpandConstant('{app}'))

[Run]
Filename: "{cmd}"; Parameters: "/k ""{app}\kaos.exe"" doctor fix"; \
    Description: "Check this computer and install what KAOS needs (Git, an agent)"; \
    Flags: postinstall nowait skipifsilent
Filename: "{app}\kaos-app.exe"; Description: "Open KAOS"; Flags: postinstall nowait skipifsilent unchecked

[Code]
function NeedsAddPath(Param: string): Boolean;
var
  OrigPath: string;
begin
  if not RegQueryStringValue(HKEY_CURRENT_USER, 'Environment', 'Path', OrigPath) then
  begin
    Result := True;
    exit;
  end;
  Result := Pos(';' + Uppercase(Param) + ';', ';' + Uppercase(OrigPath) + ';') = 0;
end;
