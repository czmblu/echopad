#!/bin/bash
# EchoPad (light package) installer: everything goes in your home folder, no root needed.
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/.local/share/echopad"
echo "Installing EchoPad in $DEST"
mkdir -p "$DEST" "$HOME/.config/autostart" "$HOME/.local/share/applications"
cp "$SRC/echopad.py" "$SRC/echopad-control.py" "$SRC/echopad.svg" "$SRC/"echopad-*.png "$DEST/"
rm -rf "$DEST/echopadlib" && cp -r "$SRC/echopadlib" "$DEST/"      # the code (echopad.py only starts it)
find "$DEST/echopadlib" -name __pycache__ -type d -prune -exec rm -rf {} +
# the Android app, if the download includes it: EchoPad hands it to the app for automatic updates
for apk in "$SRC/"EchoPad-*.apk; do [ -f "$apk" ] && rm -f "$DEST/"EchoPad-*.apk && cp "$apk" "$DEST/"; done
chmod +x "$DEST/echopad-control.py"
# older versions had a separate panel window: EchoPad Control's Panel page replaces it
rm -rf "$DEST/echopad-pc.sh" "$HOME/.local/share/applications/echopad.desktop" "$HOME/.config/echopad/chromium"
# the "EchoPad Control only" package, if you tried it first: this EchoPad comes with its own Control
rm -rf "$HOME/.local/share/echopad-control"

# server: starts with your desktop session (it needs your display and audio)
cat > "$HOME/.config/autostart/echopad.desktop" <<EOD
[Desktop Entry]
Type=Application
Name=EchoPad server
Exec=python3 $DEST/echopad.py
Icon=$DEST/echopad.svg
X-GNOME-Autostart-enabled=true
NoDisplay=true
EOD
# EchoPad Control: what is running, if Echo answers, a short log, connect a device (menu entry)
cat > "$HOME/.local/share/applications/echopad-control.desktop" <<EOD
[Desktop Entry]
Type=Application
Name=EchoPad Control
Comment=What EchoPad and Echo are doing, connect a device
Exec=$DEST/echopad-control.py
Icon=$DEST/echopad.svg
Categories=Utility;
StartupWMClass=echopad-control
EOD
# ...and in the background at login: desktop alerts if EchoPad stops, Echo stops answering or a device drops
cat > "$HOME/.config/autostart/echopad-control.desktop" <<EOD
[Desktop Entry]
Type=Application
Name=EchoPad Control (background)
Comment=Desktop alerts when EchoPad or Echo stop
Exec=$DEST/echopad-control.py --background
Icon=$DEST/echopad.svg
X-GNOME-Autostart-enabled=true
NoDisplay=true
EOD

# what is missing (EchoPad still starts without the optional ones)
need=""; opt=""
for t in playerctl:playerctl wmctrl:wmctrl xdotool:xdotool pactl:pulseaudio-utils; do
    command -v "${t%%:*}" >/dev/null 2>&1 || need="$need ${t#*:}"
done
python3 -c "import qrcode" 2>/dev/null || opt="$opt python3-qrcode"
python3 -c "import websockets" 2>/dev/null || opt="$opt python3-websockets"
command -v ffmpeg >/dev/null 2>&1 || opt="$opt ffmpeg"
[ -n "$need" ] && echo "Needed:   sudo apt install$need"
[ -n "$opt" ] && echo "Optional: sudo apt install$opt   (QR code, OBS control, recording previews)"

# start it now: the first time it opens the QR code page in your browser
if ! pgrep -f "[e]chopad.py" >/dev/null; then
    nohup python3 "$DEST/echopad.py" >/dev/null 2>&1 &
fi
echo "Done. Scan the QR code with your tablet, or open http://127.0.0.1:8765/pair on this PC."
