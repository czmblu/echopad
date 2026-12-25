#!/bin/bash
# EchoPad Control only: a small window for your PC. With EchoPad on this PC it shows what is running and
# connects devices; without it, it says "EchoPad not connected" and lets you try a virtual EchoPad, where
# nothing you press has any effect. Everything goes in your home folder, no root needed.
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/.local/share/echopad-control"
# from the download (files next to this script) or from a copy of the repository (../light)
if [ -f "$SRC/echopad-control.py" ]; then
    CTL="$SRC/echopad-control.py"; DEMO="$SRC/echopad-demo.py"; SVG="$SRC/echopad.svg"; LIB="$SRC/echopadlib"
else
    CTL="$SRC/../light/echopad-control.py"; DEMO="$SRC/../light/echopad.py"; SVG="$SRC/../light/echopad.svg"
    LIB="$SRC/../light/echopadlib"
fi
echo "Installing EchoPad Control in $DEST"
mkdir -p "$DEST" "$HOME/.local/share/applications"
cp "$CTL" "$DEST/echopad-control.py"
cp "$DEMO" "$DEST/echopad-demo.py"          # the engine of the virtual EchoPad (started only in demo mode)
rm -rf "$DEST/echopadlib" && cp -r "$LIB" "$DEST/"
find "$DEST/echopadlib" -name __pycache__ -type d -prune -exec rm -rf {} +
cp "$SVG" "$DEST/echopad.svg"
chmod +x "$DEST/echopad-control.py"
if [ -f "$HOME/.local/share/echopad/echopad-control.py" ]; then
    echo "EchoPad is already installed, with its own EchoPad Control: the menu entry keeps using that one."
else
    cat > "$HOME/.local/share/applications/echopad-control.desktop" <<EOD
[Desktop Entry]
Type=Application
Name=EchoPad Control
Comment=EchoPad on this PC, or a virtual EchoPad to try
Exec=$DEST/echopad-control.py
Icon=$DEST/echopad.svg
Categories=Utility;
StartupWMClass=echopad-control
EOD
fi
python3 -c "import gi; gi.require_version('WebKit2', '4.1')" 2>/dev/null \
    || echo "Optional: sudo apt install python3-gi gir1.2-webkit2-4.1   (its own window; without it, it opens in your browser)"
echo "Done. Open \"EchoPad Control\" from the menu, or run: $DEST/echopad-control.py"
