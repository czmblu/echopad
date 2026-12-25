#!/bin/bash
# EchoPad + Echo (full package) installer. Everything goes in your home folder, no root needed.
#   1. EchoPad (the light package)
#   2. Echo, the voice assistant, in ~/echo-voice with its own Python environment
#   3. speech models: openWakeWord base models and a Piper voice (Whisper downloads itself on first start)
#   4. a systemd user service, so Echo starts with your session
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/echo-voice"
VOICE="en_GB-northern_english_male-medium"
VOICE_URL="https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_GB/northern_english_male/medium"

for t in python3 parec pactl; do
    command -v "$t" >/dev/null 2>&1 || { echo "Missing: $t  (sudo apt install python3 pulseaudio-utils)"; exit 1; }
done
python3 -c "import venv, ensurepip" 2>/dev/null || { echo "Missing: python3-venv  (sudo apt install python3-venv)"; exit 1; }

echo "== EchoPad"
bash "$SRC/../light/install.sh"

echo "== Echo in $DEST"
mkdir -p "$DEST/models" "$DEST/voices"
cp "$SRC/echo-voice/"*.py "$DEST/"
cp "$SRC/echo-voice/models/hey_echo.onnx" "$DEST/models/"
cp "$SRC/requirements.txt" "$DEST/"      # EchoPad's updater compares it to know if Echo needs new libraries
rm -rf "$DEST/NarwalIntegration" && cp -r "$SRC/echo-voice/NarwalIntegration" "$DEST/"

echo "== Python environment (a few minutes, about 1 GB, more with an NVIDIA GPU)"
[ -x "$DEST/venv/bin/python" ] || python3 -m venv "$DEST/venv"
PIP="$DEST/venv/bin/pip"
"$PIP" install -q --upgrade pip
"$PIP" install -q -r "$SRC/requirements.txt"
"$PIP" install -q --no-deps "openwakeword==0.6.0"
if command -v nvidia-smi >/dev/null 2>&1; then
    echo "   NVIDIA GPU found: adding the CUDA libraries for Whisper"
    "$PIP" install -q nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"
fi

echo "== Models (wake word base models and the Piper voice, about 65 MB)"
# download with curl, wget or Python (Ubuntu has no curl by default); an HTTP error is a failure, not a file
dl() {
    if command -v curl >/dev/null 2>&1; then curl -fsSL --retry 3 -o "$1" "$2"
    elif command -v wget >/dev/null 2>&1; then wget -q -O "$1" "$2"
    else "$DEST/venv/bin/python" -c "import sys, urllib.request; urllib.request.urlretrieve(sys.argv[2], sys.argv[1])" "$1" "$2"
    fi
}
# openWakeWord's own downloader saves GitHub's error pages as if they were models (GitHub sometimes answers
# 500), and then Echo can't start. So: only the three files Echo uses, each checked against its SHA-256.
OWW="$("$DEST/venv/bin/python" -c 'import os, openwakeword; print(os.path.join(os.path.dirname(openwakeword.__file__), "resources", "models"))')"
OWW_URL="https://github.com/dscripka/openWakeWord/releases/download/v0.5.1"
mkdir -p "$OWW"
while read -r name sum; do
    for try in 1 2 3 4 5; do
        echo "$sum  $OWW/$name" | sha256sum -c --quiet >/dev/null 2>&1 && break
        rm -f "$OWW/$name"; dl "$OWW/$name" "$OWW_URL/$name" || sleep 3
    done
    echo "$sum  $OWW/$name" | sha256sum -c --quiet >/dev/null 2>&1 \
        || { echo "Couldn't download $name (GitHub didn't answer properly): run ./install.sh again in a few minutes."; exit 1; }
done <<EOD
melspectrogram.onnx ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f
embedding_model.onnx 70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f
hey_jarvis_v0.1.onnx 94a13cfe60075b132f6a472e7e462e8123ee70861bc3fb58434a73712ee0d2cb
EOD
for ext in onnx onnx.json; do
    [ -s "$DEST/voices/$VOICE.$ext" ] || dl "$DEST/voices/$VOICE.$ext" "$VOICE_URL/$VOICE.$ext?download=true"
done

echo "== Service"
mkdir -p "$HOME/.config/systemd/user"
cat > "$HOME/.config/systemd/user/echo-voice.service" <<EOD
[Unit]
Description=Echo voice assistant
After=pipewire.service pipewire-pulse.service

[Service]
WorkingDirectory=%h/echo-voice
ExecStart=%h/echo-voice/venv/bin/python -u %h/echo-voice/echo_voice.py
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
EOD
systemctl --user daemon-reload
systemctl --user enable --now echo-voice
# EchoPad guarda se Echo c'e' solo quando parte: lo riavvio
pkill -f "[.]local/share/echopad/echopad.py" 2>/dev/null && sleep 1
nohup python3 "$HOME/.local/share/echopad/echopad.py" >/dev/null 2>&1 &

cat <<EOT

Done. Say "Hey Echo" (the first start downloads Whisper, about 1.5 GB, so give it a few minutes).
Echo starts in private mode: it speaks only in your headphones, and without them it answers on the screen. To hear it
from the panel, tap Private in the Echo tab ("start_private": false in its settings keeps it off).
  Log:      journalctl --user -u echo-voice -f
  Settings: ~/.config/echo-voice/config.json  (microphone, robot vacuum...)
  Weather:  set your city in EchoPad, Settings -> Weather
  Restart:  systemctl --user restart echo-voice
EOT
