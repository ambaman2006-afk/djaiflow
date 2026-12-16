#!/usr/bin/env bash
# Jarvis-Kali installer for Kali Linux (and any Debian-based distro).
# Zero third-party Python dependencies — stdlib only, so nothing can break.
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="${HOME}/.local/share/jarvis-kali"
BIN="${HOME}/.local/bin"

command -v python3 >/dev/null 2>&1 || { echo "ERROR: python3 is required (sudo apt install -y python3)"; exit 1; }

mkdir -p "$DEST" "$BIN"
cp "$SRC/jarvis.py" "$DEST/"
rm -rf "$DEST/plugins"
cp -r "$SRC/plugins" "$DEST/"
for f in "$SRC"/README.md "$SRC"/USAGE.md; do
    [ -f "$f" ] && cp "$f" "$DEST/"
done

cat > "$BIN/jarvis" <<LAUNCHER
#!/usr/bin/env bash
exec python3 "$DEST/jarvis.py" "\$@"
LAUNCHER
chmod +x "$BIN/jarvis"

python3 -m py_compile "$DEST/jarvis.py" "$DEST"/plugins/*.py

case ":$PATH:" in
    *":$BIN:"*) ;;
    *)
        echo "Adding $BIN to PATH (~/.bashrc)"
        echo "export PATH=\"\$HOME/.local/bin:\$PATH\"" >> "$HOME/.bashrc"
        export PATH="$BIN:$PATH"
        ;;
esac

echo
echo "Installed. Next steps:"
echo "  1. Make sure Ollama is running:  ollama list   (or: sudo systemctl start ollama)"
echo "  2. Health check:                 jarvis doctor"
echo "  3. First task:                   jarvis ask \"show me my system info\""
echo
echo "Optional tool for the nmap skill:  sudo apt install -y nmap"
