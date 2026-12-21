@echo off
rem ShoGy-HR HandDeck setup: bare-hand tracking for the Steam Frame, so HandDeck works without controllers.
rem It installs UmeFrame (MIT, github.com/Minty245/UmeFrame, by Minty and Lumince - an independent community project,
rem not made by Valve, CIG or ShoGy-HR) on the Frame and on this PC, using UmeFrame's own installer.
rem Run it again to update; to remove UmeFrame, run uninstall.bat in HandDeck\umeframe\<version>.
title ShoGy-HR - HandDeck setup (hand tracking)
set "SC3D_HOME=%~dp0"
set "SC3D_SELF=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=[IO.File]::ReadAllText($env:SC3D_SELF); iex ($s.Substring($s.IndexOf('#'+'PS1START')))"
exit /b
#PS1START
$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'
$here = $env:SC3D_HOME.TrimEnd('\')
$status = Join-Path $here "SC3D_STATUS.txt"
function Status($t) { Set-Content $status "$t $(Get-Date -Format s)" -Encoding UTF8 }
function Finish($ok, $msg) {
  if ($ok) { Status "DONE"; $c = "Green"; $w = "DONE" } else { Status "FAILED"; $c = "Red"; $w = "FAILED" }
  Write-Host ""; Write-Host "    ======  $w  ======" -ForegroundColor $c; if ($msg) { Write-Host "    $msg" -ForegroundColor $c }
  for ($i = 60; $i -gt 0; $i--) { Write-Host -NoNewline ("`r    Closing in {0,2} s ...  " -f $i) -ForegroundColor $c; Start-Sleep 1 }
  exit
}
function Step($n, $t) { Write-Host ""; Write-Host "[$n] $t" -ForegroundColor Cyan }
Status "RUNNING HandDeck setup"
trap { Finish $false "Error: $_" }
$hd = Join-Path $here "HandDeck"; New-Item -ItemType Directory -Force $hd | Out-Null
$log = Join-Path $hd "setup_log.txt"
function Log($t) { Add-Content $log "$(Get-Date -Format s) $t" }
Log "=== setup start ==="

Write-Host ""
Write-Host "  HandDeck setup: hand tracking for the Steam Frame" -ForegroundColor Yellow
Write-Host "  It installs UmeFrame (a free community project by Minty and Lumince, MIT licence) on your Frame and this PC."
Write-Host "  UmeFrame is not made by Valve, CIG or ShoGy-HR. Hand tracking runs on the Frame; its camera images never leave it."

# 1) the two switches on the Frame (Valve's own settings; nothing can turn them on from the PC)
Step 1 "On the Steam Frame (put it on, or look through it):"
Write-Host "    a) Settings > System > Enable Developer Mode = ON"
Write-Host "    b) Settings > Developer > Set User Password  (remember it: this setup asks for it a few times)"
Write-Host "    The Frame must be on and on the same network as this PC."
Read-Host "  Press Enter when both are done" | Out-Null

# 2) OpenSSH client on this PC (UmeFrame's installer talks to the Frame over SSH)
Step 2 "Checking this PC's SSH client ..."
if (-not (Get-Command ssh -ErrorAction SilentlyContinue)) {
  Write-Host "    Windows' OpenSSH Client is missing. Turn it on: Settings > System > Optional features > Add > OpenSSH Client," -ForegroundColor Red
  Write-Host "    then run this setup again." -ForegroundColor Red
  Finish $false "OpenSSH Client is not installed."
}
Write-Host "    OK" -ForegroundColor Green

# 3) find the Frame on the network (its default name is "frame"; Settings > System > Hostname can change it)
Step 3 "Looking for the Frame on the network ..."
function PortOpen($h) {
  try { $c = New-Object Net.Sockets.TcpClient; $r = $c.BeginConnect($h, 22, $null, $null)
        $ok = $r.AsyncWaitHandle.WaitOne(2000) -and $c.Connected; $c.Close(); return $ok } catch { return $false }
}
$saved = Join-Path $hd "frame_address.txt"
$cands = @(); if (Test-Path $saved) { $cands += (Get-Content $saved -TotalCount 1).Trim() }
$cands += @("frame.local", "frame", "steamframe.local", "steamframe")
$frameHost = $null
foreach ($c in ($cands | Where-Object { $_ } | Select-Object -Unique)) {
  Write-Host -NoNewline "    $c ... "
  if (PortOpen $c) { Write-Host "found" -ForegroundColor Green; $frameHost = $c; break } else { Write-Host "no" -ForegroundColor DarkGray }
}
while (-not $frameHost) {
  Write-Host "    The Frame wasn't found by name. On the Frame: Settings > Internet (or Wi-Fi) shows its IP address," -ForegroundColor Yellow
  Write-Host "    and Settings > System > Hostname its name. Check Developer Mode is on." -ForegroundColor Yellow
  $a = (Read-Host "    Type the Frame's IP address or name (empty = give up)").Trim()
  if (-not $a) { Finish $false "The Frame was not found on the network." }
  if (PortOpen $a) { $frameHost = $a } else { Write-Host "    No answer from $a on SSH (port 22)." -ForegroundColor Red }
}
Set-Content $saved $frameHost -Encoding ASCII
Log "frame=$frameHost"

# 4) the newest UmeFrame release for Windows, from its GitHub page
Step 4 "Downloading the newest UmeFrame release ..."
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$rel = Invoke-RestMethod "https://api.github.com/repos/Minty245/UmeFrame/releases/latest" -Headers @{ 'User-Agent' = 'ShoGy-HR-HandDeck' }
$asset = $rel.assets | Where-Object { $_.name -like "UmeFrame-*-windows-x64.zip" } | Select-Object -First 1
if (-not $asset) { Finish $false "No Windows download in UmeFrame's release $($rel.tag_name)." }
$ume = Join-Path $hd "umeframe"; New-Item -ItemType Directory -Force $ume | Out-Null
$dest = Join-Path $ume ($asset.name -replace '\.zip$', '')
if (-not (Test-Path (Join-Path $dest "install.bat"))) {
  $zip = Join-Path $ume $asset.name
  Invoke-WebRequest $asset.browser_download_url -OutFile $zip -UseBasicParsing -Headers @{ 'User-Agent' = 'ShoGy-HR-HandDeck' }
  Add-Type -AssemblyName System.IO.Compression.FileSystem
  $tmp = Join-Path $ume "_unzip"; if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
  [IO.Compression.ZipFile]::ExtractToDirectory($zip, $tmp); Remove-Item $zip
  $inner = Get-ChildItem $tmp -Directory | Select-Object -First 1
  if ($inner -and (Test-Path (Join-Path $inner.FullName "install.bat"))) { Move-Item $inner.FullName $dest } else { Move-Item $tmp $dest }
  if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
}
if (-not (Test-Path (Join-Path $dest "install.bat"))) { Finish $false "UmeFrame's install.bat is missing in $dest" }
Write-Host "    UmeFrame $($rel.tag_name)" -ForegroundColor Green
Log "umeframe=$($rel.tag_name) dir=$dest"

# 5) UmeFrame's own installer does the Frame and this PC. Its public UmeTrack model is built here (a few minutes,
#    a few hundred MB of downloads the first time). It asks whether to set up an SSH key: say yes, then the Frame
#    stops asking for its password.
Step 5 "Installing UmeFrame on the Frame and this PC (first time: several minutes) ..."
Write-Host "    When it asks for the password, type the one you set on the Frame (nothing shows while you type)." -ForegroundColor Yellow
Write-Host "    When it asks about an SSH key, answer y. For anything else, Enter takes the default." -ForegroundColor Yellow
$vrWasOn = [bool](Get-Process vrserver -ErrorAction SilentlyContinue)
Push-Location $dest
& cmd /c "install.bat --target steamos@$frameHost --models umetrack --lab-hands no"
$rc = $LASTEXITCODE
Pop-Location
Log "install rc=$rc"
if ($rc -ne 0) { Finish $false "UmeFrame's installer stopped (code $rc). Read the lines above; the log is HandDeck\setup_log.txt." }

# 6) check: the PC's SteamVR has to load the hand driver
Step 6 "Checking the hand driver in this PC's SteamVR ..."
$steam = (Get-ItemProperty "HKCU:\Software\Valve\Steam" -ErrorAction SilentlyContinue).SteamPath
$vrlog = if ($steam) { Join-Path ($steam -replace '/', '\') "logs\vrserver.txt" } else { "${env:ProgramFiles(x86)}\Steam\logs\vrserver.txt" }
if ($vrWasOn -or (Get-Process vrserver -ErrorAction SilentlyContinue)) {
  Write-Host "    SteamVR is running on this PC: close SteamVR now and start it again (the driver loads when it starts)." -ForegroundColor Yellow
} else {
  Write-Host "    Start SteamVR now (connect the Frame to this PC as usual)." -ForegroundColor Yellow
}
Write-Host "    Waiting up to 3 minutes for SteamVR to load the hand driver ..."
$t0 = Get-Date; $okDrv = $false
while (((Get-Date) - $t0).TotalSeconds -lt 180) {
  if ((Test-Path $vrlog) -and ((Get-Item $vrlog).LastWriteTime -gt $t0)) {
    if (Select-String -Path $vrlog -Pattern "\[fht\] listening on UDP" -Quiet) { $okDrv = $true; break }
  }
  Start-Sleep 3
}
if (-not $okDrv) {
  Log "driver not seen in $vrlog"
  Finish $false "SteamVR didn't load the hand driver yet. Restart SteamVR, and if Windows asks whether SteamVR may use the network, allow it."
}
Log "driver loaded"
Write-Host ""
Write-Host "  Hand tracking is set up." -ForegroundColor Green
Write-Host "  On the Frame: open the SteamVR dashboard > UmeFrame to turn tracking on/off and pick the hand model."
Write-Host "  Put a controller down with your hand up in front of you: that hand becomes your tracked hand."
Write-Host "  If Windows asks whether SteamVR may use the network, allow it (the hands arrive on UDP 27870)."
Write-Host "  Then start HandDeck (desktop: SC HandDeck)."
Finish $true "Hand tracking ready."
