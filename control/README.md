# EchoPad Control only

A small window for your Linux PC, without installing EchoPad.

- **With EchoPad on this PC** it is the usual EchoPad Control: what is running, whether Echo answers, a short log, connect a device, and the panel as a remote.
- **Without EchoPad** it says **"EchoPad not connected"** and offers **Try the virtual EchoPad**: the real panel, on this PC only, where nothing you press has any effect. Music, notifications and temperatures are made up, there is no Echo voice assistant, and the virtual EchoPad sends nothing to the internet. Closing the window stops it.

**Updates:** this package updates itself from EchoPad's GitHub releases (checked against their SHA-256 sums) and restarts. It asks GitHub once at start and every 12 hours; untick **Update automatically** in the window to stop it.

## Install

```bash
tar xzf echopad-control-0.1.0.tar.gz
cd echopad-control-0.1.0
./install.sh
```

Needs Python 3. EchoPad Control is a page served by EchoPad (or by the virtual EchoPad) and shown in a window of its own with WebKit (`python3-gi` and `gir1.2-webkit2-4.1`, preinstalled on Mint and Ubuntu); without them it opens in your browser.

Liked it? Install EchoPad (the `light` or `full` package) and open EchoPad Control again. Remove this package with `./uninstall.sh`.
