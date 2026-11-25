Nexus Flash Studio 0.1.0
========================

Run NexusFlashStudio.exe. No installation is required.

Portable mode: create an empty file named portable.flag next to the exe; settings, logs and the database are then kept in the "data" folder.

Android Platform Tools (adb / fastboot) are NOT included. Install them from Google and either add them to PATH or set their location in Settings.
Device drivers are NOT included or installed by this application.

Safety defaults: Simulation mode is on. Nothing is written to a device until you switch to Hardware Mode, and every state-changing action still asks for confirmation. MediaTek hardware flashing is not integrated yet; the MediaTek flasher is a simulator until the adapter is verified.
Logs: data\logs\nexus.log (crash details in crash.log).
