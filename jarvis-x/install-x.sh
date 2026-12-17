#!/usr/bin/env bash
# Jarvis-X installer for Kali Linux — voice + tools + models, one command.
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="${HOME}/.local/share/jarvis-x"
BIN="${HOME}/.local/bin"

command -v python3 >/dev/null 2>&1 || { echo "ERROR: python3 required"; exit 1; }

echo "[1/5] system packages"
sudo apt-get update -qq
sudo apt-get install -y -qq espeak-ng alsa-utils python3-pip unzip curl git >/dev/null

echo "[2/5] offline speech recognition (vosk)"
pip3 install --break-system-packages -q vosk 2>/dev/null || pip3 install -q vosk

echo "[3/5] voice model (Greek, 41 MB)"
mkdir -p "$APP_DIR"
if [ -d "$APP_DIR/vosk-model" ]; then
    echo "      already present"
else
    TMP="$(mktemp -d)"
    curl -fsSL "https://alphacephei.com/vosk/models/vosk-model-el-gr-0.7.zip" -o "$TMP/model.zip"
    unzip -q "$TMP/model.zip" -d "$TMP"
    mv "$(find "$TMP" -mindepth 1 -maxdepth 1 -type d | head -1)" "$APP_DIR/vosk-model"
    rm -rf "$TMP"
fi

echo "[4/5] app files"
cp "$SRC/x.py" "$APP_DIR/x.py"
rm -rf "$APP_DIR/plugins"
cp -r "$SRC/plugins" "$APP_DIR/" 2>/dev/null || true
cat > "$BIN/jarvis-x" <<LAUNCHER
#!/usr/bin/env bash
exec python3 "$APP_DIR/x.py" "\$@"
LAUNCHER
chmod +x "$BIN/jarvis-x"
python3 -m py_compile "$APP_DIR/x.py" "$APP_DIR"/plugins/*.py 2>/dev/null || true

case ":$PATH:" in
    *":$BIN:"*) ;;
    *) echo "export PATH=\"\$HOME/.local/bin:\$PATH\"" >> "$HOME/.bashrc" ;;
esac

echo "[5/5] models via Ollama"
if command -v ollama >/dev/null 2>&1; then
    echo "      ollama found — Jarvis-X uses exactly these two:"
    echo "        ollama pull orcarouter/Qwen3.8-27B-Uncensored:latest   (chat/voice brain)"
    echo "        ollama pull qwen3-coder:latest                          (code/hacking brain)"
else
    echo "      ollama NOT installed — run: curl -fsSL https://ollama.com/install.sh | sh"
fi

echo
echo "Jarvis-X installed. Commands:"
echo "  jarvis-x doctor    health check"
echo "  jarvis-x chat      text mode with tools"
echo "  jarvis-x voice     TALK to it (mic + speakers)"
