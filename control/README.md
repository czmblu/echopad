# EchoPad Control only

Try EchoPad on your Linux PC without installing it.

![The hub](https://raw.githubusercontent.com/czmblu/echopad/main/docs/img/hub.jpg)

- **Without EchoPad** on the PC, press **Try the virtual EchoPad**: the real panel, with made-up music, notifications and temperatures. Nothing you press has any effect, it sends nothing to the internet, and closing the window stops it. The Echo voice assistant isn't included.
- **With EchoPad** it is the usual [EchoPad Control](https://github.com/czmblu/echopad/blob/main/docs/control.md).

## Install

Download `echopad-control-X.Y.Z.tar.gz` from the [releases](https://github.com/czmblu/echopad/releases), then:

```bash
tar xzf echopad-control-*.tar.gz
cd echopad-control-*/
./install.sh
```

It needs Python 3. The window uses WebKit (`python3-gi` and `gir1.2-webkit2-4.1`, preinstalled on Mint and Ubuntu); without it, it opens in your browser.

**Updates:** it asks GitHub at start and every 12 hours, checks the download against its SHA-256 sums and restarts. Untick **Update automatically** in the window to stop it.

Liked it? [Install EchoPad](https://github.com/czmblu/echopad#install) and open EchoPad Control again. `./uninstall.sh` removes this package.
