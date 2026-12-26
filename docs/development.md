# The code

[← Back to the README](../README.md)

Python with only the standard library, and a panel in plain HTML, CSS and JavaScript: no build step. `python3 light/echopad.py` starts it from the repository.

| Folder | What's inside |
|---|---|
| `light/echopadlib/` | EchoPad, one module per topic (`light/echopad.py` only starts it) |
| `light/echopadlib/web/` | the panel: `index.html`, `style.css`, `js/NN-topic.js` (joined in order), Control, the pairing pages, the YouTube Music userscript |
| `full/echo-voice/` | Echo, the voice assistant (`echo_win.py`: microphone, speakers and system on Windows) |
| `android/`, `ios/` | the Android app, the two iPhone apps |
| `control/`, `windows/` | the installers of the Control only package and of Windows |
| `tools/` | checks, icons, screenshots, release files |

Where to look in `echopadlib/`:

| Files | Topic |
|---|---|
| `config.py`, `server.py` | settings, paths, version, the device code; the `/api` endpoints |
| `media.py`, `ytmusic.py` | players, volume, position, lyrics |
| `notifications.py`, `obs.py`, `games.py`, `recordings.py`, `routines.py`, `weather.py`, `pc.py` | the tabs |
| `control.py`, `hub.py`, `camera.py` | EchoPad Control; what the Echo Show needs to serve it with the PC off (`Hub.java`); the camera and the webcam |
| `windowing.py`, `echodesk.py`, `screen2.py`, `deskvideo.py` | windows; the Echo desktop; the second monitor; its video |
| `cinnamon/echo-desk@echopad/` | the Cinnamon button next to minimize |
| `winsys.py`, `winmedia.py`, `winvolume.py`, `wintemp.py` | Windows: system calls, players and notifications, volume, CPU temperature |
| `adbdev.py`, `echo_service.py`, `updates.py` | ADB, Echo's service, self-updates |
| `demo.py`, `web/virtual.js` | the virtual EchoPad |

## Checks

```bash
python3 tools/check_page.py          # walks every screen in headless Chrome and fails on any JavaScript error
python3 tools/check_page.py --demo   # the same, on the virtual EchoPad
android/tests/run.sh                 # the Security tab's password, and Control served with the PC off
~/echo-voice/venv/bin/python tools/check_commands.py    # Echo understands every phrase in full/COMMANDS.md
```

The first two also run on GitHub at every push, on Linux; on Windows it checks that EchoPad starts and answers.

`tools/screenshots.py` takes the pictures of the guides with made-up data, and `tools/make_release.sh` builds the release files.

The apps: [build the Android one](../android/README.md#build), [build the iPhone ones](../ios/README.md#build-them-yourself).
