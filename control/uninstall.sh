#!/bin/bash
# Removes EchoPad Control (the "Control only" package). EchoPad itself, if installed, stays.
# only python3 running these files (not, say, a terminal whose command line mentions the folder)
for pid in $(pgrep -f "^[^ ]*python3 [^ ]*[.]local/share/echopad-control/echopad-(control|demo)[.]py"); do kill "$pid"; done
if grep -qs "share/echopad-control/" "$HOME/.local/share/applications/echopad-control.desktop"; then
    rm -f "$HOME/.local/share/applications/echopad-control.desktop"
fi
rm -rf "$HOME/.local/share/echopad-control"
echo "EchoPad Control removed."
