# Settings files

[← Back to the README](../README.md)

What you change on the panel is saved in `~/.config/echopad/settings.json`. What depends on your PC is in `~/.config/echopad/config.json`, created on first run. Restart EchoPad after editing it.

| Key | Default | Meaning |
|---|---|---|
| `port` | `8765` | port of the panel |
| `offline` | `false` | offline mode, also in **Settings → Privacy** |
| `weather_city`, `weather_lat`, `weather_lon` | empty | set from **Settings → Weather** |
| `weather_auto` | `true` | with no city set, find the approximate place from your connection. If it's wrong, search your city |
| `apps` | empty | app buttons, also in **Settings → Apps** (empty = the first installed ones) |
| `discord_keys` | empty | the shortcuts you set in Discord (*User Settings → Keybinds*) for `mute`, `deafen` and `leave`, e.g. `"ctrl+shift+m"` (`RALT` = AltGr). A button appears only if its shortcut is set |
| `panel_anywhere` | `false` | the panel on mobile data too, also in **Settings → Connect → Away from home** |
| `echo_adb`, `echo_ip` | `false`, empty | [Echo Show over ADB](echo-show.md), and its address (empty = the device that opens the panel) |
| `steam_dir`, `prism_dir`, `gdlauncher_dir` | empty | found automatically: set them only if they live somewhere unusual |
| `obs_conf` | empty | file with `host:`, `port:` and `password:` lines for obs-websocket (default `~/.config/echopad/obs.conf`) |
| `assistant`, `assistant_dir` | `auto`, `~/echo-voice` | Full package: where Echo is |

Echo has its own file: see [Echo's settings](../full/README.md#settings).
