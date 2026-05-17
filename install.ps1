# WalkInstead one-shot installer for Windows 11.
#
# What this does, in order:
#   1. Installs/upgrades PyInstaller (the build tool).
#   2. Runs `python -m PyInstaller Steam.spec`. The spec auto-downloads Valve's
#      Steam favicon from https://store.steampowered.com/favicon.ico on first
#      build and embeds it in the executable.
#   3. Copies the built Steam.exe to %LOCALAPPDATA%\WalkInstead\.
#   4. Backs up any existing Steam desktop shortcut to Steam-real.lnk, then
#      creates a new Steam.lnk pointing at the WalkInstead disguise.
#
# Re-run safely: every step is idempotent.

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host ""
Write-Host "=== WalkInstead installer ===" -ForegroundColor Cyan
Write-Host ""

Write-Host "[1/4] Installing PyInstaller..." -ForegroundColor Yellow
python -m pip install --upgrade --quiet pyinstaller
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

Write-Host "[2/4] Building Steam.exe (downloads icon if needed)..." -ForegroundColor Yellow
python -m PyInstaller --clean --noconfirm Steam.spec | Out-Null
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed" }
if (-not (Test-Path ".\dist\Steam.exe")) { throw "Build produced no Steam.exe" }

Write-Host "[3/4] Deploying to %LOCALAPPDATA%\WalkInstead\..." -ForegroundColor Yellow
$installDir = "$env:LOCALAPPDATA\WalkInstead"
New-Item -ItemType Directory -Force $installDir | Out-Null
Copy-Item ".\dist\Steam.exe" "$installDir\Steam.exe" -Force

Write-Host "[4/4] Installing desktop shortcut..." -ForegroundColor Yellow
$desktopLnk = "$env:USERPROFILE\Desktop\Steam.lnk"
if (Test-Path $desktopLnk) {
    $existing = (New-Object -ComObject WScript.Shell).CreateShortcut($desktopLnk).TargetPath
    if ($existing -notlike "*WalkInstead*") {
        $backup = "$env:USERPROFILE\Desktop\Steam-real.lnk"
        Move-Item $desktopLnk $backup -Force
        Write-Host "    Existing Steam shortcut (target: $existing) backed up to Steam-real.lnk"
    }
}
$sh = New-Object -ComObject WScript.Shell
$lnk = $sh.CreateShortcut($desktopLnk)
$lnk.TargetPath = "$installDir\Steam.exe"
$lnk.IconLocation = "$installDir\Steam.exe,0"
$lnk.WorkingDirectory = $installDir
$lnk.Save()

Write-Host ""
Write-Host "Done." -ForegroundColor Green
Write-Host "Double-click 'Steam' on your desktop to start a lockout."
Write-Host "Click Yes on the UAC prompt. You have 30s to change the duration"
Write-Host "(10-240 min, default 20) before keyboard and mouse are disabled."
Write-Host ""
Write-Host "To uninstall: delete %LOCALAPPDATA%\WalkInstead\ and the Steam.lnk"
Write-Host "on your desktop. If you had a real Steam shortcut, restore it from"
Write-Host "Steam-real.lnk."
Write-Host ""
