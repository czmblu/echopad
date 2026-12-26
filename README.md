# EchoPad

**Turn an old tablet, a phone or an Echo Show into a sci‑fi control panel for your Linux or Windows PC.**

A small server runs on your PC and any device on your Wi‑Fi opens the panel in full screen: music, notifications, OBS, games, weather, and an optional offline voice assistant. Free, no account, no cloud, [nothing collected](#privacy).

![The hub: a glowing ring with a timer in the centre, tabs on both sides](docs/img/hub.jpg)

**[Install](#install)** · **[Features](#features)** · **[Guides](#guides)** · **[Website](https://czmblu.github.io/echopad/)** · **[Downloads](../../releases)**

## Pick a package

| | What you get | Needs |
|---|---|---|
| **Light** | the whole panel | about 1 MB |
| **Full** | the panel + **Echo**, the voice assistant, with timers, alarms and agenda | about 3 GB, a microphone, ideally an NVIDIA GPU |
| **Control only** | a **virtual EchoPad** to try first: the real panel, where nothing you press has any effect | Linux ([how to](control/README.md)) |

You can start with Light and install Full later: your settings stay.

## Install

### Linux

```bash
sudo apt install git playerctl wmctrl xdotool pulseaudio-utils python3-qrcode python3-websockets ffmpeg
git clone https://github.com/czmblu/echopad.git
cd echopad/light
./install.sh
```

For **Full**, also `sudo apt install python3-venv` and use `cd echopad/full` ([guide](full/README.md)).

No root, nothing system-wide, and it starts by itself at every login. It needs Python 3.10+ and X11 or Wayland; tested on Linux Mint 22 (Cinnamon) and Ubuntu 24.04 (GNOME).

> **On Wayland** almost everything works. To bring open windows to the front you need [Window Calls](https://extensions.gnome.org/extension/4724/window-calls/) on GNOME or [kdotool](https://github.com/jinliu/kdotool) on KDE. [What changes](docs/linux.md#wayland).

### Windows 10/11

Download `echopad-windows-X.Y.Z.zip` from the [releases](../../releases), extract it and double-click **install.cmd**, or **install-full.cmd** to have Echo too. [Windows guide](docs/windows.md).

### Connect a device

The installer opens a page with a **QR code**. Put the tablet or phone on the same Wi‑Fi and scan it: done. You find the code again in **Settings → Connect**, or at `http://127.0.0.1:8765/pair` on the PC.

| Device | Best way |
|---|---|
| Android | the [EchoPad app](android/README.md): full screen, always on, updates itself |
| iPhone, iPad | the browser, then **Share → Add to Home Screen** ([guide](ios/README.md)) |
| Echo Show | LineageOS + the Android app ([guide](docs/echo-show.md)) |
| Anything else | any browser |

## Features

### Music

![Music tab with cover, controls and synced lyrics](docs/img/music.jpg)

YouTube Music, Spotify, [Mornye](https://github.com/mornyeapp/Mornye) or any other player, with synced lyrics, queue and playlists where the player allows it. A ring around the centre follows the beat.

### Everything else on your desk

| | |
|---|---|
| ![Notifications from Discord, Telegram, Steam and Thunderbird](docs/img/notifications.jpg) | ![OBS tab while recording, with the replay buffer and scenes](docs/img/obs.jpg) |
| **Notifications**, grouped by app | **OBS**: record, clips, scenes, settings |
| ![Weather tab: now, next hours and the week](docs/img/weather.jpg) | ![The hub in the four themes: Sky, Cobalt, Orange and Silver](docs/img/themes.jpg) |
| **Weather** for today and the week | **Four themes**, and tabs in the order you like |

There are also **Games** (Steam and Minecraft, with playtime), **Recordings**, **PC** (lock, sleep, audio output, CPU and GPU), **Routines**, **Apps** with Discord call buttons, and **Info**. [Every tab, explained](docs/features.md).

### Echo, the voice assistant (Full)

![Echo's tab, with what it heard, its answers and the mode buttons](docs/img/echo.jpg)

Say **"Hey Echo"** and ask: timers, alarms, music, apps, weather, temperatures. It has a dry sense of humour and listens only on your PC. [What you can say](full/COMMANDS.md).

### Your phone as a remote, and a camera that keeps watch

![On the left EchoPad Control on a phone, on the right the Security page with the camera](docs/img/phones.jpg)

- **EchoPad Control** (left) shows what is running and works away from home too, through [Tailscale](https://tailscale.com). With an Echo Show it even turns the PC on. [Guide](docs/control.md).
- **Security** (right) makes an Echo Show or an Android tablet a camera with an alarm, clips, alerts and an intercom, also with the PC off. [Guide](android/README.md#security).

### Apps on the panel (Linux, X11)

Open your PC's apps on the panel and use them by touch, or make it a real **second monitor** (NVIDIA). [Guide](docs/desktop.md).

<sub>The pictures show real screens with made-up data (`tools/screenshots.py`).</sub>

## Privacy

**EchoPad collects nothing.** No accounts, no analytics, no EchoPad server. Your settings, notifications and history stay on your PC, your voice is never sent anywhere, and the camera's clips stay on the device that films them.

A few features ask a public service for one thing each: weather (Open‑Meteo), finding your city (ipapi.co, ipwho.is), lyrics (LRCLIB), song length (YouTube), ping (`1.1.1.1`), updates (GitHub), alerts if you turn them on (ntfy, Cloudflare), and the downloads when you install. **[What each one receives](docs/privacy.md)**.

**Settings → Privacy → Offline mode** turns them all off.

## Security

EchoPad can open programs and shut down your PC, and whoever has its address with the code (`?k=…`) can use it. So:

- use it **only at home, or through a VPN of yours** such as Tailscale. Never forward its port to the internet;
- don't share the QR code or the address;
- to change the code, delete `~/.config/echopad/token` and restart EchoPad: every device scans again.

## Guides

| | |
|---|---|
| [Every tab](docs/features.md) | what each one does |
| [Linux](docs/linux.md) · [Windows](docs/windows.md) | packages, Wayland, updates, removing EchoPad |
| [Android](android/README.md) · [iPhone and iPad](ios/README.md) · [Echo Show](docs/echo-show.md) | the devices |
| [EchoPad Control](docs/control.md) | on the PC, on the phone, away from home, with the PC off, webcam |
| [Apps on the panel](docs/desktop.md) | Echo desktop and second monitor |
| [Echo](full/README.md) · [What you can say](full/COMMANDS.md) | the voice assistant |
| [Settings files](docs/configuration.md) · [Privacy](docs/privacy.md) | the details |
| [The code](docs/development.md) · [Changelog](CHANGELOG.md) | for developers |

## Ideas and bugs

The features are a pretty random mix: whatever seemed useful at the time went in, and they all come from everyday use. If you have an idea, find a bug or would remove something, open an [issue](../../issues).

## License

MIT, see [LICENSE](LICENSE). The models and services have their own licences, listed in [THIRD_PARTY.md](THIRD_PARTY.md): the "Hey Echo" model is **non-commercial only**.

EchoPad is not affiliated with Amazon, Valve, OBS Project, Google or YouTube. "Echo" and the other names are trademarks of their owners.
