# Build the installer with Inno Setup. Run after .\build.ps1 (dist\NexusFlashStudio\ must exist).
#
# Signing is inherited from the build.ps1 step: this script only passes /DSIGN to Inno Setup when
# $env:NXS_SIGN_CERT_SUBJECT or $env:NXS_SIGN_CMD is set (same session as build.ps1). Inno then
# also signs the generated installer and its uninstaller with the same command (registered inline
# as "nxsign"; see nxs_installer.iss). The certificate subject should be the publisher,
# PT PALOS - Palembang Security Operating System, exactly as issued by the CA.
#
# Before running with signing enabled, the exe inside dist\NexusFlashStudio\ must already be signed
# (build.ps1 does this automatically when signing is configured).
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

$signCmd = $env:NXS_SIGN_CMD
if (-not $signCmd -and $env:NXS_SIGN_CERT_SUBJECT) {
    $signCmd = 'signtool.exe sign /fd sha256 /td sha256 /tr http://timestamp.digicert.com /n "' + $env:NXS_SIGN_CERT_SUBJECT + '" "{file}"'
}
$innoArgs = @("nxs_installer.iss")
if ($signCmd) {
    $signDef = 'nxsign=' + ($signCmd -replace '\{file\}', '$f')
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
if ($signCmd) {
    & signtool.exe verify /pa /v $setup.FullName
    if ($LASTEXITCODE -ne 0) { throw "Installer signature verification failed (exit $LASTEXITCODE)." }
    Write-Host "Installer signature verified OK."
}

Write-Host "Next (release steps):"
Write-Host "  1. Create a GitHub Release, attach $($setup.Name) (keep this exact file name)."
Write-Host "  2. In Coolify (nexus-licensing > Environment Variables) set APP_LATEST_VERSION,"
Write-Host "     APP_LATEST_SHA256 (hash above, lowercase), APP_LATEST_RELEASE_NOTES and"
Write-Host "     APP_LATEST_DOWNLOAD_URL, then restart the api service."
Write-Host "     The server signs that manifest (GET /v1/app/latest); the app verifies the"
Write-Host "     signature and this checksum before downloading or running anything."
Write-Host "  3. Keep version.json in the repo in sync as a human-readable mirror."

if (-not $signCmd) {
    Write-Host ""
    Write-Host "Reminder: this installer is UNSIGNED. Windows Smart App Control may block it outright," -ForegroundColor Yellow
    Write-Host "and SmartScreen may warn about it. See README.md > Official releases and updates." -ForegroundColor Yellow
}
