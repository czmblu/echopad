EchoPad for Windows
===================

Turn a tablet, a phone or an Echo Show into a touch control panel for this PC.

Install
  1. Extract this zip anywhere (for example in Downloads).
  2. Double-click install.cmd (or install-full.cmd for EchoPad plus Echo, the voice assistant:
     a few minutes more, about 1 GB, and Microsoft's Visual C++ runtime if your PC doesn't have it).
     - If Python isn't installed, it downloads Python 3.12 from python.org and installs it for your user.
     - Windows asks once for permission (a shield icon, maybe blinking in the taskbar): choose Yes.
       It's for the firewall rule that lets your tablet reach this PC, from your local network only.
  3. EchoPad starts now and at every login. Open "EchoPad Control" from the Start menu, press
     "Connect a device" and scan the QR code with the tablet or phone, on the same Wi-Fi.

Update: EchoPad updates itself (Settings > Updates). Or run install.cmd from a newer zip: your settings stay.
Remove: double-click uninstall.cmd (add -Purge in a terminal to delete your settings too).

What works on Windows: the panel, app buttons, windows, PC controls, notifications from your apps,
music from any player in the Windows volume panel (Spotify, Edge, Chrome, Firefox, Media Player...),
YouTube Music (with the userscript), Steam games and playtime, Minecraft instances (Prism Launcher and
GDLauncher), OBS, recordings, routines, weather, info, EchoPad Control and its alerts, the music volume per app, choosing the audio output, the music
ring, and Echo (install-full.cmd).
CPU temperature: Windows needs a driver for it. Run LibreHardwareMonitor (free, github.com/
LibreHardwareMonitor) as administrator, let it install its PawnIO driver, and turn on
Options > Remote Web Server > Run: EchoPad reads its sensors on this PC (127.0.0.1:8085).
If Windows Firewall asks about it, you can say no. NVIDIA GPU temperatures work without it.
If the Notifications tab says Windows is blocking EchoPad: Settings > Privacy & security >
Notifications > allow apps to access your notifications.

Echo on Windows: EchoPad starts it and restarts it if it closes; its log is in EchoPad Control.
Echo can't move windows, type, take screenshots or change the monitor brightness on Windows yet.

Privacy: nothing is collected. Installing downloads Python from python.org (if missing) and a few
libraries from PyPI (QR code, OBS control, ffmpeg, Windows' own APIs for players and notifications: the list is
in requirements-windows.txt). See the README on GitHub for the full list.
