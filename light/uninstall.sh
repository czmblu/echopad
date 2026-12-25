#!/bin/bash
# Removes EchoPad. Your settings stay in ~/.config/echopad unless you pass --purge.
for pid in $(pgrep -f "^[^ ]*python3 [^ ]*[.]local/share/echopad/echopad(-control)?[.]py"); do kill "$pid"; done
rm -f "$HOME/.config/autostart/echopad.desktop" "$HOME/.local/share/applications/echopad-control.desktop" \
      "$HOME/.config/autostart/echopad-control.desktop"
# the Echo desktop: its hidden screen, and the button on the windows (a Cinnamon extension)
for pid in $(pgrep -f "^[^ ]*python3 -c .*[.]local/share/echopad'.*echodesk[.]host_main"); do kill "$pid"; done
EXT="echo-desk@echopad"
if command -v gsettings >/dev/null && cur="$(gsettings get org.cinnamon enabled-extensions 2>/dev/null)" && [[ "$cur" == *"$EXT"* ]]; then
    new="$(python3 -c "import re, sys; print([i for i in re.findall(r\"'([^']*)'\", sys.argv[1]) if i != sys.argv[2]])" "$cur" "$EXT")"
    gsettings set org.cinnamon enabled-extensions "$new"
    sleep 1                                        # Cinnamon puts the mouse and the window snapping back as they were
fi
rm -rf "$HOME/.local/share/cinnamon/extensions/$EXT"
rm -rf "$HOME/.local/share/echopad"
[ "$1" = "--purge" ] && rm -rf "$HOME/.config/echopad" "$HOME/.cache/echopad"
echo "EchoPad removed."
if [ -f /etc/X11/xorg.conf.d/20-echopad-monitor.conf ]; then
    echo "The second monitor's setup is still there. To remove it: sudo rm /etc/X11/xorg.conf.d/20-echopad-monitor.conf, then log out and in."
fi
