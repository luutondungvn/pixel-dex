# One-time setup on a new Windows PC
# Installs Python GUI dependencies, downloads portable scrcpy, and configures Android local.properties

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

Write-Host "=== 1. Installing Python dependencies (pillow, pystray, windnd, pywebview) ===" -ForegroundColor Cyan
python -m pip install --upgrade pillow pystray windnd pywebview

Write-Host "=== 2. Downloading latest portable scrcpy (win64) ===" -ForegroundColor Cyan
$scrcpyDir = Join-Path $root 'tools\scrcpy'
$existing = Get-ChildItem -Path $scrcpyDir -Recurse -Filter scrcpy.exe -ErrorAction SilentlyContinue | Select-Object -First 1
if ($existing) {
    Write-Host "scrcpy already present: $($existing.FullName)" -ForegroundColor Green
} else {
    New-Item -ItemType Directory -Force -Path $scrcpyDir | Out-Null
    $rel = Invoke-RestMethod -Uri 'https://api.github.com/repos/Genymobile/scrcpy/releases/latest' -Headers @{'User-Agent'='PowerShell'}
    $asset = $rel.assets | Where-Object { $_.name -match 'win64.*\.zip$' } | Select-Object -First 1
    $zipPath = Join-Path $scrcpyDir $asset.name
    Write-Host "Downloading $($rel.tag_name) ($($asset.name))..."
    Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $zipPath
    Expand-Archive -Path $zipPath -DestinationPath $scrcpyDir -Force
    Remove-Item $zipPath -Force
    Write-Host "scrcpy extracted to $scrcpyDir" -ForegroundColor Green
}

Write-Host "=== 3. Configuring Android SDK local.properties (if Android SDK installed) ===" -ForegroundColor Cyan
$sdk = @('D:\Android\Sdk', (Join-Path $env:LOCALAPPDATA 'Android\Sdk')) | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($sdk) {
    $escaped = $sdk.Replace('\', '\\').Replace(':', '\:')
    $localProps = Join-Path $root 'android\PixelDeXLauncher\local.properties'
    Set-Content -Path $localProps -Value "sdk.dir=$escaped" -Encoding ASCII
    Write-Host "Wrote $localProps" -ForegroundColor Green
} else {
    Write-Host "Android SDK not found at D:\Android\Sdk or $env:LOCALAPPDATA\Android\Sdk (only needed if rebuilding the APK)." -ForegroundColor Yellow
}

Write-Host "=== 4. Running smoke tests ===" -ForegroundColor Cyan
python pc\test_smoke.py

Write-Host "`nDone! Double-click PixelDeX.vbs (or run PixelDeX.bat) to start Pixel DeX." -ForegroundColor Green
