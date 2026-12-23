# Build NexusFlashStudio.exe (Windows). Run from C:\flastools inside the activated virtual environment.
#
# Code signing (optional, publisher: PT PALOS - Palembang Security Operating System):
#   Option A (recommended once the CA certificate is installed): select it by subject name --
#     $env:NXS_SIGN_CERT_SUBJECT = 'PT PALOS'
#     (exact subject/company name on the code-signing certificate; signtool /n matches it)
#   Option B: set $env:NXS_SIGN_CMD to a full signtool.exe command with {file} as a placeholder, e.g.
#     $env:NXS_SIGN_CMD = 'signtool.exe sign /fd sha256 /td sha256 /tr http://timestamp.digicert.com /n "PT PALOS" "{file}"'
# The certificate must be a real code-signing certificate issued by a public CA after company
# validation (OV/EV, usually on a hardware/cloud token since 2023). A self-signed certificate
# does NOT remove SmartScreen warnings. Leave both unset for an unsigned build. This script
# never stores or asks for certificate secrets; signtool reads the certificate itself.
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
$signCmd = $env:NXS_SIGN_CMD
if (-not $signCmd -and $env:NXS_SIGN_CERT_SUBJECT) {
    $signCmd = 'signtool.exe sign /fd sha256 /td sha256 /tr http://timestamp.digicert.com /n "' + $env:NXS_SIGN_CERT_SUBJECT + '" "{file}"'
}
if ($signCmd) {
    Write-Host "Signing $exe ..."
    $cmd = $signCmd -replace '\{file\}', $exe
    Invoke-Expression $cmd
    if ($LASTEXITCODE -ne 0) { throw "Signing failed (exit $LASTEXITCODE). Build output is in dist\, but it is unsigned." }
    & signtool.exe verify /pa /v $exe
    if ($LASTEXITCODE -ne 0) { throw "Signature verification failed (exit $LASTEXITCODE)." }
    Write-Host "Signed and verified OK."
} else {
    Write-Host "NXS_SIGN_CERT_SUBJECT / NXS_SIGN_CMD not set: build is UNSIGNED."
}

Write-Host "Build finished: $exe"
Write-Host "Optional: create an empty 'portable.flag' next to the exe for portable mode."
Write-Host "Next: build the installer with .\build_installer.ps1"
