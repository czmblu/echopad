# EchoPad on iPhone and iPad

[← Back to the README](../README.md)

**Use your browser.** Each page gets its own icon on the Home Screen and opens full screen, with nothing to install or renew.

![EchoPad Control and EchoPad Security on a phone](../docs/img/phones.jpg)

| Page | What it opens | Works when |
|---|---|---|
| **EchoPad** | the whole panel (hold the phone sideways) | the PC is on, at home |
| **EchoPad Control** | status, restarts, Echo's switches, the panel, turning the PC on and off | the PC is on, or you have an Echo Show with EchoPad as its home screen |
| **EchoPad Security** | the live picture, the clips and the alarm | the device with the camera is on |

## Add a page

1. **Show the QR code.** For EchoPad or Control: **EchoPad Control → Connect a device** on the PC, or **Settings → Connect** on a panel, then pick the page and **At home** or **Anywhere**. For Security: the **Security** tab of the device with the camera, then **QR code** (not while EchoPad is locked).
2. **Scan it** with the **Camera** app. If iOS asks, allow the **local network**.
3. **Share → Add to Home Screen**. If you see **Open as Web App**, leave it on.

It works with Safari, and from iOS 16.4 with Firefox, Chrome and others. Security may ask for its code once more the first time you open the icon.

**Away from home:** install [Tailscale](https://tailscale.com) on the PC and on the iPhone, with the same account, and make the icon from the **Anywhere** code: with Tailscale on, it works at home too. Elsewhere the panel shows a notice with a button for Control. For Security, put Tailscale on the device with the camera: its QR code then opens the address that works everywhere.

**Alerts** from Security arrive with the free **ntfy** app, also when the page is closed: turn them on in the page, under **Settings → Alerts on your phone**.

### It doesn't open

- In **Settings → Privacy & Security → Local Network** your browser must be on.
- The iPhone must be on the same Wi‑Fi, or the VPN on.
- If you connected an Echo Show later, Control moved there: make its icon again.

## The apps (.ipa, not recommended)

There are two apps to sideload, EchoPad (it keeps the screen on) and EchoPad Security. With a free Apple ID **they stop working every 7 days** until you sign them again, and you can have at most **3 sideloaded apps**, SideStore included. They need iOS 15 or newer, and they aren't on the App Store.

1. Download the `.ipa` files from the [releases](https://github.com/czmblu/echopad/releases).
2. Install [Sideloadly](https://sideloadly.io) on Windows or Mac, connect the iPhone with a cable, drag the `.ipa` in, type your Apple ID and press **Start**.
3. On the iPhone: **Settings → General → VPN & Device Management**, tap your Apple ID, then **Trust**. If it asks for Developer Mode, it's in **Settings → Privacy & Security**.
4. Open the app, tap **Scan the QR code**, scan the same codes as above and allow the **local network**.

To renew or update, install the `.ipa` again over the old one, with the same Apple ID and without deleting the app. [SideStore](https://docs.sidestore.io) renews them from the iPhone itself, after a first time with a computer. To change PC: **Settings → Connect → Connect to another PC**.

| Message | What to do |
|---|---|
| "Unable to verify", or the app closes at once | the 7 days are over, or the Apple ID isn't trusted: install it again, or repeat step 3 |
| "Isn't answering" | check **Local Network**, the Wi‑Fi, or the VPN when you're away |
| "The code isn't valid any more" | scan the QR code again |

## Privacy

The pages and the apps talk only to your EchoPad, at the address you gave them. The traffic is plain HTTP: it stays on your network, or inside your VPN. Never open EchoPad's ports to the internet.

## Build them yourself

On a Mac with Xcode, `ios/build.sh` makes the two unsigned `.ipa` files in `ios/build/`. The source is in [`Sources/`](https://github.com/czmblu/echopad/tree/main/ios/Sources), one code for both apps. Without a Mac, run **Actions → iPhone apps** on your fork and download the `ipa` artifact. `ios/build.sh simulator && ios/try.sh` opens both in the simulator and saves screenshots.
