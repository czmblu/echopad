# EchoPad + Echo (full package)

Everything in the light package, plus **Echo**: an offline voice assistant with a dry sense of humour. Say **"Hey Echo"**, ask for something, and it answers through the panel (or your headphones in private mode). Nothing leaves your PC: wake word, speech recognition and voice all run locally.

## What Echo can do

- **Timers, alarms (also repeating), reminders and an agenda**, shown in the Timers and Agenda tabs, ringing on the panel even if the PC is off.
- **Music:** play, pause, next, volume, mute, Discord mute and deafen, a random playlist.
- **Your PC:** temperatures, CPU/GPU usage, battery of mouse and headphones, open apps and Steam games by name, switch windows, monitor brightness (DDC/CI), shutdown timer, do-not-disturb, OBS recording and clips. (On Windows: no window switching, typing, screenshots, monitor brightness or do-not-disturb yet.)
- **Answers:** time, date, weather (today, tomorrow, the weekend), maths and unit conversions, capitals and countries, a geography quiz, dice, coin flips, jokes and a fair amount of small talk.
- **Modes:** private (only in your headphones, Bluetooth or wired; on by default every time the PC starts), night (quieter voice, lights and screens down), quiet, do-not-disturb. All of them also from the panel.
- **Optional:** a Narwal robot vacuum on your home network (clean, vacuum, mop, dock, status).

The full list of commands is in [COMMANDS.md](COMMANDS.md).

## Requirements

- Everything the light package needs (see the main README).
- `python3-venv` and `pulseaudio-utils` (`parec`, `pactl`; they work with PipeWire too).
- **On Windows:** use `install-full.cmd` from `echopad-windows-X.Y.Z.zip` (see the main README): no Linux tools needed, the microphone and speakers go through `sounddevice` (`requirements-windows.txt`).
- About 3 GB of disk space (Python environment, Whisper and the voice).
- **An NVIDIA GPU is strongly recommended**: Whisper answers in about 0.1 s on the GPU. On the CPU a smaller model is used, slower and less accurate.
- A microphone. Echo speaks only English.

```bash
sudo apt install python3-venv pulseaudio-utils
```

## Install

```bash
cd full
./install.sh
```

It installs EchoPad, then Echo in `~/echo-voice` with its own Python environment, downloads the voice and the wake word base models, and starts the `echo-voice` user service. On its first start Echo also downloads Whisper (about 1.5 GB). After that it works offline.

```bash
journalctl --user -u echo-voice -f        # what Echo hears and does
systemctl --user restart echo-voice       # after changing its settings
```

To remove it: `./uninstall.sh` (add `--purge` to delete its settings, timers and calendar too).

## Settings

`~/.config/echo-voice/config.json`, created on first start:

| Key | Default | Meaning |
|---|---|---|
| `city`, `lat`, `lon` | empty | Weather. Empty = the city set in EchoPad (Settings → Weather) |
| `mic` | empty | Part of your microphone's name, as in `pactl list short sources`. Empty = the default one |
| `device_ip`, `device_adb` | from EchoPad | Tablet or Echo Show with network ADB: Echo lowers its brightness at night and raises its volume for loud alarms |
| `robot_host`, `robot_device_id`, `robot_product_key` | empty | Narwal robot vacuum on your network (see [narwal_client](echo-voice/NarwalIntegration)) |
| `whisper_hint` | empty | Words Whisper should expect, e.g. the names of your games: `"Launch Hollow Knight. Launch Factorio."` |
| `start_private` | `true` | Echo starts in private mode every time the PC is switched on (answers only in your headphones, or on the panel). `false` = it starts in normal mode |
| `whisper_gpu` | `""` | Whisper model used on an NVIDIA GPU (`""` = `distil-large-v3`). `large-v3-turbo` (1.6 GB) copes much better with accents and lets you say common commands in Italian; the "second chance" for unclear commands is tuned for these two models and stays off with others |

Other files in `~/echo-voice`, all optional:

- `voce.json`: voice, speed and "digital" effect. Easier from EchoPad, Settings → Voice.
- `luci.conf`: OpenRGB commands for night mode (examples inside). If the OpenRGB SDK server is running (`openrgb --server`, port 6742), turning night mode off puts back the exact colours you had before, instead of the "day" line.
- `playlists.txt`: your playlists, one per line: `name | YouTube Music link`.
- `~/.config/echo-voice/lines.json`: your own extra lines, `{"greet": ["Hello, captain."]}`. They are added to the built-in ones.

More voices: download any English [Piper voice](https://huggingface.co/rhasspy/piper-voices/tree/main/en) (`.onnx` and `.onnx.json`) into `~/echo-voice/voices`, then pick it in Settings → Voice.

## The wake word

"Hey Echo" is a custom [openWakeWord](https://github.com/dscripka/openWakeWord) model, trained on about 50,000 synthetic samples. It recognises about 96% of normal-volume tries. Before reacting, Echo double-checks with Whisper that it really heard "echo", which removes most false alarms. If it wakes up on its own, or misses you too often, raise or lower `ECHO_SOGLIA` (default `0.7`) in the service:

```bash
systemctl --user edit echo-voice     # add: [Service]  Environment=ECHO_SOGLIA=0.8
```

## Licences

Echo's code is MIT, like the rest of EchoPad. The models it uses have their own licences, and the "Hey Echo" model is **non-commercial only**: see [THIRD_PARTY.md](../THIRD_PARTY.md).
