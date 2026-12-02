# Build the installer with Inno Setup. Run after .\build.ps1 (dist\NexusFlashStudio\ must exist).
#
# Signing is inherited from the build.ps1 step: this script only passes /DSIGN to Inno Setup when
# $env:NXS_SIGN_CMD is set, so it must be the SAME environment/session where you signed (or will sign)
# NexusFlashStudio.exe. Inno then also signs the generated installer and its uninstaller using the same
# command (registered inline as "nxsign"; see nxs_installer.iss for the exact command shape it expects).
#
# Before running with signing enabled, the exe inside dist\NexusFlashStudio\ must already be signed
# (build.ps1 does this automatically when NXS_SIGN_CMD is set).
$ErrorActionPreference = "Stop"

if (-not (Test-Path "dist\NexusFlashStudio\NexusFlashStudio.exe")) {
    throw "dist\NexusFlashStudio\NexusFlashStudio.exe not found. Run .\build.ps1 first."
}

# Locate ISCC.exe: PATH first, then the two common install locations.
$iscc = Get-Command ISCC.exe -ErrorAction SilentlyContinue
if ($iscc) {
    $iscc = $iscc.Source
} else {
    $candidates = @(
        "$env:ProgramFiles(x86)\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles(x86)\Inno Setup 7\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 7\ISCC.exe"
    )
    $iscc = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $iscc) { throw "ISCC.exe (Inno Setup 6) not found. Install it from https://jrsoftware.org/isdl.php or add it to PATH." }
}

$innoArgs = @("nxs_installer.iss")
if ($env:NXS_SIGN_CMD) {
    $signDef = 'nxsign=' + ($env:NXS_SIGN_CMD -replace '\{file\}', '$f')
    $innoArgs = @("/DSIGN", "/S$signDef") + $innoArgs
    Write-Host "Building SIGNED installer..."
} else {
    Write-Host "NXS_SIGN_CMD not set: building UNSIGNED installer."
}

& $iscc @innoArgs
if ($LASTEXITCODE -ne 0) { throw "Inno Setup compile failed (exit $LASTEXITCODE)." }

$setup = Get-ChildItem "installer_output\NexusFlashStudio_Setup.exe" -ErrorAction SilentlyContinue
if (-not $setup) { throw "Compile reported success but installer_output\NexusFlashStudio_Setup.exe is missing." }

$hash = Get-FileHash $setup.FullName -Algorithm SHA256
Write-Host ""
Write-Host "Installer: $($setup.FullName)"
Write-Host "SHA256:    $($hash.Hash)"
$hash.Hash | Set-Content "$($setup.FullName).sha256.txt" -NoNewline
Write-Host "(saved next to the installer as $($setup.Name).sha256.txt)"
Write-Host ""
Write-Host "Next (release steps):"
Write-Host "  1. Create a GitHub Release, attach $($setup.Name) (keep this exact file name)."
Write-Host "  2. Paste the hash above into release notes AND into version.json's `"sha256`" field (lowercase is fine)."
Write-Host "     This is also what turns on in-app one-click update: without a matching sha256 in version.json,"
Write-Host "     the app's Update button only opens the release page instead of downloading automatically."
Write-Host "  3. Bump version.json's `"version`" last, and push."

if (-not $env:NXS_SIGN_CMD) {
    Write-Host ""
    Write-Host "Reminder: this installer is UNSIGNED. Windows Smart App Control may block it outright," -ForegroundColor Yellow
    Write-Host "and SmartScreen may warn about it. See README.md > Official releases and updates." -ForegroundColor Yellow
}
