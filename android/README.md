# EchoPad for Android

A tiny app (about 430 KB) that shows your EchoPad panel full screen, keeps the screen on and plays Echo's voice without a first tap. Everything runs on your PC and the app is just a window onto it, except the [Security](#security) tab, which must work with the PC off too.

**iPhone and iPad** use the browser, with an icon on the Home Screen: see [ios/README.md](../ios/README.md).

## Install

1. Download `EchoPad-x.y.z.apk` from the [Releases](../../../releases) page on the phone or tablet.
2. Open it. Android asks to allow installs from your browser or file manager the first time.
3. On the PC, show EchoPad's QR code (**Settings → Connect** on a panel, or `http://127.0.0.1:8765/pair`), scan it with the phone's **camera** and choose **EchoPad**. You can also type the address on the app's first screen.

Android 7.0 or newer. The phone and the PC must be on the same Wi-Fi, or both on [Tailscale](https://tailscale.com) with the **Anywhere** code. On mobile data that code opens EchoPad Control; the panel works only on your home Wi-Fi, and says so. If the PC is off or unreachable, the app shows "The PC isn't answering" and retries by itself every 15 seconds. If the PC got a new address (Wi-Fi instead of a cable, a router restart), the app finds it again on its own: it looks on your network for the EchoPad that accepts its code. This also works while the panel is already open: after 20 seconds without an answer the app searches, and moves only if it finds the PC somewhere else (so alarms still ring when the PC is off).

The app has a second icon, **EchoPad Control**: what is running on the PC, restarts, Echo's switches, typed commands and the panel, made for a phone held upright. It uses the PC EchoPad is connected to, or you can scan the **Control for phones** code.

When the app is the home screen of a device that is always on (an Echo Show), it also serves EchoPad Control itself, on port 8766 (`Hub.java`): the page opens even with the PC off and can turn it on with Wake-on-LAN. It keeps a copy of three pages and passes on only Control's own requests, with the same code as the PC; anything else is refused.

To connect to a different PC: **Settings → App → Forget this PC** (tap twice).

## Updates

EchoPad on the PC keeps the newest app (`EchoPad-x.y.z.apk` next to `echopad.py`, or in `~/.config/echopad/`) and offers it to every app that is older. **Settings → App → Updates** (the App section only shows inside the app):

- **Automatic** (default): on the Echo Show set in EchoPad's config with ADB (`echo_adb`, `echo_ip`), EchoPad installs it by itself in a few seconds. On other phones and tablets the app downloads it after a minute; the first time, allow EchoPad to install apps. From Android 12 on it then updates without asking (Android may still ask once, for the first update); older versions ask every time.
- **Ask first**: a message tells you a new version is ready; tap **Update now**.
- **Off**: only the **Update now** button.

## Home screen

On an Echo Show or a tablet that only runs EchoPad: **Settings → App → Home screen → On**, then choose EchoPad and "Always". The app then opens when the device starts and on the Home button. With ADB you can also do it from the PC:

```bash
adb shell pm enable io.github.czmblu.echopad/io.github.czmblu.echopad.Home
adb shell cmd package set-home-activity io.github.czmblu.echopad/io.github.czmblu.echopad.Home
```

## Security

The tab appears only where it makes sense: a device with a camera, Android 9 or newer, with EchoPad as its **home screen** (above). Nothing runs until you use it.

- **Start the alarm**: the first time you choose a password (4 to 10 digits). EchoPad locks at once, and after the time to leave the room the camera starts watching. Anything that moves is recorded on the device (about 2 MB every 8 seconds, up to 1.5 GB, then the oldest clips go).
- **Just lock it**: hold the centre for a moment, or Settings → Lock → Lock now. Same password, no alarm, and the camera stays off.
- **Unlock** with the password on the keypad, or from your phone. Unlocking with the password also turns the alarm off. After 5 wrong tries you have to wait, longer each time. After a restart, a crash or an update the lock comes back by itself.
- **From your phone**: tap **QR code** in the tab and scan it with the phone's camera (or open the address shown there, port 8780, and type the code, once). On an iPhone, [add it to the Home Screen](../ios/README.md). Live picture, clips, record by hand, alarm, lock and unlock, settings. If you forget the password, you can choose a new one here.
- **Alerts**: in the page's settings. Text only, through the free [ntfy](https://ntfy.sh) app, to a random topic name, always with the highest priority. Some providers block `ntfy.sh` in their DNS: the app then asks Cloudflare (`1.1.1.1`) for its address, so alerts still get through. **Send a test** tells you if one was sent.
- **Intercom**: **Listen** and **Talk** under the buttons, each one on its own, both off until you tap them, and both off again when you close or hide the page. Listen = you hear the room (an orange dot on the device). Talk = they hear you: the device plays a short chime first and shows a blue dot; if its volume is very low it is raised for the call and put back after. Audio goes straight between the phone and the device (16 kHz, nothing leaves your network).
  - Talking needs your phone's microphone, which browsers give only to secure (HTTPS) pages. The device serves one on **port 8781** with a certificate made by a small authority (CA) it creates itself, **valid only for private and Tailscale IP addresses, never for websites**. Set it up once: tap **Talk** and follow the steps (iPhone: download the profile, install it, then turn it on in Settings → General → About → Certificate Trust Settings; Android: install the certificate as a CA certificate). Check that the fingerprint matches. Listening works on the normal page too.
- **Away from home**: the page is plain HTTP, made for your home network. Don't open port 8780 on your router: use a VPN such as [Tailscale](https://tailscale.com) on both devices (the tab shows that address as "anywhere").

A red dot shows whenever the camera is on. What it can't do: nobody is warned if the device is unplugged or the Wi-Fi goes down, and someone with a computer and ADB access can get around the lock. It is a home helper, not a certified alarm.

The app asks for the camera, the microphone (only for the intercom: without it everything else still works) and for "display over other apps" (the lock covers everything). With ADB:

```bash
adb shell pm grant io.github.czmblu.echopad android.permission.CAMERA
adb shell pm grant io.github.czmblu.echopad android.permission.RECORD_AUDIO
adb shell appops set io.github.czmblu.echopad SYSTEM_ALERT_WINDOW allow
```

`tests/run.sh` checks the password and its waits on the PC; `tests/run.sh page` serves the phone page with a fake camera and a fake intercom (a 440 Hz tone; turn your volume down), plus the secure page on port 8782.

Notes:
- Scanning the QR code with the camera only offers EchoPad for the default port 8765. With another port, type the address.
- Back leaves the app: the panel has its own navigation.

## Build

No Android Studio or Gradle needed: `build.sh` uses the SDK tools directly.

```bash
# a JDK (17 or newer) and two packages from the Android SDK, e.g. in ~/android-sdk:
#   platforms/android-36   (platform-36_r02.zip)
#   build-tools/<version>  (build-tools_r36_linux.zip)
./build.sh            # -> EchoPad-<version>.apk (version in MainActivity.java)
```

The first build creates a signing key in `~/.config/echopad-android/` (`ECHOPAD_KEYSTORE` to use another one). **Back it up**: Android only installs an update over the old app if it is signed with the same key.
