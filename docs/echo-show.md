# EchoPad on an Echo Show

[← Back to the README](../README.md)

EchoPad was born on an Echo Show 5 (2nd gen, codename *cronos*) that runs **LineageOS** instead of Fire OS.

> Unlocking it is an advanced, risky procedure: follow the community guides on XDA Developers. This project does not ship or link any firmware.

## Set it up

1. Install the [EchoPad app](../android/README.md) and scan the QR code, or type the address.
2. Make it the [home screen](../android/README.md#home-screen): it opens when the device starts, [Security](../android/README.md#security) appears, and [Control works with the PC off](control.md#with-the-pc-off).
3. Optional: ADB, below.

## With ADB

EchoPad can also lower the screen's brightness at night (**Settings → Night**), update the app by itself, and show brightness, volume and uptime in **Info**.

1. Install `adb` on the PC: `sudo apt install adb`, or on Windows Google's *SDK Platform-Tools*, with the folder added to the PATH.
2. Turn on ADB on the Echo: over the network (port 5555), or with a cable, below.
3. In `~/.config/echopad/config.json` set `"echo_adb": true` and `"echo_ip": "<the Echo's IP>"`, then restart EchoPad.

### Better with a USB cable

**Network ADB lets anyone on your Wi‑Fi control the device, and get around the Security lock.** If the Echo is near the PC, use a micro-USB **data** cable from the port on its back (it still needs its power supply).

- EchoPad and Echo use the cable by themselves when it's there, and the network otherwise. They know the device by its serial number, remembered the first time it's reached over the network; a device seen only on the cable is used after you confirm it in EchoPad Control.
- Once **Control → Status** shows "USB cable", turn network ADB off where you turned it on (developer options, or the `persist.adb.tcp.port` property, which needs root) and restart the device.
- On Windows the cable also needs a USB driver: if `adb devices` lists nothing, keep using the network.

The panel is designed for this screen (about 788×394 CSS pixels) and scales to any other.
