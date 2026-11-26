; Inno Setup Script for Nexus Flash Studio
; Requires Inno Setup 6.x
[Setup]
AppId={{B7A3F1E2-5C4D-4E8A-9F21-6D0A1C3E7B54}
AppName=Nexus Flash Studio
AppVersion=1.0
DefaultDirName={autopf}\Nexus Flash Studio
DefaultGroupName=Nexus Flash Studio
OutputDir=C:\flastools\flastools\installer_output
OutputBaseFilename=NexusFlashStudio_Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\NexusFlashStudio.exe

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "C:\flastools\flastools\dist\NexusFlashStudio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Nexus Flash Studio"; Filename: "{app}\NexusFlashStudio.exe"
Name: "{group}\Uninstall Nexus Flash Studio"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Nexus Flash Studio"; Filename: "{app}\NexusFlashStudio.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\NexusFlashStudio.exe"; Description: "{cm:LaunchProgram,Nexus Flash Studio}"; Flags: nowait postinstall skipifsilent
