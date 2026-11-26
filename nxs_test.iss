[Setup]
AppName=Nexus Flash Studio
AppVersion=1.0
DefaultDirName={pf32}\Nexus Flash Studio
DefaultGroupName=Nexus Flash Studio

[Files]
Source: "C:\flastools\flastools\dist\NexusFlashStudio\NexusFlashStudio.exe"; DestDir: "{pf32}\Nexus Flash Studio"; Flags: ignorearchivesize
Name: "NexusFlashStudio.exe"

[Icons]
Name: "{group}\Nexus Flash Studio"; Filename: "{app}"
Name: "{commondesktop}\Nexus Flash Studio"; Filename: "{app}"

[UninstallDelete]
Type: files
Name: "{pf32}\Nexus Flash Studio\NexusFlashStudio.exe"

[UninstallRun]
Filename: "{pf32}\Nexus Flash Studio\uninstall.exe"; Parameters: "/S"

[Run]
Filename: "{pf32}\Nexus Flash Studio\NexusFlashStudio.exe"; Description: "Nexus Flash Studio"; Flags: nowait skipifsilent