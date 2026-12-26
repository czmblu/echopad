# EchoPad Control

[← Back to the README](../README.md)

What is running, at a glance, and a remote for the panel. It's in your PC's apps menu, and it works on your phone too.

![EchoPad Control on the PC: the server, Echo, the connected devices](img/control.jpg)

| Page | What it's for |
|---|---|
| **Status** | the server, Echo, the devices and the tabs, with restart buttons, a short log and the QR code to connect a device |
| **Panel** | the real panel. The tab you open there opens on your other devices too (a device can opt out: **Settings → Connect → Follow the PC**) |
| **Echo** | switches (microphone, private, night, quiet, do not disturb, offline), a box to type commands, and a live "Hey Echo" meter for when Echo doesn't react |
| **Camera** | what the Security camera sees, and [a webcam for the PC](#camera-and-webcam) |

In the background it also shows a desktop alert if EchoPad stops, Echo stops answering or the Echo Show drops. It opens in a window of its own (WebKit on Linux, Edge on Windows) or in your browser.

## On your phone

![On the left, EchoPad Control on a phone](img/phones.jpg)

In **Connect a device** (or **Settings → Connect** on a panel) pick **Control for phones** and scan the code. On Android the EchoPad app has a second icon for it; on iPhone [add the page to the Home Screen](../ios/README.md). **Panel** opens the whole EchoPad, turned sideways by itself.

## Away from home

1. Install [Tailscale](https://tailscale.com) (free for personal use) on the PC and on the phone, with the same account. On Linux, `sudo tailscale up --accept-dns=false` keeps your DNS settings as they are.
2. Pick **Control for phones** and **Anywhere** next to the QR code, and scan it. Make the phone's icon from this code: it works at home too.

EchoPad finds Tailscale by itself, only your own devices get in, and nothing is opened on your router.

The panel itself stays for your home Wi‑Fi, and from elsewhere it offers Control instead. To have it on mobile data too: **Settings → Connect → Away from home → Also on mobile data**. This is a convenience, not a lock: whoever has the code can still send commands.

## With the PC off

If an always-on device, like an Echo Show, has the EchoPad Android app as its [home screen](../android/README.md#home-screen), it serves Control by itself on port 8766, and the **Control for phones** code leads there. So Control always opens, and from it you can:

- **turn on the PC** (Wake-on-LAN). It needs a network cable and a BIOS that allows it ("Wake on LAN" or "Power On By PCI-E" on, "ErP" off). If the PC asks for a password when it starts, EchoPad starts after you log in: until then Control says so;
- **lock it, put it to sleep, restart it or turn it off** (a second tap confirms);
- open the **virtual EchoPad**, with made-up data, when the PC is off or you're away.

To use it away from home, install Tailscale on that device too.

## Camera and webcam

**Camera** shows what the [Security](../android/README.md#security) camera sees: movement, light, alarm, clips. The picture appears only when you ask, because looking turns the camera on. Press **Connect** once, with EchoPad unlocked on the device: the PC gets a key that can only look.

On Linux the same page can make that camera, or a phone's, **a webcam of the PC** called "EchoPad Camera", for Discord, OBS or the browser. Picture only, no sound, and it turns off after 10 minutes without a program using it. Once, it needs:

- **the virtual webcam:** `sudo apt install v4l2loopback-dkms ffmpeg`, then the three commands shown in the page;
- **for a phone's camera, https:** turn on HTTPS certificates in Tailscale's admin console and run `sudo tailscale serve --bg 8765`. The page then shows the QR code to scan.

> **Two warnings.** Certificates end up in public lists with the PC's Tailscale name, so first pick one that says nothing about you: `sudo tailscale set --hostname=echopad`. And use `serve`, never `funnel`, which would open EchoPad to the internet.
