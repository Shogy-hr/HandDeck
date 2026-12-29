@echo off
rem ShoGy-HR HandDeck - a Star Citizen button panel in SteamVR that you press with your finger (Steam Frame hand tracking).
rem Unofficial fan project, not made or endorsed by Cloud Imperium Games / RSI. It talks to the game only through
rem the game's own telemetry interface and sends only the buttons you press. First start downloads Python (about 11 MB).
rem Add "demo" (or run SC-HANDDECK-DEMO.bat) to try the panel with a pretend game, without Star Citizen.
title ShoGy-HR - HandDeck
set "SC3D_HOME=%~dp0"
set "SC3D_SELF=%~f0"
set "HD_ARGS=%*"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=[IO.File]::ReadAllText($env:SC3D_SELF); iex ($s.Substring($s.IndexOf('#'+'PS1START')))"
exit /b
#PS1START
$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'   # much faster downloads in Windows PowerShell
$here = $env:SC3D_HOME.TrimEnd('\')
$status = Join-Path $here "SC3D_STATUS.txt"
function Status($t) { Set-Content $status "$t $(Get-Date -Format s)" -Encoding UTF8 }
function Finish($ok, $msg) {
  if ($ok) { Status "DONE"; $c = "Green"; $w = "DONE" } else { Status "FAILED"; $c = "Red"; $w = "FAILED" }
  Write-Host ""; Write-Host "    ======  $w  ======" -ForegroundColor $c; if ($msg) { Write-Host "    $msg" -ForegroundColor $c }
  for ($i = 30; $i -gt 0; $i--) { Write-Host -NoNewline ("`r    Closing in {0,2} s ...  " -f $i) -ForegroundColor $c; Start-Sleep 1 }
  exit
}
Status "RUNNING HandDeck"
trap { Finish $false "Error: $_" }

$hd = Join-Path $here "HandDeck"
$py = Join-Path $hd "py\python.exe"
if (-not (Test-Path (Join-Path $hd "app\handdeck\main.py"))) { Finish $false "HandDeck\app is missing next to this file." }

# 1) first start: a private Python 3.12 just for HandDeck (in HandDeck\py), plus the bundled packages
if (-not (Test-Path $py)) {
  $pyDir = Join-Path $hd "py"; New-Item -ItemType Directory -Force $pyDir | Out-Null
  $zip = Join-Path $hd "python-embed.zip"
  Write-Host "First start: downloading Python 3.12 (embeddable, ~11 MB) from python.org ..." -ForegroundColor Yellow
  [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
  Invoke-WebRequest "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip" -OutFile $zip -UseBasicParsing
  Add-Type -AssemblyName System.IO.Compression.FileSystem
  [IO.Compression.ZipFile]::ExtractToDirectory($zip, $pyDir); Remove-Item $zip
  $pth = Get-ChildItem $pyDir -Filter "python*._pth" | Select-Object -First 1
  Set-Content $pth.FullName "python312.zip`r`n.`r`nLib\site-packages`r`n..\app`r`nimport site" -Encoding ASCII
  if (-not (Test-Path $py)) { Finish $false "Python could not be set up in $pyDir" }
  Write-Host "Python ready." -ForegroundColor Green
}

# desktop shortcut "SC HandDeck (zip)" with the HandDeck icon (made or refreshed on every start; the setup's
# own shortcut is "SC HandDeck", and this one must never replace it)
try {
  $lnk = Join-Path ([Environment]::GetFolderPath('Desktop')) "SC HandDeck (zip).lnk"
  $ws = New-Object -ComObject WScript.Shell; $sc = $ws.CreateShortcut($lnk)
  $sc.TargetPath = $env:SC3D_SELF; $sc.WorkingDirectory = $here; $sc.Description = "HandDeck - Star Citizen finger panel (SteamVR)"
  $ico = Join-Path $hd "handdeck.ico"; if (Test-Path $ico) { $sc.IconLocation = "$ico,0" }
  $sc.Save()
} catch { Write-Host "  (desktop shortcut not made: $_)" -ForegroundColor DarkGray }

# packages: every wheel in HandDeck\wheels that is not installed yet (new ones arrive with updates)
Add-Type -AssemblyName System.IO.Compression.FileSystem
$site = Join-Path $hd "py\Lib\site-packages"; New-Item -ItemType Directory -Force $site | Out-Null
$done = Join-Path $hd "py\installed_wheels.txt"; $have = @(); if (Test-Path $done) { $have = Get-Content $done }
foreach ($w in (Get-ChildItem (Join-Path $hd "wheels") -Filter "*.whl")) {
  if ($have -contains $w.Name) { continue }
  Write-Host "  installing $($w.Name)" -ForegroundColor DarkGray
  $tmp = Join-Path $env:TEMP ("hd_" + [guid]::NewGuid().ToString("N"))
  [IO.Compression.ZipFile]::ExtractToDirectory($w.FullName, $tmp)
  Copy-Item (Join-Path $tmp "*") $site -Recurse -Force; Remove-Item $tmp -Recurse -Force
  Add-Content $done $w.Name
}

# bare hands need the hand tracking setup once (UmeFrame); controllers' finger tracking works without it
if (-not (Test-Path (Join-Path $env:LOCALAPPDATA "FrameHandTracking\driver\fht"))) {
  Write-Host "  No hand tracking driver on this PC yet: HandDeck works with the Frame controllers' finger tracking." -ForegroundColor Yellow
  Write-Host "  For bare hands, run SC-HANDDECK-SETUP.bat once." -ForegroundColor Yellow
}

# an older HandDeck still running (started by SteamVR, an installed one, or stuck in the background): ask it to
# close (it closes cleanly and writes that in its log), and only end it if it doesn't; SteamVR and the game keep running
$old = @(Get-CimInstance Win32_Process -Filter "Name='python.exe' or Name='pythonw.exe'" -ErrorAction SilentlyContinue |
  Where-Object { $_.CommandLine -like '*\app\handdeck\main.py*' })
if ($old.Count) {
  Write-Host "  Closing the HandDeck that is already running ..." -ForegroundColor DarkGray
  & $py (Join-Path $hd "app\handdeck\main.py") --stop
  $old = @(Get-CimInstance Win32_Process -Filter "Name='python.exe' or Name='pythonw.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like '*\app\handdeck\main.py*' -and $_.CommandLine -notlike '*--stop*' })
}
foreach ($p in $old) {
  Write-Host "  Closing an older HandDeck that was still running (process $($p.ProcessId))" -ForegroundColor DarkGray
  Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
}
if ($old.Count) { Start-Sleep 2 }

# 2) run
$args2 = @(); if ($env:HD_ARGS -match 'demo') { $args2 += "--demo" }
Write-Host ""
Write-Host "  HandDeck is starting. Put the headset on: the panel appears in front of you, below your view." -ForegroundColor Cyan
Write-Host "  Press buttons with your index finger or the controller laser. Hold RECENTER to bring the panel in front of you." -ForegroundColor Cyan
Write-Host "  Without SteamVR it runs on the desktop: MOUSE 4 shows the panel over the game, Borderless or Windowed mode." -ForegroundColor Cyan
Write-Host "  Stuck? SC-HANDDECK-STOP.bat closes every HandDeck; SteamVR and the game keep running." -ForegroundColor DarkGray
Write-Host "  In the game: Options > Comms, FOIP, VR & Head Tracking > Game Telemetry = Yes, Game Telemetry Actions = Yes." -ForegroundColor Cyan
Write-Host "  HandDeck runs without a window: its icon is next to the clock (right-click: Restart, Stop, folder, updates)." -ForegroundColor Cyan
Write-Host "  Log: HandDeck\HandDeck_log.txt" -ForegroundColor DarkGray
Write-Host ""
$pyw = Join-Path $hd "py\pythonw.exe"; if (-not (Test-Path $pyw)) { $pyw = $py }
Start-Process -FilePath $pyw -ArgumentList (@('"' + (Join-Path $hd "app\handdeck\main.py") + '"') + $args2) -WorkingDirectory $hd
Finish $true "HandDeck started (icon next to the clock). This window can close."
