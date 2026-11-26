# Build NexusFlashStudio.exe (Windows). Run from C:\flastools inside the activated virtual environment.
#
# Code signing (optional): set $env:NXS_SIGN_CMD to a signtool.exe command with {file} as a placeholder, e.g.
#   $env:NXS_SIGN_CMD = 'signtool.exe sign /fd sha256 /td sha256 /tr http://timestamp.digicert.com /a "{file}"'
# Leave it unset to produce an unsigned build (Windows may then warn via SmartScreen, or Smart App Control may
# block it outright with no override). This script never stores or asks for certificate secrets; signtool reads
# the certificate itself (from the Windows certificate store or a hardware/cloud token).
$ErrorActionPreference = "Stop"

python -c "import PySide6, qfluentwidgets, platformdirs" ; if ($LASTEXITCODE -ne 0) { throw "Dependencies missing: pip install -r requirements.txt" }

pyinstaller --noconfirm --clean nexus_flash_studio.spec

# Portable-friendly extras (no third-party drivers or platform-tools are bundled: their licences are not ours to redistribute)
Copy-Item README.txt dist\NexusFlashStudio\README.txt -Force

$exe = "dist\NexusFlashStudio\NexusFlashStudio.exe"
if ($env:NXS_SIGN_CMD) {
    Write-Host "Signing $exe ..."
    $cmd = $env:NXS_SIGN_CMD -replace '\{file\}', $exe
    Invoke-Expression $cmd
    if ($LASTEXITCODE -ne 0) { throw "Signing failed (exit $LASTEXITCODE). Build output is in dist\, but it is unsigned." }
    Write-Host "Signed OK."
} else {
    Write-Host "NXS_SIGN_CMD not set: build is UNSIGNED."
}

Write-Host "Build finished: $exe"
Write-Host "Optional: create an empty 'portable.flag' next to the exe for portable mode."
Write-Host "Next: build the installer with .\build_installer.ps1"
