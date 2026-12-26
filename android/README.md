# EchoPad for Android

[← Back to the README](../README.md)

A tiny app (about 430 KB) that shows the panel full screen, keeps the screen on and plays Echo's voice without a first tap. It can also turn the device into a [camera with an alarm](#security). For iPhone and iPad see [this guide](../ios/README.md).

## Install

1. On the phone or tablet, download `EchoPad-x.y.z.apk` from the [releases](../../../releases) and open it. Android asks once to allow installs from your browser or file manager.
2. On the PC, show the QR code: **Settings → Connect** on a panel, or `http://127.0.0.1:8765/pair`.
3. Scan it with the **camera** and choose **EchoPad**, or type the address in the app. With a port other than 8765 you have to type it.

It needs Android 7.0 or newer, on the same Wi‑Fi as the PC.

- **EchoPad Control** is the app's second icon: status, restarts, Echo's switches and the panel, for a phone held upright. It works [away from home](../docs/control.md#away-from-home) too.
- **If the PC is off** the app says so and tries again every 15 seconds. If the PC changed address, the app finds it again by itself.
- **Another PC:** **Settings → App → Forget this PC** (tap twice).
- **Back** leaves the app: the panel has its own navigation.

## Updates

EchoPad on the PC keeps the newest app and offers it to the older ones. In **Settings → App → Updates**:

| | |
|---|---|
| **Automatic** (default) | downloaded and installed by itself. The first time, allow EchoPad to install apps; before Android 12 it asks every time. On an [Echo Show with ADB](../docs/echo-show.md#with-adb) the PC does it all |
| **Ask first** | a message tells you when it's ready |
| **Off** | only the **Update now** button |

If you installed EchoPad from the repository, put the `.apk` in `~/.config/echopad/` on the PC; the release's `tar.gz` and `zip` already include it.

## Home screen

For an Echo Show or a tablet that only runs EchoPad: **Settings → App → Home screen → On**, then choose EchoPad and "Always". It opens when the device starts and on the Home button, and it unlocks two more things: [Security](#security), and [Control with the PC off](../docs/control.md#with-the-pc-off).

With ADB, from the PC:

```bash
adb shell pm enable io.github.czmblu.echopad/io.github.czmblu.echopad.Home
adb shell cmd package set-home-activity io.github.czmblu.echopad/io.github.czmblu.echopad.Home
```

## Security

![On the right, the Security page on a phone, with the camera and the alarm on](../docs/img/phones.jpg)

A camera that watches the room, all inside the device, so it works with the PC off. The tab appears on a device with a camera, Android 9 or newer, and EchoPad as its **home screen**. Nothing runs until you use it, and a red dot shows whenever the camera is on.

**Start the alarm.** The first time you choose a password (4 to 10 digits). EchoPad locks, and after the time to leave the room the camera starts watching. What moves is recorded on the device, up to 1.5 GB, then the oldest clips go.

**Just lock it.** Hold the centre, or **Settings → Lock → Lock now**: same password, no alarm, camera off.

**Unlock** with the password, which turns the alarm off too, or from your phone, where **Stop the alarm** is a separate button. After 5 wrong tries you wait, longer each time, and after a restart the lock comes back by itself.

### From your phone

Tap **QR code** in the tab and scan it (or open the address shown there, port 8780, and type the code once). You get the live picture, the clips, the alarm, the lock and the settings; if you forget the password, you choose a new one here. On an iPhone, [add it to the Home Screen](../ios/README.md).

- **Alerts:** text only, through the free [ntfy](https://ntfy.sh) app, off until you turn them on. **Send a test** tells you if one was sent.
- **Listen** and **Talk** work like a doorbell camera. Each one is on its own, off until you tap it, and off again when you close the page. Before they hear you the device plays a chime. The audio stays on your network.
- **Talk needs a one-time setup**, because browsers give the microphone only to secure pages. Tap **Talk** and follow the steps: you install a certificate made by the device itself (page on port 8781), **valid only for private and Tailscale addresses, never for websites**. Check that the fingerprint matches.
- **Away from home:** use a VPN such as [Tailscale](https://tailscale.com) on both devices; the tab shows that address as "anywhere". The page is plain HTTP: never open port 8780 on your router.

> **What it can't do.** Nobody is warned if the device is unplugged or the Wi‑Fi goes down, and someone with a computer and ADB access can get around the lock. It is a home helper, not a certified alarm.

### Permissions

The app asks for the camera, the microphone (only for the intercom) and "display over other apps" (the lock covers everything). With ADB:

```bash
adb shell pm grant io.github.czmblu.echopad android.permission.CAMERA
adb shell pm grant io.github.czmblu.echopad android.permission.RECORD_AUDIO
adb shell appops set io.github.czmblu.echopad SYSTEM_ALERT_WINDOW allow
```

## Build

No Android Studio or Gradle: `build.sh` uses the SDK tools directly.

```bash
# a JDK (17 or newer) and two packages from the Android SDK, e.g. in ~/android-sdk:
#   platforms/android-36   (platform-36_r02.zip)
#   build-tools/<version>  (build-tools_r36_linux.zip)
./build.sh            # -> EchoPad-<version>.apk (version in MainActivity.java)
```

The first build creates a signing key in `~/.config/echopad-android/` (`ECHOPAD_KEYSTORE` to use another one). **Back it up**: Android only installs an update signed with the same key.

`tests/run.sh` checks the password and its waits on the PC; `tests/run.sh page` also serves the phone page with a fake camera and a fake intercom (a 440 Hz tone: turn your volume down).
