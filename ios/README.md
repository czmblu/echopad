# EchoPad on iPhone and iPad

**Use your browser: it's the recommended way.** EchoPad and EchoPad Security get their own icon on the Home Screen and open full screen, with nothing to install and nothing to renew. There are also two apps (`.ipa`) to sideload, but they are **not recommended**: with a free Apple ID they stop working every 7 days.

| | [The browser](#the-browser-recommended) (recommended) | [The apps](#the-apps-ipa-not-recommended) (not recommended) |
| --- | --- | --- |
| Install | nothing | sideload an `.ipa` from a computer |
| Keeps working | always | must be renewed every 7 days with a free Apple ID |
| Takes one of the 3 places for sideloaded apps | no | yes, each one |
| Connect | scan a QR code, then add to the Home Screen | scan a QR code once |
| Screen always on | no | yes (EchoPad) |
| EchoPad Security at home and away | one icon with the VPN's address works in both, with the VPN on | finds the right address by itself |

| Page | What it opens | Needs |
| --- | --- | --- |
| **EchoPad** | the whole panel, to control your PC | the PC on |
| **EchoPad Control** (browser only) | what is running, restarts, Echo's switches, typed commands, the panel, and turning the PC on and off | the PC on, or an Echo Show with EchoPad as its home screen (then the PC can be off) |
| **EchoPad Security** | the live picture, the clips and the alarm of the device with the camera | that device on (the PC can be off) |

## The browser (recommended)

Any browser that can add a page to the Home Screen works: Safari, and on iOS 16.4 or newer Firefox, Chrome and others too.

1. Show the QR code:
   - **EchoPad** or **EchoPad Control**: on the PC open **EchoPad Control → Connect a device**, or **Settings → Connect** on another panel, and pick **EchoPad** or **Control for phones**, then **At home** or **Anywhere**;
   - **EchoPad Security**: on the device with the camera open the **Security** tab and tap **QR code** (not while EchoPad is locked).
2. Scan it with the iPhone's **Camera** app. The link opens in your default browser. If iOS asks, allow the browser to use the **local network**.
3. Open the browser's **Share** menu and choose **Add to Home Screen**. If you see **Open as Web App**, leave it on.

From then on you open it from its icon, without typing anything. The icon has its own login, so EchoPad Security may ask for the code once more the first time (it's in the Security tab); after that it remembers it for a year. The code never changes, unless you reinstall EchoPad on the device or clear its data.

- **EchoPad Control away from home**, also on mobile data: install [Tailscale](https://tailscale.com) on the PC and on the iPhone, with the same account, and use the **Anywhere** code. That icon works at home too, as long as Tailscale is on. **EchoPad**, the panel, works only on your home Wi-Fi: its **Anywhere** icon opens the panel at home, and a notice with a button for Control everywhere else. If you already had an icon made at home, replace it with the new one. The same goes if you connect an Echo Show later: Control then lives there, so it opens with the PC off too, and its address changes.
- **EchoPad Security at home and away:** if the device with the camera is on a VPN such as Tailscale, the QR code of EchoPad Security opens the VPN's address. It works in both places, as long as the VPN is on.
- **EchoPad's panel** is made for a wide screen: with the phone upright it turns by itself, so just hold the phone sideways. You don't need to unlock the screen rotation.
- **It doesn't open:** check **Settings → Privacy & Security → Local Network** (your browser must be on), and that the iPhone is on the same Wi‑Fi, or the VPN is on.

**Alerts** arrive with the free **ntfy** app, also when the page is closed: turn them on in EchoPad Security, under **Settings → Alerts on your phone**.

## The apps (.ipa, not recommended)

They need iOS 15 or newer. Download `EchoPad-X.Y.Z.ipa` and `EchoPad-Security-X.Y.Z.ipa` from the [Releases](https://github.com/czmblu/echopad/releases). They aren't on the App Store and they aren't signed: the tool that installs them signs them with your own Apple ID.

**Before you start**, with a free Apple ID:

- an app works for **7 days**, then it has to be signed again (your settings stay);
- at most **3 sideloaded apps** at a time on the device. EchoPad and EchoPad Security are two of them, and SideStore is one too. If you have no room, use the browser.

### With Sideloadly (Windows or Mac)

1. Install [Sideloadly](https://sideloadly.io) on the computer and connect the iPhone with a cable. Tap **Trust** on the iPhone if it asks.
2. Drag the `.ipa` into Sideloadly, type your Apple ID and press **Start**.
3. On the iPhone, open **Settings → General → VPN & Device Management**, tap your Apple ID and then **Trust**.
4. If the iPhone asks for Developer Mode, turn it on in **Settings → Privacy & Security → Developer Mode** and restart.
5. Do the same with the second `.ipa`.

To renew an app, or to update it, install the `.ipa` again over the old one with the same Apple ID. Don't delete the app first, or you'll have to connect it again.

### With SideStore (renews on the iPhone)

[SideStore](https://docs.sidestore.io) needs a computer only the first time, then it renews the apps from the iPhone itself. Follow its guide, then in SideStore open **My Apps**, tap **+** and choose the `.ipa`.

### Connect EchoPad

1. On the PC, open **EchoPad Control** and connect a device, or open **Settings → Connect** on another panel: a QR code appears.
2. Open EchoPad on the iPhone, tap **Scan the QR code** and scan it.
3. Allow the **local network** when iOS asks, otherwise the app can't reach the PC.

The panel is made for a wide screen, so the app stays in landscape.

To change PC: **Settings → Connect → Connect to another PC**.

### Connect EchoPad Security

1. On the device with the camera, open EchoPad's **Security** tab and tap **QR code** (not while EchoPad is locked).
2. Open EchoPad Security on the iPhone, tap **Scan the QR code** and scan it.
3. Allow the **local network** when iOS asks.

The QR code holds every address of the device. If the device and the iPhone are on the same VPN (such as Tailscale), the app uses the home address at home and the VPN's one outside. You can also type the address and the code by hand.

**Alerts** arrive with ntfy here too: Apple doesn't allow push notifications in apps signed with a free Apple ID.

### If something doesn't work

- **"Unable to verify" or the app closes at once:** the 7 days are over, or the Apple ID isn't trusted yet. Install the `.ipa` again, or repeat step 3 of Sideloadly.
- **"Isn't answering":** check **Settings → Privacy & Security → Local Network** (the app must be on), that the iPhone is on the same Wi‑Fi, or that the VPN is on when you're away.
- **"The code isn't valid any more":** scan the QR code again.

## Privacy

The apps talk only to your EchoPad, at the address you gave them, and keep that address and its code on the phone. No accounts, no analytics, no other servers. The traffic is plain HTTP: it stays on your own network, or inside your VPN when you're away. Never open EchoPad's ports to the internet.

## Build them yourself

On a Mac with Xcode:

```bash
ios/build.sh
```

It makes the two unsigned `.ipa` files in `ios/build/`. There is no Xcode project: the source is in [`Sources/`](Sources), one code for both apps. Without a Mac, run **Actions → iPhone apps** on your fork and download the `ipa` artifact. `ios/build.sh simulator && ios/try.sh` opens both in the simulator and saves screenshots.
