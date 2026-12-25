# EchoPad

**Turn an old tablet, a phone or an Echo Show into a sci‑fi control panel for your Linux or Windows PC.**

EchoPad is a small server that runs on your PC and serves a full-screen touch panel to any device on your home Wi‑Fi. You get an animated hub with a glowing ring in the centre and tabs for music, notifications, OBS, games, weather, system info and more. There is no cloud and no account, and nothing is collected: everything stays on your network (see [Privacy](#privacy)).

![The hub: a glowing ring with a timer in the centre, tabs on both sides](docs/img/hub.jpg)

| | |
|---|---|
| ![Music tab with cover, controls and synced lyrics](docs/img/music.jpg) | ![The voice assistant Echo, with its log and mode buttons](docs/img/echo.jpg) |
| ![Weather tab: now, next hours and the week](docs/img/weather.jpg) | ![OBS tab while recording, with the replay buffer and scenes](docs/img/obs.jpg) |

<sub>Real screens, made-up data: they come from the virtual EchoPad (`tools/screenshots.py`).</sub>

## Two packages

| | **Light** (`light/`) | **Full** (`full/`) |
|---|---|---|
| Control panel | ✅ | ✅ |
| Music, notifications, OBS, games, recordings, PC, routines, info, weather | ✅ | ✅ |
| Voice assistant **Echo** ("Hey Echo", offline speech recognition and voice) | — | ✅ |
| Timers, alarms, agenda, assistant modes | — | ✅ |
| Size | about 1 MB of Python and web files | about 3 GB with the speech models, NVIDIA GPU recommended |

**Just curious?** Download only **EchoPad Control** (`control/`, or `echopad-control-X.Y.Z.tar.gz` in the releases). Without EchoPad on your PC it says "EchoPad not connected" and lets you **try a virtual EchoPad** on your screen: the real panel, where nothing you press has any effect (music and notifications are made up, no Echo voice assistant, the virtual EchoPad sends nothing to the internet). See [control/README.md](control/README.md).

## Features (light)

- **Hub**: a glowing ring in the centre (style *Halo*, or *Reactor* in **Settings → Center**) with the tabs on both sides, in several pages you swipe from anywhere. Double tap powers it up and down. In **Settings → Tabs** you reorder tabs, hide them from the hub (they keep working) or turn them off.
- **Music**: cover art, progress bar and synced lyrics (LRCLIB). It shows where you are listening (YouTube Music, Spotify, Spotify Web, YouTube, Mornye or any MPRIS player) with the player's icon, and the buttons that work there; the volume slider moves the player's own volume when it has one. YouTube Music gets the most: likes, queue and playlists, through a Violentmonkey userscript served by EchoPad. [Mornye](https://github.com/mornyeapp/Mornye) shows its queue and playlists too; to use them, and for shuffle and repeat, connect it once: tap **Connect Mornye** in the Music tab and type the 6-digit code from Mornye's Settings → Mornye on your phone → Pair a phone (it stays on this PC, 127.0.0.1).
- **Notifications** from your desktop, grouped by app.
- **Security** (Android app, on a device with a camera that has EchoPad as its home screen, e.g. an unlocked Echo Show): one button starts the alarm and **locks EchoPad** behind a password you choose the first time. When something moves it records a clip on the device and can send a text alert to your phone (ntfy). From your phone, on a page served by the device itself, you can look, record, start and stop the alarm, unlock EchoPad, and **listen to the room or talk through the device** (intercom: each one on its own, both off until you tap them). It keeps working with the PC off. Without the alarm, hold the centre to just **lock EchoPad** (password in Settings → Lock). See [android/README.md](android/README.md#security).
- **OBS**: start and stop recording, pause, replay buffer and clips, scenes, dropped frames, and recording settings (FPS, CBR/CQ, NVENC preset).
- **Games**: your Steam libraries (native or Flatpak) with covers and playtime, plus Minecraft instances from Prism Launcher (started directly) and GDLauncher. It can open a game tab by itself when a game starts.
- **Recordings**: OBS recordings and clips with previews. Play, show in folder, or open in Kdenlive or Audacity.
- **PC**: lock, sleep, restart, shut down, audio output, and a CPU/GPU graph for the last hour.
- **Routines**: chains of actions (apps, games, music, volume, OBS…) that run on tap, at a time, or when a game starts.
- **Apps**: up to 6 app buttons (Discord, Firefox, Spotify, Steam, OBS, Telegram…), picked in **Settings → Apps** among the ones installed. During a Discord call: Mute, Deafen and Leave buttons.
- **Music ring**: a ring around the centre (bars, a line, twisting strands, dots or a soft blob, in the theme colour or an iridescent "Prism") that follows the music playing on the PC, optionally pulsing to the beat, quicker for faster songs and locked to where the kick drum lands; **Beat timing** moves the pulse earlier or later if it doesn't match what you hear (**Settings → Center**).
- **Echo desktop** (Linux, X11): a second, small desktop that lives on the panel, not a copy of your monitor. Apps opened there fill the whole panel (EchoPad's bar slides down from the small line at the top and hides by itself) and are used by touch: tap to click, swipe to scroll, long press for the right click, long press and move to drag, an on-screen keyboard. App size: Small, Medium (1.25x, the default) or Large. A button next to minimize on your PC's windows (Cinnamon, turn it on in the Desktop tab) moves an app to the panel, and a button on the panel moves it back. Moving means the app closes and reopens on the other screen: Firefox and Chromium-based browsers keep their tabs, other apps reopen as they start. Apps already open on the PC (Firefox, Discord…) have to be moved with the button, so they don't open twice.
- **Echo as a real second monitor** (Linux, X11, NVIDIA card): with a [one-time setup](#echo-as-a-second-monitor) the panel is a monitor of the PC, to the right of yours or below it. Drag windows there with the mouse, or use the button next to minimize, and touch them on the panel: nothing closes or reopens.
- **Weather** (Open-Meteo, no key): the location is found from your internet connection, or you search your city. **Info** (everything at a glance), themes, animation speed, a night clock.

## Requirements

- Linux with a desktop session: X11 or Wayland. Tested on Linux Mint 22 Cinnamon (X11) and Ubuntu 24.04 GNOME (Wayland). On Wayland a few window features are limited, see [Wayland](#wayland).
- Python 3.10+ (standard library only).
- Needed: `playerctl wmctrl xdotool pulseaudio-utils`
- Optional: `python3-qrcode` (QR code), `python3-websockets` (OBS control), `ffmpeg` (recording previews), `adb` (Echo Show extras), `python3-xlib` and `xvfb` or `xserver-xephyr` (Echo desktop, with `ffmpeg`).

```bash
sudo apt install playerctl wmctrl xdotool pulseaudio-utils python3-qrcode python3-websockets ffmpeg python3-xlib xvfb
```

## Wayland

Most of EchoPad doesn't care about X11 or Wayland: music, notifications, OBS, games, weather, volume, PC controls, the panel and Echo's voice all work the same. Wayland only limits what a program may do with other programs' windows:

| Feature | X11 | Wayland |
|---|---|---|
| Open an app from the panel | yes | yes |
| Bring an already open app to the front | yes | GNOME: with the [Window Calls](https://extensions.gnome.org/extension/4724/window-calls/) extension. KDE: with [kdotool](https://github.com/jinliu/kdotool). Otherwise EchoPad says the app is already open (it doesn't open a second window) |
| Discord call buttons (mute, deafen, leave) | yes | only if Discord runs under XWayland (the default) and has the focus: may not work |
| "Show desktop" | yes | no |
| Echo: window commands, typing, pressing keys | yes | no: Echo says it can't do that on Wayland |
| Echo: lock the screen, do not disturb | yes | yes (GNOME and Cinnamon) |
| Echo desktop (apps on the panel) | yes | no, for now |

## Install (light)

For the full package with the Echo voice assistant, see [full/README.md](full/README.md) instead.

```bash
cd light
./install.sh
```

EchoPad starts right away and again at every login. The first time, it opens a page in your browser with a **QR code**:

1. Put the tablet or phone on the same Wi‑Fi as the PC.
2. Scan the QR code with its camera (or type the address shown under it).
3. Optional: "Add to home screen" or a kiosk browser keeps it full screen.

You can show the QR code again at any time: `http://127.0.0.1:8765/pair` on the PC, or **Settings → Connect** on the panel (to add another phone, scan the panel's screen).

On the PC, **EchoPad Control** (in your apps menu) is a page served by EchoPad (`/control`) in a window of its own (WebKit on Linux, preinstalled on Mint and Ubuntu; Edge on Windows; otherwise your browser). Its **Status** page shows what is running: the EchoPad server, Echo and whether it answers, the connected devices, the Echo Show over ADB and the tabs, a short log (the last 50 messages, with Echo's own lines), with buttons to restart them and to connect a device with the QR code. Its **Panel** page is the real panel and works as a remote: the tab you open there opens on the Echo Show and your other devices too (a device can opt out in **Settings → Connect → Follow the PC**). Its **Echo** page has quick switches (microphone, private, night, quiet, do not disturb, offline mode), a box to type commands to Echo, and a live "Hey Echo" meter (microphone level and wake word score, handy when Echo doesn't react). In the background from login, `echopad-control.py --background` shows a desktop alert if EchoPad stops, Echo stops answering or the Echo Show drops. Without EchoPad on the PC it shows "EchoPad not connected" and offers the virtual EchoPad instead.

**As an app:** on Android, install the [EchoPad app](android/README.md) (full screen, screen always on, connects by scanning the QR code). On iPhone and iPad, open the address in your browser (Safari, Firefox…) and tap **Share → Add to Home Screen**: [the guide](ios/README.md) covers EchoPad Security too. There are also apps to sideload (`.ipa`), not recommended: with a free Apple ID they must be renewed every 7 days.

**EchoPad Control on your phone:** in **Connect a device** (or **Settings → Connect** on a panel) pick **Control for phones** and scan the code. Same status, restarts, switches and typed commands to Echo, made for a small screen, and **Panel** opens the whole EchoPad, turning it sideways by itself. On Android the EchoPad app (0.3.4 or newer) has a second icon, **EchoPad Control**; on iPhone and iPad add the page to the Home Screen from the browser ([step by step](ios/README.md)).

**Away from home, also on mobile data, you use EchoPad Control:** install [Tailscale](https://tailscale.com) (free for personal use) on the PC and on the phone, with the same account. Then pick **Control for phones** and **Anywhere** next to the QR code: that address works on any network, and only for your own devices. By default the panel itself is for your home Wi-Fi: if you open it through Tailscale from somewhere else, it says so and offers Control, and back home it opens by itself. To use the panel on mobile data too, at home choose Settings → Connect → Away from home → **Also on mobile data**. (Make its icon from the **Anywhere** code too: with the **At home** one, on mobile data the phone can't reach the PC at all, so it can't show the notice.) This is a convenience, not a lock: whoever has the code can still send commands. EchoPad finds Tailscale by itself; nothing is opened on your router. Without an Echo Show (next paragraph) the PC must be on. On Linux, `sudo tailscale up --accept-dns=false` keeps your DNS settings as they are.

**With the PC off:** if a device that is always on, like an Echo Show, runs the EchoPad Android app as its home screen (0.3.9 or newer), that device serves EchoPad Control, on port 8766, and the **Control for phones** code leads there by itself. So Control always opens, and from it you can:

- **turn on the PC** (Wake-on-LAN, sent by the device inside your home). The PC needs a network cable, and its BIOS must allow it ("Wake on LAN" or "Power On By PCI-E" on, "ErP" off). If your PC asks for a password when it starts, EchoPad starts only after you log in: until then Control says so;
- lock it, put it to sleep, restart it or turn it off (a second tap confirms);
- open the **virtual EchoPad**: the real panel with made-up music, notifications and numbers, running entirely on the phone. **Panel** opens it when the PC is off or when you're away from home.

To use it away from home, install Tailscale on that device too. The code is the same as the PC's: whoever has it can use Control.

**Camera and webcam:** Control's **Camera** page shows what the camera of the Security tab sees (the picture only when you ask, because looking turns the camera on), what Security makes of it (movement against its threshold, and where it is, light, alarm, clips, alerts) and whether it's connected to the PC. Press **Connect** once, with EchoPad unlocked on the device: the PC gets a key of its own that can only look. On Linux the same page can make that camera, or a phone's, **a webcam of the PC** called "EchoPad Camera", for Discord, OBS or the browser (picture only, no sound). It turns itself off after 10 minutes without a program using it. What it needs, once:

- the virtual webcam: `sudo apt install v4l2loopback-dkms` and `ffmpeg`, then the three commands shown in the page;
- for a phone's camera, https (browsers don't give a page the camera without it): with Tailscale, turn on HTTPS certificates in its admin console and run `sudo tailscale serve --bg 8765`. The page then shows the QR code to scan. Certificates are published in public lists with the PC's Tailscale name, so first pick a name that says nothing about you: `sudo tailscale set --hostname=echopad`. Use `serve`, never `funnel`, which would open EchoPad to the internet.

### Echo as a second monitor

For NVIDIA cards with NVIDIA's driver on X11, with one monitor connected. The driver is told that a monitor called "EchoPad" is plugged into a free output; nothing has to be plugged in. Run this in EchoPad's folder (`~/.local/share/echopad`):

```bash
python3 -m echopadlib.screen2
```

It changes nothing by itself: it writes two small files and prints the two `sudo` commands that install them, plus how to undo it. After logging out and in, the **Desktop** tab has **Turn on**. Good to know:

- turning it on or off makes your monitor go black for a moment;
- the picture is H.264 video: in the Android app (0.3.8 or later) 60 frames per second, drawn by the device's video chip; in a browser somewhat fewer, and JPEG pictures where video can't play;
- on Cinnamon, windows dragged towards the panel don't snap to that edge (the other edges snap as usual);
- a small panel packs its pixels much closer than a monitor, so the PC's mouse would crawl there: on Cinnamon it speeds up while it's on the panel (**Mouse speed** − and + in the Desktop tab) and goes back to normal when it leaves. Needs `xinput`;
- the pretend monitor runs at your monitor's refresh rate (up to 240 Hz), because a slower second monitor slows the whole desktop down;
- it turns off by itself while a game runs, and comes back after with its windows (you can switch that off): with two monitors on, G-SYNC usually stops working;
- in the Desktop tab you say whether the panel is to the right of your monitor or below it: that's where the mouse crosses over (with the panel below, on Cinnamon, push down anywhere along the bottom edge);
- there is one mouse pointer, so a touch borrows it and puts it back.

Tested on one PC (Linux Mint 22 Cinnamon, RTX 50 series, driver 595). Without this setup the Desktop tab works as the separate desktop described above.

**Updates:** EchoPad checks GitHub once a day and installs new versions by itself (EchoPad Control and, with the full package, Echo too), then restarts in a few seconds. Every download is checked against the release's SHA-256 sums. Choose **Automatic**, **Ask first** or **Off** in **Settings → Updates**. Only copies installed with `install.sh` update; a copy you run from a folder of your own is left alone.

To remove it: `./uninstall.sh` (add `--purge` to delete your settings too).

## Windows

Download `echopad-windows-X.Y.Z.zip` from the releases, extract it and double-click **install.cmd**. It installs Python 3.12 from python.org for your user if you don't have it, copies EchoPad to `%LOCALAPPDATA%\EchoPad`, adds **EchoPad Control** to the Start menu, starts EchoPad at login, and adds one firewall rule (Windows asks for permission once) so your tablet can reach EchoPad from your local network only. `uninstall.cmd` removes it.

**Echo on Windows:** double-click **install-full.cmd** instead. It installs EchoPad as above plus Echo in `%USERPROFILE%\echo-voice` with its own Python environment (a few minutes, about 1 GB, more with an NVIDIA GPU), the wake word models and the voice; if your PC doesn't have Microsoft's Visual C++ runtime (many have it already) it downloads it from Microsoft and installs it in the same permission request. There is no systemd on Windows: EchoPad starts Echo, restarts it if it closes, and EchoPad Control shows its log. Echo answers questions, timers, alarms, weather, music, apps, Steam games, CPU and memory, lock and power on Windows too; moving windows, typing for you, screenshots, monitor brightness and do-not-disturb are Linux only for now (Echo says so).

Works on Windows: the panel, app buttons and windows, PC controls, notifications from your apps (from the Windows notification center: if Windows blocks it, allow it in Settings → Privacy & security → Notifications), music from any player that shows in the Windows volume panel (Spotify, Edge, Chrome, Firefox, Media Player...: title, artist, cover, position, play/pause, next, seek, and shuffle/repeat where the player shares them), the music volume of the player only, like on Linux (and the system volume), YouTube Music with the userscript (likes, queue, playlists), Steam games and playtime, Minecraft instances (Prism Launcher and GDLauncher), OBS, recordings (previews and 30-second clips use the `ffmpeg` that comes with the `imageio-ffmpeg` library; the trash button uses the Recycle Bin, and refuses when a file wouldn't fit in it), routines, weather, info, EchoPad Control with its alerts, and self-updates. Choosing the audio output in the PC tab works too (the same switch the Windows sound settings use). The music ring around the center works too (it listens to what your PC plays, with WASAPI loopback). **CPU temperature:** Windows only shares it through a driver, and EchoPad doesn't install one. Run the free [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor) as administrator, let it install its PawnIO driver when it asks, and turn on **Options → Remote Web Server → Run**: EchoPad reads its sensors from `http://127.0.0.1:8085/data.json` on this PC (versions up to 0.9.3 and OpenHardwareMonitor through Windows' WMI, no web server needed). If Windows Firewall asks about LibreHardwareMonitor, you can say no: EchoPad only needs it on this PC. Without it the panel says "open LibreHardwareMonitor, web server on". NVIDIA GPU temperatures work without it (nvidia-smi).

## Configuration

Settings you change on the panel are saved in `~/.config/echopad/settings.json`. Things that depend on your PC live in `~/.config/echopad/config.json`, which is created on first run:

| Key | Default | Meaning |
|---|---|---|
| `port` | `8765` | Port of the panel |
| `weather_city`, `weather_lat`, `weather_lon` | empty | Set from **Settings → Weather** (search or "Use my location") |
| `weather_auto` | `true` | With no city set, find the approximate location from the internet connection (ipapi.co). It can be off by some distance: search your city if it is wrong |
| `apps` | empty | App buttons, also set from **Settings → Apps** (empty = the first installed ones) |
| `discord_keys` | empty | Shortcuts you set in Discord (*User Settings → Keybinds*) for `mute`, `deafen`, `leave`, e.g. `"ctrl+shift+m"` (`RALT` = AltGr). A button appears only if its shortcut is set |
| `echo_adb` | `false` | `true` on an Echo Show / Android device with network ADB: screen brightness at night, audio unlock, device info |
| `echo_ip` | empty | IP of that device (empty = the one the panel is opened from) |
| `steam_dir`, `prism_dir`, `gdlauncher_dir` | empty | Found automatically. Set them only if they live somewhere unusual |
| `obs_conf` | empty | File with `host:`, `port:` and `password:` lines for obs-websocket (default `~/.config/echopad/obs.conf`) |
| `assistant`, `assistant_dir` | `auto`, `~/echo-voice` | Full package only (the Echo voice assistant) |

Restart EchoPad after editing `config.json`.

## Privacy

**EchoPad collects nothing.** No accounts, no analytics, no telemetry, no ads, and no EchoPad server anywhere: there is nothing to send data to, and there never will be.

- **Everything runs on your PC, inside your home network.** The tablet, phone or Echo Show only talks to your PC, over your own Wi‑Fi (or through your own VPN, if you set one up to use EchoPad Control away from home). The Android app only talks to the PC you connected it to (and to ntfy, if you turn on the Security tab's alerts). The iPhone apps only talk to your PC and to the device with the camera. Security's password, pictures and clips stay on the device with the camera.
- **Your settings, notifications, playtime and history stay on your PC**, in `~/.config/echopad`, `~/.cache/echopad` and (full package) `~/echo-voice`.
- **Echo listens locally.** The wake word and speech recognition (Whisper) run on your PC: your voice is never sent anywhere.

A few features need the internet. They ask public services for one thing only, and never send anything about you beyond what is listed here:

| Feature | Service | What it receives |
|---|---|---|
| Weather (panel and Echo) | [Open-Meteo](https://open-meteo.com) | the coordinates of your city (or the name you search) |
| "Use my location" for the weather, only while no city is set | [ipapi.co](https://ipapi.co), fallback [ipwho.is](https://ipwho.is) | a request from your internet connection (your public IP) |
| Synced lyrics | [LRCLIB](https://lrclib.net) | title, artist, album and length of the song playing |
| Security alerts on your phone, off until you turn them on | [ntfy](https://ntfy.sh) | a short text ("Something moved at 18:20"), the address of the device on your network and a random topic name; never pictures. Whoever knows the topic name can read the alerts |
| The same alerts, only when your network's DNS blocks ntfy or doesn't find it | Cloudflare (`1.1.1.1`) | a request for the address of `ntfy.sh`, nothing about the alert |
| A phone's camera as webcam, only if you set up `tailscale serve` | Tailscale, Let's Encrypt | Tailscale gets a certificate for the PC's Tailscale name, which ends up in public certificate lists; the pictures only travel between your own devices |
| Song length, only when the browser doesn't report it | YouTube | the ID of the video you are already playing there |
| Ping in **Info** and "Is the internet working?" | `1.1.1.1` | one ping packet |
| Updates, once a day (**Settings → Updates**: Automatic, Ask first or Off) | GitHub | a request for the latest release; the download only if it's newer (and, with the full package, new Python packages from PyPI only if Echo needs them) |
| EchoPad Control only package, once in a while (a checkbox turns it off) | GitHub | the same request for the latest release |
| Installing on Windows (once, and when an update needs a new one) | python.org, PyPI | the Python installer, if you don't have Python; the libraries in `light/requirements-windows.txt` (QR code, OBS control, ffmpeg, Windows' own APIs for players and notifications) |
| Installing the full package (once) | PyPI, GitHub, Hugging Face (and Microsoft on Windows) | normal downloads of the Python packages, wake word models, Piper voice and Whisper; on Windows the Visual C++ runtime from Microsoft, only if it's missing |
| Echo's first start (once) | Hugging Face | a plain download of the small sentence model (about 23 MB) Echo uses to understand sentences; not in offline mode |

Opening an app or a website (YouTube Music, Discord…) is just your own programs doing what they normally do.

**Offline mode** turns all of the above off: **Settings → Privacy → Offline mode → On** (or `"offline": true` in `~/.config/echopad/config.json`). EchoPad and Echo then contact no service on the internet at all; the panel loses the weather, the synced lyrics, the ping and the update check, and everything else keeps working. Echo uses the speech models it already downloaded and answers "offline mode" to weather questions. To only skip the location lookup, set your city in **Settings → Weather** or `"weather_auto": false`.

## Security

EchoPad can launch programs and shut down your PC. Anyone who has the address with its code (`?k=…`) can use it. So:

- use it **only on your home network, or through a VPN of yours such as Tailscale**: never forward its port to the internet;
- don't share the QR code or the address;
- to change the code, delete `~/.config/echopad/token` and restart EchoPad (every device must scan again).

## Echo Show

EchoPad was born on an Echo Show 5 (2nd gen) running LineageOS. See [docs/echo-show.md](docs/echo-show.md). Any tablet or phone with a browser works just as well.

## Code layout

```
light/echopad.py            starts EchoPad (the code is in echopadlib/)
light/echopadlib/           one module per topic:
  config.py                   settings, paths, version, the device code
  server.py                   the /api endpoints, status(), main()
  media.py, ytmusic.py        players, volume, position, lyrics, YouTube Music userscript
  notifications.py, obs.py, games.py, recordings.py, routines.py, weather.py, pc.py, ...
  camera.py                   the device's or a phone's camera in EchoPad Control, and as a webcam (v4l2loopback)
  hub.py                      what the Echo Show needs to serve Control when the PC is off (android/.../Hub.java)
  web/virtual.js              the virtual EchoPad: the PC's answers, made up in the browser
  windowing.py                windows (X11, Wayland and Windows)
  winsys.py, winmedia.py      Windows: system calls (ctypes), players and notifications (pywinrt)
  winvolume.py                Windows: volume per app, system volume, audio output, music ring capture (Core Audio)
  deskvideo.py                the second screen as H.264 video (NVENC, or x264), 60 frames per second
  screen2.py                  the panel as a real second monitor (NVIDIA): turning it on, windows, touch
  echodesk.py                 the Echo desktop: a virtual X screen, a tiny window manager, touch input, moving apps
  cinnamon/echo-desk@echopad/ Cinnamon extension: the "move to the Echo" button next to minimize
  wintemp.py                  Windows: CPU temperature from LibreHardwareMonitor (its web server, or WMI)
  adbdev.py                   ADB to the Echo device: the USB cable when it's there, the network otherwise
  echo_service.py             Echo's service: systemd on Linux, run and restarted by EchoPad on Windows
  updates.py, demo.py         self-updates, the virtual EchoPad
  web/                        the panel: index.html, style.css, js/NN-topic.js (joined in order), pair and
                              "wrong code" pages, the YouTube Music userscript
light/echopad-control.py    opens EchoPad Control (the page is echopadlib/web/control.html, its API control.py)
full/echo-voice/            Echo, the voice assistant (echo_win.py: microphone, speakers and system on Windows)
android/, ios/              the Android app, the two iPhone apps (EchoPad and EchoPad Security)
windows/                    install.cmd, install-full.cmd (with Echo), uninstall.cmd
tools/check_page.py         walks every screen of the panel in headless Chrome (also on GitHub)
```

## About this project

The features are a pretty random mix: whatever seemed useful at the time went in. They all come from everyday use though, and that's where they turn out handy. If you have suggestions, please let me know: open an [issue](../../issues) with your idea, a bug, or something you'd remove.

## License

MIT, see [LICENSE](LICENSE). The models and services used have their own licences: see [THIRD_PARTY.md](THIRD_PARTY.md) (the "Hey Echo" model is non-commercial only).

EchoPad is not affiliated with Amazon, Valve, OBS Project, Google or YouTube. "Echo" and the other names are trademarks of their owners.
