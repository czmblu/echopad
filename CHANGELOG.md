# Changelog

What is new, in short. For how each thing works see [Every tab](docs/features.md) and the [guides](README.md#guides).

## 0.1.0

The first public version.

**The panel**
- A hub with an animated centre and tabs you can reorder, hide or turn off; four themes, a music ring that follows the beat, a night clock.
- Music with synced lyrics (YouTube Music, Spotify, Mornye and any other player), notifications, OBS, games with playtime, recordings, PC, routines, apps, weather, info.
- Settings with a search box, and an offline mode that stops every internet request.
- Self-updates from GitHub, checked against their SHA-256 sums.

**Echo, the voice assistant (Full)**
- "Hey Echo", offline speech recognition and voice.
- Timers, repeating alarms, reminders and an agenda, which ring on the panel even with the PC off.
- It understands what a sentence means, not only its keywords, opens and closes any app by name, and takes common commands in Italian with `large-v3-turbo`.
- Private, night, quiet and do-not-disturb modes.

**EchoPad Control**
- Status, restarts, switches, typed commands and the panel as a remote, on the PC and on the phone.
- Away from home with Tailscale. With an Echo Show it opens with the PC off too, and turns it on.
- The camera of the device, or of a phone, as a webcam of the PC (Linux).
- A package on its own, with a virtual EchoPad to try first.

**Security (Android app 0.4.2)**
- An alarm that locks EchoPad and records what moves, with text alerts, a page for the phone and an intercom.

**Apps on the panel (Linux, X11)**
- A small desktop for touch, or the panel as a second monitor (NVIDIA).

**Where it runs**
- Linux on X11 and Wayland, Windows 10/11.
- Android app, iPhone and iPad from the browser (or two `.ipa` files to sideload), Echo Show with LineageOS.
