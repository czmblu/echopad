# EchoPad on an Echo Show 5 (2nd gen)

EchoPad started on an Echo Show 5 (2nd gen, codename *cronos*) that runs **LineageOS** instead of Fire OS. Unlocking it is an advanced, risky procedure: follow the community guides on XDA Developers. This project does not ship or link any firmware.

Once the Echo runs LineageOS:

1. Install a kiosk browser (for example *WebView Kiosk*), open the address from the QR code page and pin the app so it stays full screen.
2. Enable **network ADB** on the Echo (port 5555) and install `adb` on the PC (`sudo apt install adb` on Ubuntu and Mint; on Windows, Google's *SDK Platform-Tools*, with the folder added to the PATH).
3. In `~/.config/echopad/config.json` set `"echo_adb": true` and `"echo_ip": "<the Echo's IP>"`, then restart EchoPad.

With ADB, EchoPad can also:
- lower the screen brightness at night (**Settings → Night**);
- unlock audio playback in the WebView;
- show the Echo's brightness, volume and uptime in the **Info** tab.

### USB cable instead of network ADB

If the Echo is near the PC, a micro-USB **data** cable from the port on its back works too, and it is safer: network ADB lets anyone on your Wi-Fi control the device (and get around the Security lock). EchoPad and Echo use the cable by themselves when the device is on it, and the network otherwise. They recognise the device by its serial number, remembered the first time it is reached over the network (with no network ADB ever, the only device on the cable is used). The Echo still needs its power supply. Once the cable works (Control → Status shows "USB cable"), turn network ADB off where you turned it on (developer options, or the `persist.adb.tcp.port` property, which needs root) and restart the device. On Windows, ADB over a cable also needs a USB driver for the device: if `adb devices` lists nothing with the cable in, keep using the network.

The panel is designed for the Echo's screen (about 788×394 CSS pixels), but it scales to any landscape screen.
