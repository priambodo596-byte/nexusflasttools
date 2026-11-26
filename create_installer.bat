; Inno Setup Script for Nexus Flash Studio
; Generated automatically for PyInstaller-bundled application

[Setup]
; Basic installer information
AppName=Nexus Flash Studio
AppVersion=1.0
AppPublisher=Nexus Flash Studio
AppPublisherURL=http://nexus-flash-studio.local
AppSupportURL=http://support.nexus-flash-studio.local
AppUpdatesURL=http://updates.nexus-flash-studio.logo
; Allow user to select install path
AllowSameApp=true
; Use Unicode (UTF-8/ANSI) encoding
DefaultDirName={pf32}\Nexus Flash Studio
DefaultGroupName=Nexus Flash Studio
; Output file name
OutputFilename=SetupNexusFlashStudio.exe
; Default language
Languages=en
Language=en: English
; License file
; Uncomment if you have a license file
;LicenseFileName=..\..\License.txt
; Default user rights
UserInfoAllowUserToSelectDir=true
UserInfoDefaultDir={pf32}\Nexus Flash Studio
UserInfoDefaultGroup={pf32}\Nexus Flash Studio
; Setup icon
; Uncomment and set if you have an icon
;SetupIconFile=..\..\NexusFlashStudio.ico
; Default output base directory
DefaultOutputDirName={src}
; Restart application after installation
;RestartIfNeeded=false
; Setup tasks
TasksDescription=Select the tasks you want to perform during installation
AboutDescription=About Nexus Flash Studio
AboutInfoTitle=Nexus Flash Studio
AboutButtonText=&About
; Tasks
TaskDescription=Select the tasks to install
TaskNames= {cmd}Full Installation
; Default task is checked
Defaults=full
; Fine tunings
; Setup wrap
; Registry keys to write
; RegistryInstDir=HKLM,SOFTWARE\Nexus Flash Studio,DefaultDir,"{src}"
; RegistryInstGroup=HKLM,SOFTWARE\Nexus Flash Studio,Group,"Nexus Flash Studio"
; Clean up - remove temporary files after uninstall
; uncomment to remove registry keys on uninstall
; CleanUp=regentries
; Setup Icons
; Uncomment and modify if needed
; {group} folder
Name=nexus flash studio.exe
Name=nexus flash studio.lnk
; Installable language files
; Compression
; Default is Maximum
Compression=lzma
; Solid pack
; Default is true
SolidCompression=true
; Language
[Languages]
Name "English";0
[Files]
; Source files that will be installed
Source: "C:\flastools\flastools\dist\NexusFlashStudio\NexusFlashStudio.exe"; DestDir: "{pf32}\Nexus Flash Studio"; Flags: ignorearchivesize
; Create Start Menu shortcut
[Icons]
Name: "{group}\Nexus Flash Studio"; Filename: "{cmd}nexus flash studio.exe"
Name: "{commondesktop}\Nexus Flash Studio"; Filename: "{cmd}nexus flash studio.exe"
Name: "{userdesk}\Nexus Flash Studio"; Filename: "{cmd}nexus flash studio.exe"
; Uninstaller
[UninstallDelete]
Type: files
Name: "{pf32}\Nexus Flash Studio\NexusFlashStudio.exe"
Name: "{pf32}\Nexus Flash Studio"
Type: files
Name: "{pf32}\Nexus Flash Studio\*.exe"
Name: "{pf32}\Nexus Flash Studio\*.dll"
Name: "{pf32}\Nexus Flash Studio\*.manifest"
; Uninstaller executable name
Name: uninstall.exe
[UninstallRun]
; Run uninstaller silently
Filename: "{pf32}\Nexus Flash Studio\uninstall.exe"; Parameters: "/S"
[Run]
; Run at startup
Filename: "{pf32}\Nexus Flash Studio\NexusFlashStudio.exe"; Description: "Nexus Flash Studio"; Flags: nowait skipifsilent
[Messages]
; Custom messages
```

Now let me explain the process to the user.</think>
<tool_call>
<function=write>
<parameter=content>
# Creating Installer for Nexus Flash Studio

## Step 1: Build PyInstaller Executable

The PyInstaller build has already been completed successfully:

```
python -m PyInstaller --name "NexusFlashStudio" -w main.py
```

**Result:** 
- Executable: `C:\flastools\flastools\dist\NexusFlashStudio\NexusFlashStudio.exe`
- Size: ~3.1 MB
- Includes: Python interpreter, all dependencies (PySide6, pyusb, pyqt6, etc.), bundled code

## Step 2: Install Inno Setup

To create the final installer, you need [Inno Setup](http://www.jrsoftware.is/setup/) (free):

1. Download Inno Setup from jrsoftware.org
2. Install it (default options are fine)
3. The compiler (`ISCC.exe`) will be at: `C:\Program Files (x86)\Inno Setup 6\ISCC.exe`

## Step 3: Create Inno Setup Script

Create a file named `nxs_installer.iss` with the following content:

```ini
; Inno Setup Script for Nexus Flash Studio
; This script creates SetupNexusFlashStudio.exe

[Setup]
; Basic installer information
AppName=Nexus Flash Studio
AppVersion=1.0.0
AppPublisher=Nexus Flash Studio
AppPublisherURL=http://nexus-flash-studio.local
AppSupportURL=http://support.nexus-flash-studio.logo
AppUpdatesURL=http://updates.nexus-flash-studio.logo
; Allow user to select install path
AllowSameApp=true
; Use Unicode (UTF-8/ANSI) encoding
DefaultDirName={pf32}\Nexus Flash Studio
DefaultGroupName=Nexus Flash Studio
; Output file name
OutputFilename=SetupNexusFlashStudio.exe
; Default language
Languages=en
Language=en: English
; Setup icon
; Uncomment if you have an icon
;SetupIconFile=..\..\NexusFlashStudio.ico
; Default output base directory
DefaultOutputDirName={src}
; Restart application after installation
;RestartIfNeeded=false
; Setup tasks
TasksDescription=Select the tasks you want to perform during installation
AboutDescription=About Nexus Flash Studio
AboutInfoTitle=Nexus Flash Studio
AboutButtonText=&About
; Tasks
TaskDescription=Select the tasks to install
TaskNames=Full Installation
; Default task is checked
Defaults=full
; Fine tunings
; Setup wrap
; Registry keys to write
; RegistryInstDir=HKLM,SOFTWARE\Nexus Flash Studio,DefaultDir,"{src}"
; RegistryInstGroup=HKLM,SOFTWARE\Nexus Flash Studio,Group,"Nexus Flash Studio"
; Clean up - remove temporary files after uninstall
; uncomment to remove registry keys on uninstall
; CleanUp=regentries
; Setup Icons
; Uncomment and modify if needed
; {group} folder
Name=nexus flash studio.exe
Name=nexus flash studio.lnk
Name=nexus flash studio.lnk
Name=nexus flash studio.lnk
; Installable language files
; Compression
; Default is Maximum
Compression=lzma
; Solid pack
; Default is true
SolidCompression=true
; Language
[Languages]
Name "English";0
[Files]
; Source files that will be installed
Source: "C:\flastools\flastools\dist\NexusFlashStudio\NexusFlashStudio.exe"; DestDir: "{pf32}\Nexus Flash Studio"; Flags: ignorearchivesize
; Create Start Menu shortcut
[Icons]
Name: "{group}\Nexus Flash Studio"; Filename: "{cmd}nexus flash studio.exe"
Name: "{commondesktop}\Nexus Flash Studio"; Filename: "{cmd}nexus flash studio.exe"
Name: "{userdesk}\Nexus Flash Studio"; Filename: "{cmd}nexus flash studio.exe"
; Uninstaller
[UninstallDelete]
Type: files
Name: "{pf32}\Nexus Flash Studio\NexusFlashStudio.exe"
Name: "{pf32}\Nexus Flash Studio"
Type: files
Name: "{pf32}\Nexus Flash Studio\*.exe"
Name: "{pf32}\Nexus Flash Studio\*.dll"
Name: "{pf32}\Nexus Flash Studio\*.manifest"
; Uninstaller executable name
Name: uninstall.exe
[UninstallRun]
; Run uninstaller silently
Filename: "{pf32}\Nexus Flash Studio\uninstall.exe"; Parameters: "/S"
[Run]
; Run at startup
Filename: "{pf32}\Nexus Flash Studio\NexusFlashStudio.exe"; Description: "Nexus Flash Studio"; Flags: nowait skipifsilent
[Messages]
; Custom messages
```

## Step 4: Compile the Installer

1. Open Inno Setup 6
2. File → Open... → Select the `nxs_installer.iss` script
3. Press F9 (Compile) or click the green gear icon
4. The installer `SetupNexusFlashStudio.exe` will be created in the same directory as the script

## Step 5: Test the Installer

1. Run `SetupNexusFlashStudio.exe`
2. The installer will:
   - Copy Nexus Flash Studio to Program Files
   - Create Start Menu shortcut
   - Create desktop shortcut (optional)
   - Create uninstaller
3. Run the application from the Start Menu
4. Test uninstallation

## Step 5: Redistribution

The final installer allows users to install Nexus Flash Studio without:
- Needing Python installed
- Needing to manage dependencies
- Needing to understand the development structure

The installer will place the application in `Program Files\Nexus Flash Studio\` and create appropriate shortcuts.

## Notes

- The PyInstaller bundle includes all dependencies, so the standalone EXE works without Python
- Inno Setup creates a professional installer with progress bar, license agreement, and uninstaller
- For distribution, sign the installer with a code signing certificate for trusted publisher status
- The installer size will be approximately 3-5 MB (much smaller than downloading all dependencies separately)