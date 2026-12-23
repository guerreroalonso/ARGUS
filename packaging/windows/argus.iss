; ARGUS installer for Windows (Inno Setup 6.4 or later; 0.17.0, ADR-022).
;
; packaging\construir.py compiles it with the values of this build:
;   ISCC.exe /DAppVersion=0.17.0 /DSourceDir=...\dist\ARGUS /DOutputDir=...\dist\paquetes
;            /DOutputName=ARGUS-0.17.0-Windows-installer /DIconFile=...\argus.ico /DReadme=...\LEEME.txt
;            [/DClaveFichero=...\clave.iss]  argus.iss
; With ClaveFichero (a file with  #define Clave "..." ) the installer asks for the password and carries the files
; encrypted (XChaCha20): without it, nothing can be installed or extracted from the installer.
;
; By default it is installed for the current user only (without administrator rights, in
; %LOCALAPPDATA%\Programs\ARGUS); the installer lets the user choose to install it for everyone.
; README.txt is packaging\LEEME.txt (the release notes of the GitHub workflow keep that name).
;
; 0.23.0 (ADR-036): when the build has PENHAN 2026.5 (SourceDir\penhan, put there by construir.py --penhan), it is a
; component of its own, checked by default: penhmain, penhmat, penhmain-sum, the two programs for NVIDIA graphics cards
; and the PENELOPE/PENHAN database (about 1 GB), in {app}\penhan. ARGUS finds it there; each user can still choose
; their own penhmain. Installed for everyone (Program Files, read-only), PENHAN keeps its cache in
; %LOCALAPPDATA%\PENHAN\cache; installed for one user, in {app}\penhan\cache (removed on uninstalling).

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\..\dist\ARGUS"
#endif
#ifndef OutputDir
  #define OutputDir "..\..\dist\paquetes"
#endif
#ifndef OutputName
  #define OutputName "ARGUS-" + AppVersion + "-Windows-installer"
#endif
#ifndef IconFile
  #define IconFile "..\..\build\iconos\argus.ico"
#endif
#ifndef Readme
  #define Readme "..\LEEME.txt"
#endif
#ifdef ClaveFichero
  #include ClaveFichero
#endif
#if DirExists(SourceDir + "\penhan")
  #define Penhan
#endif

[Setup]
; The same AppId in every version: each one replaces the previous one.
AppId={{DFB19C1E-AF4A-464E-A8C7-591729650167}
AppName=ARGUS
AppVersion={#AppVersion}
AppVerName=ARGUS {#AppVersion}
AppPublisher=Rafael Guerrero Alonso
AppComments=Builder and viewer of PENGEOM geometries and penhan (PENELOPE) input files
VersionInfoVersion={#AppVersion}
VersionInfoProductName=ARGUS
VersionInfoDescription=ARGUS {#AppVersion} installer
DefaultDirName={autopf}\ARGUS
DefaultGroupName=ARGUS
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir={#OutputDir}
OutputBaseFilename={#OutputName}
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\ARGUS.exe
UninstallDisplayName=ARGUS {#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=no
CloseApplications=yes
RestartApplications=no
ChangesAssociations=yes
#ifdef Clave
Password={#Clave}
Encryption=yes
#endif

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

#ifdef Penhan
[Types]
Name: "full"; Description: "ARGUS with PENHAN 2026.6 (recommended)"
Name: "compact"; Description: "ARGUS only (you will use your own penhan)"
Name: "custom"; Description: "Custom"; Flags: iscustom

[Components]
Name: "main"; Description: "ARGUS"; Types: full compact custom; Flags: fixed
Name: "penhan"; Description: "PENHAN 2026.6: penhmain on the processors and on NVIDIA graphics cards, penhmat and the database"; Types: full custom
#endif

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[InstallDelete]
; The previous version is removed before copying the new one (no old libraries left mixed in); LEEME.txt was
; the Spanish readme of the versions before 0.18.0.
Type: filesandordirs; Name: "{app}\_internal"
Type: files; Name: "{app}\LEEME.txt"
; 0.23.0: PENHAN of the previous version (its cache is kept: its tables are checked by their key).
Type: filesandordirs; Name: "{app}\penhan\bin"
Type: filesandordirs; Name: "{app}\penhan\database"
Type: filesandordirs; Name: "{app}\penhan\doc"
Type: filesandordirs; Name: "{app}\penhan\src"
Type: filesandordirs; Name: "{app}\penhan\examples"
Type: files; Name: "{app}\penhan\argus-penhan.json"
Type: files; Name: "{app}\penhan\.penhan"

[Files]
#ifdef Penhan
Source: "{#SourceDir}\*"; DestDir: "{app}"; Excludes: "\penhan"; Components: main; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SourceDir}\penhan\*"; DestDir: "{app}\penhan"; Components: penhan; Flags: ignoreversion recursesubdirs createallsubdirs
#else
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
#endif
Source: "{#Readme}"; DestDir: "{app}"; DestName: "README.txt"; Flags: ignoreversion

[UninstallDelete]
; 0.23.0: what PENHAN wrote while it was used (its cache) and the folder, if nothing else is left in it.
Type: filesandordirs; Name: "{app}\penhan\cache"
Type: dirifempty; Name: "{app}\penhan"

[Icons]
Name: "{autoprograms}\ARGUS"; Filename: "{app}\ARGUS.exe"; Comment: "PENGEOM geometries and penhan files"
Name: "{autodesktop}\ARGUS"; Filename: "{app}\ARGUS.exe"; Tasks: desktopicon

[Registry]
; "Open with" ARGUS for .geo and .in files (without taking them from the application that already opens them).
; ARGUS.Fichero is the ProgID of every version (an identifier; its text is the file type shown by Windows).
Root: HKA; Subkey: "Software\Classes\ARGUS.Fichero"; ValueType: string; ValueName: ""; ValueData: "PENGEOM or penhan file"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\ARGUS.Fichero\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\ARGUS.exe,0"
Root: HKA; Subkey: "Software\Classes\ARGUS.Fichero\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\ARGUS.exe"" ""%1"""
Root: HKA; Subkey: "Software\Classes\.geo\OpenWithProgids"; ValueType: string; ValueName: "ARGUS.Fichero"; ValueData: ""; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\.in\OpenWithProgids"; ValueType: string; ValueName: "ARGUS.Fichero"; ValueData: ""; Flags: uninsdeletevalue

[Run]
#ifdef Penhan
; 0.23.1 (ADR-037): PENHAN is prepared for this computer: ARGUS looks at its processors and NVIDIA card and tests
; PENHAN on them (a few seconds; at most about 5 minutes). Whatever it finds, the installation goes on: PENHAN
; always works on the processors. As the user who installs (their data folder keeps what it found).
Filename: "{app}\ARGUS.exe"; Parameters: "--equipo"; StatusMsg: "Preparing PENHAN for this computer (processors and graphics card)..."; Components: penhan; Flags: runhidden waituntilterminated runasoriginaluser
#endif
Filename: "{app}\ARGUS.exe"; Description: "Open ARGUS"; Flags: nowait postinstall skipifsilent
