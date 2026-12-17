#!/usr/bin/env bash
# Jarvis-Kali Voice installer — microphone in, spoken answers out.
# Usage:  bash install-voice.sh [el|en]     (el = Greek, default)
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="${HOME}/.local/share/jarvis-kali"
BIN="${HOME}/.local/bin"
LANG_CODE="${1:-el}"

command -v sudo >/dev/null 2>&1 || { echo "ERROR: sudo required"; exit 1; }

echo "[1/5] system packages (espeak-ng TTS, arecord mic, pip)"
sudo apt-get update -qq
sudo apt-get install -y -qq espeak-ng alsa-utils python3-pip unzip curl >/dev/null

echo "[2/5] offline speech recognition (vosk)"
pip3 install --break-system-packages -q vosk 2>/dev/null || pip3 install -q vosk

echo "[3/5] voice model"
mkdir -p "$APP_DIR"
if [ -d "$APP_DIR/vosk-model" ]; then
    echo "      voice model already present"
else
    case "$LANG_CODE" in
        el) URL="https://alphacephei.com/vosk/models/vosk-model-el-gr-0.7.zip" ;;
        en) URL="https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip" ;;
        *)  echo "unknown language '$LANG_CODE' (use el or en)"; exit 1 ;;
    esac
    TMP="$(mktemp -d)"
    curl -fsSL "$URL" -o "$TMP/model.zip"
    unzip -q "$TMP/model.zip" -d "$TMP"
    MODEL_FOLDER="$(find "$TMP" -mindepth 1 -maxdepth 1 -type d | head -1)"
    mv "$MODEL_FOLDER" "$APP_DIR/vosk-model"
    rm -rf "$TMP"
    echo "      model installed to $APP_DIR/vosk-model"
fi

echo "[4/5] app files"
cp "$SRC/voice.py" "$APP_DIR/voice.py"
cat > "$BIN/jarvis-voice" <<LAUNCHER
#!/usr/bin/env bash
exec python3 "$APP_DIR/voice.py" "$LANG_CODE" "\$@"
LAUNCHER
chmod +x "$BIN/jarvis-voice"

python3 -m py_compile "$APP_DIR/voice.py"

case ":$PATH:" in
    *":$BIN:"*) ;;
    *) echo "export PATH=\"\$HOME/.local/bin:\$PATH\"" >> "$HOME/.bashrc" ;;
esac

echo "[5/5] microphone check"
if arecord -l 2>/dev/null | grep -q "card"; then
    echo "      microphone detected:"
    arecord -l 2>/dev/null | grep card | head -3 | sed 's/^/        /'
else
    echo "      WARNING: no microphone found (arecord -l is empty)."
    echo "      Bare metal: plug one in. VM: enable host mic passthrough first."
fi

echo
echo "Voice installed. Run:"
echo "  jarvis-voice"
echo "Talk when you see LISTENING. Say 'τελος' to exit."
