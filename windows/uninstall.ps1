<#
Removes EchoPad. Your settings stay in %USERPROFILE%\.config\echopad unless you pass -Purge.
Python stays installed (other programs may use it).
#>
param([switch]$Purge)
$ErrorActionPreference = "Continue"
$Dest = Join-Path $env:LOCALAPPDATA "EchoPad"
$Menu = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
Get-CimInstance Win32_Process -Filter "Name like 'python%'" | Where-Object {
    $_.CommandLine -like "*\EchoPad\echopad.py*" -or $_.CommandLine -like "*\EchoPad\echopad-control.py*" -or
    $_.CommandLine -like "*\echo-voice\echo_voice.py*"
} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Remove-Item (Join-Path $Menu "EchoPad Control.lnk"), (Join-Path $Menu "Startup\EchoPad.lnk"),
            (Join-Path $Menu "Startup\EchoPad Control (background).lnk") -ErrorAction SilentlyContinue
if (Get-NetFirewallRule -DisplayName "EchoPad" -ErrorAction SilentlyContinue) {
    $isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
    if ($isAdmin) { Remove-NetFirewallRule -DisplayName "EchoPad" }
    else { Start-Process powershell -Verb RunAs -Wait -WindowStyle Hidden -ArgumentList "-NoProfile -Command Remove-NetFirewallRule -DisplayName EchoPad" }
}
Remove-Item -Recurse -Force $Dest -ErrorAction SilentlyContinue
# Echo (install-full.cmd): code, its Python environment and models go; your files there (calendar, playlists,
# voice settings) stay unless -Purge
$Echo = Join-Path $env:USERPROFILE "echo-voice"
if (Test-Path "$Echo\echo_voice.py") {
    Remove-Item -Recurse -Force "$Echo\venv", "$Echo\models", "$Echo\voices", "$Echo\NarwalIntegration", "$Echo\__pycache__" -ErrorAction SilentlyContinue
    Remove-Item "$Echo\*.py", "$Echo\requirements*.txt" -ErrorAction SilentlyContinue
}
Remove-Item -Recurse -Force (Join-Path $env:LOCALAPPDATA "EchoPad\control-window") -ErrorAction SilentlyContinue
if ($Purge) {
    Remove-Item -Recurse -Force (Join-Path $env:USERPROFILE ".config\echopad"), (Join-Path $env:USERPROFILE ".cache\echopad"),
        (Join-Path $env:USERPROFILE ".config\echo-voice"), (Join-Path $env:USERPROFILE ".cache\echo-voice"), $Echo -ErrorAction SilentlyContinue
}
Write-Host "EchoPad removed." -ForegroundColor Cyan
