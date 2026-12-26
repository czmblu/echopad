# Apps of your PC on the panel

[← Back to the README](../README.md)

Two ways, both for Linux with X11:

| | Echo desktop | Second monitor |
|---|---|---|
| What it is | a small desktop that lives on the panel | the panel becomes a real monitor of the PC |
| Needs | `sudo apt install python3-xlib xvfb ffmpeg` | an NVIDIA card with `nvidia-settings`, `sudo apt install python3-xlib ffmpeg` and a [one-time setup](#second-monitor) |
| Moving an open app | it closes and reopens there | you drag it, nothing closes |

## Echo desktop

Apps you open there fill the panel and are used by touch:

- **tap** to click, **swipe** to scroll, **long press** for the right click, **long press and move** to drag; there is an on-screen keyboard;
- EchoPad's bar slides down from the small line at the top;
- app size: Small, Medium (1.25x) or Large.

On Cinnamon, a button next to minimize sends a window to the panel (turn it on in the Desktop tab), and one on the panel sends it back. Firefox and Chromium browsers keep their tabs, other apps reopen as they start. Apps already open on the PC have to be moved with the button, so they don't open twice.

## Second monitor

For NVIDIA cards with NVIDIA's driver, with one monitor connected. The driver is told that a monitor called "EchoPad" is plugged into a free output. In EchoPad's folder (`~/.local/share/echopad`) run:

```bash
python3 -m echopadlib.screen2
```

It changes nothing by itself: it writes two small files and prints the two `sudo` commands that install them, **and how to undo it**. After logging out and in, the **Desktop** tab has **Turn on**, and asks if the panel is to the right of your monitor or below it.

Good to know:

- your monitor goes black for a moment when you turn it on or off;
- **games:** it turns off by itself while one runs and comes back after, with its windows (you can switch that off). With two monitors on, G-SYNC usually stops working;
- **refresh rate:** it runs at your monitor's, up to 240 Hz, because a slower one slows the whole desktop down;
- **picture:** H.264 video at 60 frames per second in the Android app, a bit less in a browser, JPEG where video can't play;
- **mouse:** on Cinnamon it speeds up while it's on the panel (**Mouse speed** in the Desktop tab, needs `xinput`). With the panel below, push down along the bottom edge. A touch borrows the pointer and puts it back;
- on Cinnamon, windows dragged towards the panel don't snap to that edge.

Tested on one PC only (Linux Mint 22 Cinnamon, RTX 50 series, driver 595).
