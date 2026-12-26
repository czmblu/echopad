# Echo, the voice assistant (Full package)

[← Back to the README](../README.md)

Everything in Light, plus **Echo**: an offline assistant with a dry sense of humour. Say **"Hey Echo"**, wait for the chime, ask. It answers through the panel, or in your headphones in private mode. The wake word, speech recognition and voice all run on your PC.

![Echo's tab, with what it heard, its answers and the mode buttons](../docs/img/echo.jpg)

- **Time:** timers, repeating alarms, reminders and an agenda. They ring on the panel even with the PC off.
- **Music:** play, pause, next, volume, mute, Discord mute and deafen, a random playlist.
- **Your PC:** temperatures, usage, battery of mouse and headphones, apps and Steam games by name, windows, brightness, shutdown timer, OBS.
- **Answers:** weather, maths, conversions, capitals, a geography quiz, jokes and small talk.
- **Modes:** private (only in your headphones, on every time the PC starts), night, quiet, do not disturb.
- **Optional:** a Narwal robot vacuum on your home network.

**[Everything you can say](COMMANDS.md)**

## Install

**Windows:** double-click `install-full.cmd` ([guide](../docs/windows.md#echo)). **Linux**, after the packages and the `git clone` of the [main README](../README.md#linux):

```bash
sudo apt install python3-venv pulseaudio-utils
cd echopad/full
./install.sh
```

It needs about 3 GB of disk and a microphone. **An NVIDIA GPU is strongly recommended**: with it Whisper answers in about 0.1 s, on the CPU a smaller model is slower and less accurate. Echo speaks only English.

On its first start Echo downloads Whisper (about 1.5 GB), then it works offline. `./uninstall.sh` removes it (add `--purge` to delete its settings, timers and calendar too).

```bash
journalctl --user -u echo-voice -f        # what Echo hears and does
systemctl --user restart echo-voice       # after changing its settings
```

## Settings

In `~/.config/echo-voice/config.json`, created on first start:

| Key | Default | Meaning |
|---|---|---|
| `city`, `lat`, `lon` | empty | weather (empty = the city set in EchoPad) |
| `mic` | empty | part of your microphone's name, as in `pactl list short sources` (empty = the default one) |
| `start_private` | `true` | start in private mode every time the PC is switched on |
| `whisper_gpu` | empty | model used on an NVIDIA GPU (empty = `distil-large-v3`). **`large-v3-turbo`** (1.6 GB) copes much better with accents and lets you say common commands in Italian. The "second chance" for unclear commands works only with these two |
| `whisper_hint` | empty | words to expect, e.g. your games: `"Launch Hollow Knight. Launch Factorio."` |
| `device_ip`, `device_adb` | from EchoPad | tablet or Echo Show with ADB: lower brightness at night, higher volume for loud alarms |
| `robot_host`, `robot_device_id`, `robot_product_key` | empty | Narwal robot vacuum ([narwal_client](echo-voice/NarwalIntegration)) |

Other files, all optional:

| File | What's in it |
|---|---|
| `~/echo-voice/voce.json` | voice, speed and "digital" effect. Easier from **Settings → Voice** |
| `~/echo-voice/playlists.txt` | your playlists, one per line: `name \| YouTube Music link` |
| `~/echo-voice/luci.conf` | OpenRGB commands for night mode (examples inside). With the OpenRGB SDK server running (`openrgb --server`, port 6742), your colours come back exactly as they were |
| `~/.config/echo-voice/lines.json` | your own extra lines: `{"greet": ["Hello, captain."]}` |

**More voices:** put any English [Piper voice](https://huggingface.co/rhasspy/piper-voices/tree/main/en) (`.onnx` and `.onnx.json`) in `~/echo-voice/voices`, then pick it in **Settings → Voice**.

## The wake word

"Hey Echo" is a custom [openWakeWord](https://github.com/dscripka/openWakeWord) model, trained on about 50,000 synthetic samples. It recognises about 96% of normal-volume tries, and Echo double-checks with Whisper before reacting.

If it wakes up on its own, raise the threshold; if it misses you, lower it (default `0.7`):

```bash
systemctl --user edit echo-voice     # add: [Service]  Environment=ECHO_SOGLIA=0.8
```

## Licences

Echo's code is MIT. The models have their own licences, and the "Hey Echo" one is **non-commercial only**: see [THIRD_PARTY.md](../THIRD_PARTY.md).
