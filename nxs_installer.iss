; Inno Setup Script for Nexus Flash Studio
; Requires Inno Setup 6.x
;
; Keep MyAppVersion equal to APP_VERSION in config\constants.py (and to "version" in version.json on release day).
;
; Plain build (unsigned):   ISCC.exe nxs_installer.iss
; Signed build:             ISCC.exe /DSIGN "/Snxsign=signtool.exe sign /fd sha256 /td sha256 /tr http://timestamp.digicert.com /a $f" nxs_installer.iss
;   (needs a code signing certificate; sign dist\NexusFlashStudio\NexusFlashStudio.exe with the same signtool command first.
;    In the Inno IDE you can instead register the same command once under Tools > Configure Sign Tools, name it "nxsign".)
#define MyAppVersion "0.1.1"
#define MyAppURL "https://github.com/priambodo596-byte/nexusflasttools"

[Setup]
AppId={{B7A3F1E2-5C4D-4E8A-9F21-6D0A1C3E7B54}
AppName=Nexus Flash Studio
AppVersion={#MyAppVersion}
AppPublisher=Nexus Flash Studio
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
LicenseFile=C:\flastools\flastools\LICENSE
DefaultDirName={autopf}\Nexus Flash Studio
DefaultGroupName=Nexus Flash Studio
OutputDir=C:\flastools\flastools\installer_output
OutputBaseFilename=NexusFlashStudio_Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\NexusFlashStudio.exe
SetupIconFile=C:\flastools\flastools\resources\icons\app.ico
; Makes Setup call SHChangeNotify at the end so Explorer refreshes the icon cache for the new shortcuts.
ChangesAssociations=yes
#ifdef SIGN
SignTool=nxsign $f
SignedUninstaller=yes
#endif

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "C:\flastools\flastools\dist\NexusFlashStudio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; Standalone copy of the icon so shortcuts can reference it explicitly (instead of relying on the exe's embedded icon / Explorer's cached one).
Source: "C:\flastools\flastools\resources\icons\app.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Nexus Flash Studio"; Filename: "{app}\NexusFlashStudio.exe"; IconFilename: "{app}\app.ico"
Name: "{group}\Uninstall Nexus Flash Studio"; Filename: "{uninstallexe}"; IconFilename: "{app}\app.ico"
Name: "{autodesktop}\Nexus Flash Studio"; Filename: "{app}\NexusFlashStudio.exe"; IconFilename: "{app}\app.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\NexusFlashStudio.exe"; Description: "{cm:LaunchProgram,Nexus Flash Studio}"; Flags: nowait postinstall skipifsilent
