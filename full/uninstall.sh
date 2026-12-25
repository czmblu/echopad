#!/bin/bash
# Removes Echo (the voice assistant). EchoPad stays: remove it with ../light/uninstall.sh.
#   --purge  also deletes your Echo settings, timers, calendar and voice choice
DEST="$HOME/echo-voice"
systemctl --user disable --now echo-voice 2>/dev/null
rm -f "$HOME/.config/systemd/user/echo-voice.service"
systemctl --user daemon-reload
rm -rf "$DEST/venv" "$DEST/NarwalIntegration" "$DEST/models" "$DEST/voices" "$DEST/__pycache__"
rm -f "$DEST/"echo_*.py
if [ "$1" = "--purge" ]; then
    rm -rf "$DEST" "$HOME/.config/echo-voice" "$HOME/.cache/echo-voice"
    echo "Echo removed, with its settings."
else
    rmdir "$DEST" 2>/dev/null
    echo "Echo removed. Your settings are still in $DEST and ~/.config/echo-voice (use --purge to delete them)."
fi
echo "Whisper models stay in ~/.cache/huggingface (delete that folder too if nothing else uses it)."
