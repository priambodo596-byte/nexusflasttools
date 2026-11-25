# Build NexusFlashStudio.exe (Windows). Run from C:\flastools inside the activated virtual environment.
$ErrorActionPreference = "Stop"

python -c "import PySide6, qfluentwidgets, platformdirs" ; if ($LASTEXITCODE -ne 0) { throw "Dependencies missing: pip install -r requirements.txt" }

pyinstaller --noconfirm --clean nexus_flash_studio.spec

# Portable-friendly extras (no third-party drivers or platform-tools are bundled: their licences are not ours to redistribute)
Copy-Item README.txt dist\NexusFlashStudio\README.txt -Force
Write-Host "Build finished: dist\NexusFlashStudio\NexusFlashStudio.exe"
Write-Host "Optional: create an empty 'portable.flag' next to the exe for portable mode."
