# Build NexusFlashStudio.exe (Windows). Run from C:\flastools inside the activated virtual environment.
#
# Code signing (optional): set $env:NXS_SIGN_CMD to a signtool.exe command with {file} as a placeholder, e.g.
#   $env:NXS_SIGN_CMD = 'signtool.exe sign /fd sha256 /td sha256 /tr http://timestamp.digicert.com /a "{file}"'
# Leave it unset to produce an unsigned build (Windows may then warn via SmartScreen, or Smart App Control may
# block it outright with no override). This script never stores or asks for certificate secrets; signtool reads
# the certificate itself (from the Windows certificate store or a hardware/cloud token).
$ErrorActionPreference = "Stop"

Set-Location $PSScriptRoot

# Prefer the project's virtual environment; otherwise fall back to whatever "python" is on PATH.
# Calling PyInstaller via "python -m" avoids "pyinstaller is not recognized" when Scripts\ is not on PATH.
$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (Test-Path $venvPython) { $py = $venvPython } else { $py = "python" }
Write-Host "Using Python: $py"

& $py -c "import PySide6, qfluentwidgets, platformdirs" ; if ($LASTEXITCODE -ne 0) { throw "Dependencies missing: $py -m pip install -r requirements.txt" }

& $py -m PyInstaller --version *> $null
if ($LASTEXITCODE -ne 0) { throw "PyInstaller missing: $py -m pip install pyinstaller" }

& $py -m PyInstaller --noconfirm --clean nexus_flash_studio.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed (exit $LASTEXITCODE)." }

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
