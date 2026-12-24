@echo off
rem ShoGy-HR HandDeck - closes every running HandDeck (also one SteamVR started, or one stuck in the background).
rem SteamVR and Star Citizen keep running. Start HandDeck again with SC-HANDDECK.bat.
title ShoGy-HR - HandDeck stop
set "SC3D_HOME=%~dp0"
set "SC3D_SELF=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=[IO.File]::ReadAllText($env:SC3D_SELF); iex ($s.Substring($s.IndexOf('#'+'PS1START')))"
exit /b
#PS1START
$ErrorActionPreference = 'Continue'
$here = $env:SC3D_HOME.TrimEnd('\')
$status = Join-Path $here "SC3D_STATUS.txt"
function Status($t) { Set-Content $status "$t $(Get-Date -Format s)" -Encoding UTF8 }
function Finish($ok, $msg) {
  if ($ok) { Status "DONE"; $c = "Green"; $w = "DONE" } else { Status "FAILED"; $c = "Red"; $w = "FAILED" }
  Write-Host ""; Write-Host "    ======  $w  ======" -ForegroundColor $c; if ($msg) { Write-Host "    $msg" -ForegroundColor $c }
  for ($i = 10; $i -gt 0; $i--) { Write-Host -NoNewline ("`r    Closing in {0,2} s ...  " -f $i) -ForegroundColor $c; Start-Sleep 1 }
  exit
}
Status "RUNNING HandDeck stop"
$old = @(Get-CimInstance Win32_Process -Filter "Name='python.exe' or Name='pythonw.exe'" -ErrorAction SilentlyContinue |
  Where-Object { $_.CommandLine -like '*\app\handdeck\main.py*' })
if (-not $old.Count) { Finish $true "No HandDeck was running." }
# ask it to close first (cleanly, with a line in its log); end it only if it doesn't
$py = Join-Path $here "HandDeck\py\python.exe"
if (Test-Path $py) {
  & $py (Join-Path $here "HandDeck\app\handdeck\main.py") --stop
  $old = @(Get-CimInstance Win32_Process -Filter "Name='python.exe' or Name='pythonw.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like '*\app\handdeck\main.py*' -and $_.CommandLine -notlike '*--stop*' })
}
foreach ($p in $old) {
  Write-Host "  Closing HandDeck (process $($p.ProcessId))" -ForegroundColor Yellow
  Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
}
Start-Sleep 1
Finish $true "HandDeck closed ($($old.Count)). SteamVR and the game keep running; start it again with SC-HANDDECK.bat."
