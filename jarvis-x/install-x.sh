#!/usr/bin/env bash
# Jarvis-X installer for Kali Linux — voice + tools + models, one command.
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="${HOME}/.local/share/jarvis-x"
BIN="${HOME}/.local/bin"

if git -C "$SRC" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    if [ -n "$(git -C "$SRC" status --porcelain -- jarvis-x 2>/dev/null)" ]; then
        echo "[0/5] local changes in app files — restoring official version"
        git -C "$SRC" checkout -- jarvis-x 2>/dev/null || true
    fi
    if git -C "$SRC" pull --ff-only -q 2>/dev/null; then
        echo "[0/5] updated from GitHub"
    else
        echo "[0/5] update skipped (offline?) — continuing with current files"
    fi
fi

if [ "${1:-}" = "whisper" ]; then
    echo "[whisper] installing faster-whisper (better accuracy, slightly slower)"
    pip3 install --break-system-packages -q faster-whisper 2>/dev/null || pip3 install -q faster-whisper
    CFG="${HOME}/.config/jarvis-x/config.json"
    mkdir -p "$(dirname "$CFG")"
    python3 - "$CFG" <<'PYCFG'
import json, sys
from pathlib import Path
cfg_file = Path(sys.argv[1])
cfg = json.loads(cfg_file.read_text()) if cfg_file.exists() else {}
cfg["stt_engine"] = "whisper"
cfg["stt_whisper_model"] = "small"
cfg_file.write_text(json.dumps(cfg, indent=2))
print("  stt_engine set to whisper in", cfg_file)
PYCFG
    echo "[whisper] done. Run: jarvis-x voice"
    exit 0
fi

command -v python3 >/dev/null 2>&1 || { echo "ERROR: python3 required"; exit 1; }

echo "[1/5] system packages"
sudo apt-get update -qq
sudo apt-get install -y -qq espeak-ng alsa-utils python3-pip python3-tk pulseaudio pavucontrol unzip curl git >/dev/null
pulseaudio --start 2>/dev/null || true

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

echo "[3a2/5] accurate speech recognition (faster-whisper, replaces weak vosk)"
if pip3 install --break-system-packages -q faster-whisper 2>/dev/null || pip3 install -q faster-whisper 2>/dev/null; then
    CFG="${HOME}/.config/jarvis-x/config.json"
    mkdir -p "$(dirname "$CFG")"
    python3 - "$CFG" <<'PYCFG'
import json, sys
from pathlib import Path
cfg_file = Path(sys.argv[1])
cfg = json.loads(cfg_file.read_text()) if cfg_file.exists() else {}
if not any(k in cfg for k in ("chat_model", "authorized_at")):
    old_cfg_file = Path.home() / ".config/jarvis-kali/config.json"
    if old_cfg_file.exists():
        try:
            old = json.loads(old_cfg_file.read_text())
            for k, v in old.items():
                cfg.setdefault(k, v)
            print("      carried over old settings (authorization included)")
        except (json.JSONDecodeError, OSError):
            pass
cfg["stt_engine"] = "whisper"
cfg["stt_whisper_model"] = "small"
cfg_file.write_text(json.dumps(cfg, indent=2))
print("      speech engine -> whisper-small (much better Greek)")
PYCFG
else
    echo "      faster-whisper install failed — staying on vosk (run later: bash install-x.sh whisper)"
fi

echo "[3b/5] natural voice (piper neural TTS, ~90 MB)"
pip3 install --break-system-packages -q piper-tts 2>/dev/null || pip3 install -q piper-tts 2>/dev/null \
    || echo "      piper install failed — will fall back to espeak-ng"
PV="$APP_DIR/piper-voice"
mkdir -p "$PV"
if ! ls "$PV"/*.onnx >/dev/null 2>&1; then
    if curl -fsSL "https://huggingface.co/rhasspy/piper-voices/resolve/main/el/el_GR/rapunzelina/medium/el_GR-rapunzelina-medium.onnx?download=true" -o "$PV/el_GR-rapunzelina-medium.onnx" \
       && curl -fsSL "https://huggingface.co/rhasspy/piper-voices/resolve/main/el/el_GR/rapunzelina/medium/el_GR-rapunzelina-medium.onnx.json?download=true" -o "$PV/el_GR-rapunzelina-medium.onnx.json"; then
        echo "      Greek neural voice downloaded"
    else
        rm -f "$PV"/el_GR-rapunzelina-medium.onnx*
        echo "      piper voice download failed — will fall back to espeak-ng"
    fi
else
    echo "      piper voice already present"
fi

echo "[3c/5] retiring old jarvis-kali app (unified into this one)"
OLD_DEST="${HOME}/.local/share/jarvis-kali"
if [ -f "$OLD_DEST/jarvis.py" ]; then
    mv "$OLD_DEST/jarvis.py" "$OLD_DEST/jarvis.py.old-$(date +%s)" 2>/dev/null || true
    echo "      old engine disabled — 'jarvis' now runs the unified engine"
fi

echo "[4/5] app files"
cp "$SRC/x.py" "$APP_DIR/x.py"
[ -f "$SRC/gui.py" ] && cp "$SRC/gui.py" "$APP_DIR/gui.py"
rm -rf "$APP_DIR/plugins"
cp -r "$SRC/plugins" "$APP_DIR/" 2>/dev/null || true
cat > "$BIN/jarvis-x" <<LAUNCHER
#!/usr/bin/env bash
exec python3 "$APP_DIR/x.py" "\$@"
LAUNCHER
chmod +x "$BIN/jarvis-x"
if [ -f "$APP_DIR/gui.py" ]; then
    cat > "$BIN/jarvis-x-gui" <<LAUNCHER
#!/usr/bin/env bash
exec python3 "$APP_DIR/gui.py" "\$@"
LAUNCHER
    chmod +x "$BIN/jarvis-x-gui"
    mkdir -p "$HOME/.local/share/applications"
    cat > "$HOME/.local/share/applications/jarvis-x.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Jarvis Studio
Comment=OpenJarvis — voice AI hacking & coding workstation
Exec=$BIN/jarvis-gui
Icon=audio-input-microphone
Categories=Network;Utility;AudioVideo;
Terminal=false
DESKTOP
fi
python3 -m py_compile "$APP_DIR/x.py" "$APP_DIR"/plugins/*.py 2>/dev/null || true
[ -f "$APP_DIR/gui.py" ] && python3 -m py_compile "$APP_DIR/gui.py" 2>/dev/null || true

case ":$PATH:" in
    *":$BIN:"*) ;;
    *) echo "export PATH=\"\$HOME/.local/bin:\$PATH\"" >> "$HOME/.bashrc" ;;
esac
echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.profile"

cat > "$BIN/jarvis" <<LAUNCHER
#!/usr/bin/env bash
exec python3 "$APP_DIR/x.py" "\$@"
LAUNCHER
chmod +x "$BIN/jarvis"
cat > "$BIN/jarvis-voice" <<LAUNCHER
#!/usr/bin/env bash
exec python3 "$APP_DIR/x.py" voice "\$@"
LAUNCHER
chmod +x "$BIN/jarvis-voice"
if [ -f "$APP_DIR/gui.py" ]; then
    cat > "$BIN/jarvis-gui" <<LAUNCHER
#!/usr/bin/env bash
exec python3 "$APP_DIR/gui.py" "\$@"
LAUNCHER
    chmod +x "$BIN/jarvis-gui"
fi
if sudo -n ln -sf "$BIN/jarvis-x" /usr/local/bin/jarvis-x 2>/dev/null; then
    sudo -n ln -sf "$BIN/jarvis-x" /usr/local/bin/jarvis 2>/dev/null || true
    sudo -n ln -sf "$BIN/jarvis-voice" /usr/local/bin/jarvis-voice 2>/dev/null || true
    [ -f "$BIN/jarvis-gui" ] && sudo -n ln -sf "$BIN/jarvis-gui" /usr/local/bin/jarvis-gui 2>/dev/null || true
    [ -f "$BIN/jarvis-x-gui" ] && sudo -n ln -sf "$BIN/jarvis-x-gui" /usr/local/bin/jarvis-x-gui 2>/dev/null || true
    echo "      commands installed system-wide (jarvis, jarvis-voice, jarvis-gui, jarvis-x, jarvis-x-gui)"
else
    echo "      note: open a NEW terminal or run 'source ~/.bashrc' before jarvis"
fi

echo "      check: $(PATH="$BIN:$PATH" jarvis-x --version 2>/dev/null || echo MISSING)"

echo "[5/5] models via Ollama"
if command -v ollama >/dev/null 2>&1; then
    echo "      ollama found — Jarvis uses exactly these three:"
    echo "        ollama pull orcarouter/Qwen3.8-27B-Uncensored:latest   (big chat brain)"
    echo "        ollama pull qwen3-coder:latest                          (code/hacking brain)"
    echo "        ollama pull qwen3:1.7b                                  (quick model, optional)"
    echo "      (the quick model is optional: if missing, it is skipped with no error)"
else
    echo "      ollama NOT installed — run: curl -fsSL https://ollama.com/install.sh | sh"
fi

echo
echo "Jarvis 3.0 (OpenJarvis) installed. Two ways to use it:"
echo "  GUI (parathyro):     jarvis-gui   (i 'Jarvis Studio' sto menou efarmogon)"
echo "  Terminal:            jarvis voice | chat | ask | tor | doctor | update"
