# EchoPad on Windows

[← Back to the README](../README.md)

1. Download `echopad-windows-X.Y.Z.zip` from the [releases](../../../releases) and extract it.
2. Double-click **install.cmd**, or **install-full.cmd** to have Echo too.
3. Windows asks once for permission: it's for the firewall rule that lets your tablet reach EchoPad, from your local network only.
4. Open **EchoPad Control** from the Start menu and connect a device.

It installs Python 3.12 from python.org if you don't have it, puts EchoPad in `%LOCALAPPDATA%\EchoPad` and starts it at login. It [updates itself](linux.md#updates). `uninstall.cmd` removes it.

## What works

Everything in the panel, except the Desktop tab and the webcam, which are only for Linux. A few details:

- **Notifications:** if Windows blocks them, allow them in Settings → Privacy & security → Notifications.
- **Music:** any player that shows in the Windows volume panel (Spotify, Edge, Chrome, Firefox, Media Player…). YouTube Music gets likes, queue and playlists with the userscript.
- **Recordings:** the trash button uses the Recycle Bin, and refuses when a file wouldn't fit in it.
- **NVIDIA GPU temperature** works by itself. The CPU's needs one more program, below.

## CPU temperature

Windows only shares it through a driver, and EchoPad doesn't install one. Without it the panel says "open LibreHardwareMonitor, web server on". To have it:

1. Run the free [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor) as administrator and let it install its PawnIO driver when it asks.
2. Turn on **Options → Remote Web Server → Run**. EchoPad reads it from `http://127.0.0.1:8085/data.json`, on this PC.
3. If Windows Firewall asks about it, you can say no.

Versions up to 0.9.3 and OpenHardwareMonitor work without the web server.

## Echo

**install-full.cmd** puts Echo in `%USERPROFILE%\echo-voice` with its own Python environment, the wake word models and the voice. It takes a few minutes and about 1 GB, more with an NVIDIA GPU. If Microsoft's Visual C++ runtime is missing, it installs that too, in the same permission request.

EchoPad starts Echo and restarts it if it closes; its log is in EchoPad Control. For now Echo can't move windows, type, take screenshots, or change the monitor's brightness and do-not-disturb on Windows, and it says so.
