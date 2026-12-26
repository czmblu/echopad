# Privacy

[← Back to the README](../README.md)

**EchoPad collects nothing.** No accounts, no analytics, no telemetry, no ads, and no EchoPad server anywhere: there is nothing to send data to, and there never will be.

- **Your devices only talk to your PC**, over your own Wi‑Fi or your own VPN. The Security pages talk to the device with the camera.
- **Settings, notifications, playtime and history stay on your PC**, in `~/.config/echopad`, `~/.cache/echopad` and `~/echo-voice` (Full).
- **Your voice is never sent anywhere:** the wake word and speech recognition run on your PC.
- **Security's password, pictures and clips stay on the device with the camera.**

## What goes out, and to whom

A few features need the internet. This is the complete list.

| When | Service | What it receives |
|---|---|---|
| Weather | [Open-Meteo](https://open-meteo.com) | the coordinates of your city, or the name you search |
| Finding your city: when you press "Use my location", or while none is set | [ipapi.co](https://ipapi.co), or [ipwho.is](https://ipwho.is) | a request from your connection (your public IP) |
| Synced lyrics | [LRCLIB](https://lrclib.net) | title, artist, album and length of the song |
| Song length, only if the browser doesn't report it | YouTube | the ID of the video you are already playing there |
| Ping in **Info**, and "Is the internet working?" | `1.1.1.1` | one ping packet |
| Updates, once a day | GitHub | a request for the latest release, and the download if it's newer (with Full, new Python packages from PyPI if Echo needs them) |
| The Control only package, at start and every 12 hours (a checkbox turns it off) | GitHub | the same request |

**Only if you turn them on**

| When | Service | What it receives |
|---|---|---|
| Security alerts | [ntfy](https://ntfy.sh) | a short text ("Something moved at 18:20"), the device's address on your network and a random topic name; never pictures. Whoever knows the topic name can read the alerts |
| The same alerts, if your network's DNS blocks ntfy or doesn't find it | Cloudflare (`1.1.1.1`) | a request for the address of `ntfy.sh` |
| A phone's camera as webcam, with `tailscale serve` | Tailscale, Let's Encrypt | a certificate for the PC's Tailscale name, which ends up in public lists; the pictures only travel between your devices |

**When you install**

| When | Service | What it receives |
|---|---|---|
| On Windows | python.org, PyPI | normal downloads: Python if it's missing, and the libraries in `light/requirements-windows.txt` |
| The Full package | PyPI, GitHub, Hugging Face (and Microsoft on Windows) | normal downloads: Python packages, wake word models, voice, Whisper, and the Visual C++ runtime if it's missing |
| Echo's first start | Hugging Face | a download of the small model (about 23 MB) Echo uses to understand sentences; not in offline mode |

Opening an app or a website is just your own programs doing what they normally do.

## Offline mode

**Settings → Privacy → Offline mode → On** (or `"offline": true` in `~/.config/echopad/config.json`): EchoPad and Echo contact nothing on the internet. You lose the weather, the lyrics, the ping and the update check; everything else keeps working, with the speech models already downloaded.

To skip only the location lookup, set your city in **Settings → Weather**, or `"weather_auto": false`.
