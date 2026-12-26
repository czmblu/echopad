# EchoPad on Linux

[← Back to the README](../README.md)

Tested on Linux Mint 22 Cinnamon (X11) and Ubuntu 24.04 GNOME (Wayland). EchoPad only needs Python 3.10+, without extra libraries.

| Packages | For |
|---|---|
| `playerctl wmctrl xdotool pulseaudio-utils` | needed |
| `python3-qrcode` | the QR code |
| `python3-websockets` | OBS |
| `ffmpeg` | previews of the recordings |
| `adb` | [Echo Show](echo-show.md) extras |
| `python3-xlib`, `ffmpeg`, and `xvfb` or `xserver-xephyr` | the [Echo desktop](desktop.md) |

Instead of cloning the repository you can download `echopad-X.Y.Z.tar.gz` from the [releases](../../../releases). It includes the Android app too, so EchoPad can keep it up to date.

## Wayland

Music, notifications, OBS, games, weather, volume, PC controls and Echo's voice work the same. Wayland only limits what a program can do with other programs' windows:

| | Wayland |
|---|---|
| Open an app | yes |
| Bring an open app to the front | GNOME: with [Window Calls](https://extensions.gnome.org/extension/4724/window-calls/). KDE: with [kdotool](https://github.com/jinliu/kdotool). Otherwise EchoPad says it's already open |
| Discord call buttons | only if Discord runs under XWayland (the default) and has the focus: may not work |
| "Show desktop" | no |
| Echo: windows, typing, pressing keys | no, and Echo says so |
| Echo: lock the screen, do not disturb | yes (GNOME and Cinnamon) |
| Echo desktop | no, for now |

On X11 all of these work.

## Updates

EchoPad checks GitHub once a day, installs new versions by itself (Control and Echo too) and restarts in a few seconds. Every download is checked against the release's SHA-256 sums. Choose **Automatic**, **Ask first** or **Off** in **Settings → Updates**. Only copies installed with the installer (`install.sh`, or `install.cmd` on Windows) update: a copy you run from a folder of your own is left alone.

## Remove it

`./uninstall.sh` in the folder you installed from. Add `--purge` to delete your settings too.
