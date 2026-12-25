<#
EchoPad for Windows: installer (double-click install.cmd).
Everything goes in your user folder (%LOCALAPPDATA%\EchoPad). Windows asks once for administrator permission,
only for the firewall rule that lets your tablet reach this PC (home networks only).

    install.cmd             normal installation (also to update: it replaces the old files, keeps your settings)
    install-full.cmd        the same plus Echo, the voice assistant (install.ps1 -Full), in %USERPROFILE%\echo-voice
    install.ps1 -Quiet      no questions (leaves the network type as it is)
#>
param([switch]$Quiet, [switch]$Full)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$PyVersion = "3.12.10"
$Src = if (Test-Path "$PSScriptRoot\app\echopad.py") { "$PSScriptRoot\app" } else { "$PSScriptRoot\..\light" }
$Dest = Join-Path $env:LOCALAPPDATA "EchoPad"
$Menu = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
$Startup = Join-Path $Menu "Startup"

function Say($t) { Write-Host $t -ForegroundColor Cyan }

function Find-Python {
    # the "py" launcher, then python in the PATH (not the Microsoft Store shortcut, which only opens the Store),
    # then the usual folders. Python 3.10 or newer.
    $cands = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        try { $cands += (& py -3 -c "import sys; print(sys.executable)" 2>$null) } catch {}
    }
    $p = Get-Command python -ErrorAction SilentlyContinue
    if ($p -and $p.Source -notlike "*\WindowsApps\*") { $cands += $p.Source }
    $cands += Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe", "$env:ProgramFiles\Python3*\python.exe" `
        -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | ForEach-Object { $_.FullName }
    foreach ($c in $cands) {
        if ($c -and (Test-Path $c)) {
            $ok = & $c -c "import sys; print(int(sys.version_info >= (3, 10)))" 2>$null
            if ($ok -eq "1") { return $c }
        }
    }
    return $null
}

function Install-Python {
    Say "Python isn't installed: downloading Python $PyVersion from python.org (about 25 MB)"
    $exe = Join-Path $env:TEMP "python-$PyVersion-amd64.exe"
    Invoke-WebRequest "https://www.python.org/ftp/python/$PyVersion/python-$PyVersion-amd64.exe" -OutFile $exe
    $sig = Get-AuthenticodeSignature $exe
    if ($sig.Status -ne "Valid" -or $sig.SignerCertificate.Subject -notlike "*Python Software Foundation*") {
        throw "The Python download isn't signed by the Python Software Foundation: stopping."
    }
    Say "Installing Python for your user only"
    Start-Process $exe -Wait -ArgumentList "/quiet InstallAllUsers=0 InstallLauncherAllUsers=0 PrependPath=1 Include_test=0"
    Remove-Item $exe -ErrorAction SilentlyContinue
}

function New-Shortcut($path, $target, $arguments, $icon) {
    $s = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
    $s.TargetPath = $target
    $s.Arguments = $arguments
    $s.WorkingDirectory = $Dest
    $s.IconLocation = $icon
    $s.Save()
}

# ---- Python
$py = Find-Python
if (-not $py) { Install-Python; $py = Find-Python }
if (-not $py) { throw "Python couldn't be installed. Install Python 3.12 from python.org, then run install.cmd again." }
$pyw = Join-Path (Split-Path $py) "pythonw.exe"           # pythonw: no black console window
if (-not (Test-Path $pyw)) { $pyw = $py }
Say "Python: $py"

# ---- EchoPad (and Echo) already running (update): stop them first
Get-CimInstance Win32_Process -Filter "Name like 'python%'" | Where-Object {
    $_.CommandLine -like "*\EchoPad\echopad.py*" -or $_.CommandLine -like "*\EchoPad\echopad-control.py*" -or
    ($Full -and $_.CommandLine -like "*\echo-voice\echo_voice.py*")
} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

# ---- files
Say "Installing EchoPad in $Dest"
New-Item -ItemType Directory -Force $Dest | Out-Null
Remove-Item -Recurse -Force (Join-Path $Dest "echopadlib") -ErrorAction SilentlyContinue
Copy-Item -Recurse (Join-Path $Src "echopadlib") $Dest
Get-ChildItem -Recurse -Directory -Filter __pycache__ (Join-Path $Dest "echopadlib") | Remove-Item -Recurse -Force
foreach ($f in "echopad.py", "echopad-control.py", "echopad.ico", "echopad.svg", "requirements-windows.txt") { Copy-Item (Join-Path $Src $f) $Dest }
Copy-Item (Join-Path $Src "echopad-*.png") $Dest
if (Get-ChildItem (Join-Path $Src "EchoPad-*.apk") -ErrorAction SilentlyContinue) {    # the Android app, for its updates
    Remove-Item (Join-Path $Dest "EchoPad-*.apk") -ErrorAction SilentlyContinue
    Copy-Item (Join-Path $Src "EchoPad-*.apk") $Dest
}

# ---- optional extras from PyPI: QR code, OBS control, music players and app notifications (requirements-windows.txt)
Say "Adding the optional libraries (QR code, OBS, music players, notifications)"
# PowerShell 5.1 stops on anything a program writes to its error output (pip's harmless warnings too)
$ErrorActionPreference = "Continue"
& $py -m pip install --user --quiet --disable-pip-version-check --no-warn-script-location -r (Join-Path $Dest "requirements-windows.txt") 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Host "  (skipped: no internet? EchoPad works without them)" }
$ErrorActionPreference = "Stop"

# ---- shortcuts: Start menu, and start at login
$icon = Join-Path $Dest "echopad.ico"
New-Shortcut (Join-Path $Menu "EchoPad Control.lnk") $pyw "`"$Dest\echopad-control.py`"" $icon
New-Shortcut (Join-Path $Startup "EchoPad.lnk") $pyw "`"$Dest\echopad.py`"" $icon
New-Shortcut (Join-Path $Startup "EchoPad Control (background).lnk") $pyw "`"$Dest\echopad-control.py`" --background" $icon

# ---- Echo needs Microsoft's Visual C++ runtime (onnxruntime, Whisper): many PCs have it already (games install
# it), a clean Windows doesn't. Downloaded from Microsoft, checked, installed in the same permission request below.
$vcredist = $null
if ($Full -and -not ((Test-Path "$env:SystemRoot\System32\msvcp140.dll") -and (Test-Path "$env:SystemRoot\System32\vcruntime140_1.dll"))) {
    Say "Echo needs the Microsoft Visual C++ runtime: downloading it from Microsoft (about 25 MB)"
    $vcredist = Join-Path $env:TEMP "vc_redist.x64.exe"
    Invoke-WebRequest "https://aka.ms/vs/17/release/vc_redist.x64.exe" -OutFile $vcredist -UseBasicParsing
    $sig = Get-AuthenticodeSignature $vcredist
    if ($sig.Status -ne "Valid" -or $sig.SignerCertificate.Subject -notlike "*Microsoft Corporation*") {
        throw "The Visual C++ runtime download isn't signed by Microsoft: stopping."
    }
}

# ---- firewall: the tablet must reach EchoPad on this PC. Only from your local network (LocalSubnet), on any
# network type: Windows often marks a home network as "Public", and then the tablet couldn't connect. EchoPad
# also asks every device for its code. With a rule for every network type Windows doesn't ask about Python.
$port = 8765
$cfgFile = Join-Path $env:USERPROFILE ".config\echopad\config.json"
if (Test-Path $cfgFile) { try { $c = Get-Content $cfgFile -Raw | ConvertFrom-Json; if ($c.port) { $port = [int]$c.port } } catch {} }
$admin = @"
Remove-NetFirewallRule -DisplayName 'EchoPad' -ErrorAction SilentlyContinue
foreach (`$p in '$py', '$pyw') {
    New-NetFirewallRule -DisplayName 'EchoPad' -Description 'EchoPad: your tablet reaches this PC (local network only)' ``
        -Direction Inbound -Action Allow -Protocol TCP -LocalPort $port -RemoteAddress LocalSubnet,100.64.0.0/10 -Program `$p ``
        -Profile Any | Out-Null
    # Windows adds 'Block' rules for Python when nobody answers its question: those go away
    Get-NetFirewallApplicationFilter -Program `$p -ErrorAction SilentlyContinue | Get-NetFirewallRule |
        Where-Object { `$_.Action -eq 'Block' -and `$_.Direction -eq 'Inbound' } | Remove-NetFirewallRule
}
"@
if ($vcredist) { $admin += "`nStart-Process '$vcredist' -Wait -ArgumentList '/install /quiet /norestart'" }
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
Say "Firewall: letting your tablet reach EchoPad on your local network (Windows asks for permission: choose Yes)"
if ($vcredist) { Say "   (the same permission installs the Visual C++ runtime for Echo)" }
try {
    if ($isAdmin) { Invoke-Expression $admin }
    else {
        $enc = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($admin))
        Start-Process powershell -Verb RunAs -Wait -WindowStyle Hidden -ArgumentList "-NoProfile -EncodedCommand $enc"
    }
} catch { Write-Host "  Not allowed ($($_.Exception.Message)): when Windows asks about Python, choose Allow." -ForegroundColor Yellow }

# ---- Echo, the voice assistant (install-full.cmd): its own Python environment in %USERPROFILE%\echo-voice.
# EchoPad starts it, restarts it if it closes, and shows its log in EchoPad Control.
if ($Full) {
    $EchoSrc = if (Test-Path "$PSScriptRoot\app\echo-voice\echo_voice.py") { "$PSScriptRoot\app\echo-voice" } else { "$PSScriptRoot\..\full\echo-voice" }
    $ReqDir = if (Test-Path "$EchoSrc\requirements.txt") { $EchoSrc } else { Split-Path $EchoSrc }
    $Echo = Join-Path $env:USERPROFILE "echo-voice"
    Say "Installing Echo in $Echo"
    New-Item -ItemType Directory -Force "$Echo\models", "$Echo\voices" | Out-Null
    Copy-Item "$EchoSrc\*.py" $Echo
    Copy-Item "$EchoSrc\models\hey_echo.onnx" "$Echo\models"
    Remove-Item -Recurse -Force "$Echo\NarwalIntegration" -ErrorAction SilentlyContinue
    Copy-Item -Recurse "$EchoSrc\NarwalIntegration" $Echo
    Copy-Item "$ReqDir\requirements.txt", "$ReqDir\requirements-windows.txt" $Echo   # the updater compares them

    Say "Echo's Python environment (a few minutes, about 1 GB, more with an NVIDIA GPU)"
    $vpy = "$Echo\venv\Scripts\python.exe"
    if (-not (Test-Path $vpy)) { & $py -m venv "$Echo\venv" }
    $ErrorActionPreference = "Continue"
    $pipArgs = @("-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--no-warn-script-location")
    & $vpy @pipArgs -r "$Echo\requirements.txt" -r "$Echo\requirements-windows.txt" 2>&1 | Out-Null
    $okLibs = $LASTEXITCODE -eq 0
    & $vpy @pipArgs --no-deps "openwakeword==0.6.0" 2>&1 | Out-Null
    $okLibs = $okLibs -and $LASTEXITCODE -eq 0
    if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
        Say "   NVIDIA GPU found: adding the CUDA libraries for Whisper"
        & $vpy @pipArgs nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*" 2>&1 | Out-Null
    }
    # where openWakeWord keeps its models (found without importing it: that needs the runtime below)
    $oww = (& $vpy -c "import os, importlib.util as u; print(os.path.join(os.path.dirname(u.find_spec('openwakeword').origin), 'resources', 'models'))" 2>$null)
    & $vpy -c "import onnxruntime, ctranslate2" 2>&1 | Out-Null
    $okRuntime = $LASTEXITCODE -eq 0
    $ErrorActionPreference = "Stop"
    if (-not $okLibs -or -not $oww) { throw "Echo's libraries didn't install (no internet?). Run install-full.cmd again." }
    if (-not $okRuntime) {
        throw "Echo's libraries can't start: install the Microsoft Visual C++ Redistributable (x64) from microsoft.com, then run install-full.cmd again."
    }

    Say "Models (wake word base models and the Piper voice, about 65 MB)"
    # openWakeWord's own downloader saves GitHub's error pages as models: only the three files Echo uses, checked
    $owwUrl = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1"
    $models = @{ "melspectrogram.onnx" = "ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f";
                 "embedding_model.onnx" = "70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f";
                 "hey_jarvis_v0.1.onnx" = "94a13cfe60075b132f6a472e7e462e8123ee70861bc3fb58434a73712ee0d2cb" }
    New-Item -ItemType Directory -Force $oww | Out-Null
    foreach ($name in $models.Keys) {
        $out = Join-Path $oww $name
        for ($i = 0; $i -lt 5; $i++) {
            if ((Test-Path $out) -and (Get-FileHash $out -Algorithm SHA256).Hash -eq $models[$name].ToUpper()) { break }
            Remove-Item $out -ErrorAction SilentlyContinue
            try { Invoke-WebRequest "$owwUrl/$name" -OutFile $out -UseBasicParsing } catch { Start-Sleep 3 }
        }
        if (-not ((Test-Path $out) -and (Get-FileHash $out -Algorithm SHA256).Hash -eq $models[$name].ToUpper())) {
            throw "Couldn't download $name (GitHub didn't answer properly): run install-full.cmd again in a few minutes."
        }
    }
    $voice = "en_GB-northern_english_male-medium"
    $voiceUrl = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_GB/northern_english_male/medium"
    foreach ($ext in "onnx", "onnx.json") {
        $out = "$Echo\voices\$voice.$ext"
        if (-not (Test-Path $out) -or (Get-Item $out).Length -lt 1000) {
            Invoke-WebRequest "$voiceUrl/$voice.$ext`?download=true" -OutFile $out -UseBasicParsing
        }
    }
    if ($vcredist) { Remove-Item $vcredist -ErrorAction SilentlyContinue }
    # EchoPad looks for Echo only when it starts: it starts right below
    Remove-Item (Join-Path $env:USERPROFILE ".cache\echo-voice\stopped") -ErrorAction SilentlyContinue
}

# ---- start
Start-Process $pyw -ArgumentList "`"$Dest\echopad.py`"" -WorkingDirectory $Dest
Start-Process $pyw -ArgumentList "`"$Dest\echopad-control.py`" --background" -WorkingDirectory $Dest
Write-Host ""
Say "Done. EchoPad starts now and at every login."
Write-Host "The first time, your browser opens a page with a QR code: scan it with your tablet or phone (same Wi-Fi)."
Write-Host "EchoPad Control is in the Start menu. To remove EchoPad: uninstall.cmd"
if ($Full) {
    Write-Host ""
    Say "Echo: say ""Hey Echo"". The first start downloads Whisper (about 500 MB, 1.5 GB with an NVIDIA GPU): give it a few minutes."
    Say "Echo starts in private mode: it answers on the screen, or in your headphones. To hear it from the panel, tap Private in the Echo tab."
    Write-Host "  Its log is in EchoPad Control (Status). Settings: $env:USERPROFILE\.config\echo-voice\config.json (microphone...)."
}
