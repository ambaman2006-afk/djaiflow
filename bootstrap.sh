#!/usr/bin/env bash
# Jarvis bootstrap — ONE command that always works:
# finds (or clones) the repo anywhere, forces it to the latest official
# version, installs, and prints the version so you can verify.
# Usage:
#   bash -c "$(curl -fsSL https://raw.githubusercontent.com/ambaman2006-afk/djaiflow/main/bootstrap.sh)"
set -euo pipefail

REPO="${HOME}/jarvis-kali"
URL="https://github.com/ambaman2006-afk/djaiflow.git"

command -v git >/dev/null 2>&1 || {
    echo "[bootstrap] git missing — installing"
    sudo apt-get install -y -qq git
}

echo "[bootstrap] app folder: $REPO"
if [ -d "$REPO/.git" ] && git -C "$REPO" fetch origin main 2>/dev/null; then
    echo "[bootstrap] repo found — forcing it to the latest official version"
    git -C "$REPO" reset --hard FETCH_HEAD
    git -C "$REPO" clean -fdq jarvis-x plugins tests 2>/dev/null || true
elif [ -d "$REPO/.git" ]; then
    BACKUP="${REPO}.old"
    echo "[bootstrap] update failed (offline?) — trying a fresh download"
    rm -rf "$BACKUP"
    mv "$REPO" "$BACKUP"
    if git clone --depth 1 "$URL" "$REPO" 2>/dev/null; then
        echo "[bootstrap] fresh copy downloaded"
    else
        echo "[bootstrap] download failed too — continuing with the local copy"
        rm -rf "$REPO"
        mv "$BACKUP" "$REPO"
    fi
elif [ -d "$REPO" ]; then
    echo "[bootstrap] folder exists but is not a git repo — replacing it"
    rm -rf "${REPO}.old"
    mv "$REPO" "${REPO}.old"
    git clone --depth 1 "$URL" "$REPO"
else
    echo "[bootstrap] repo not found — downloading it"
    git clone --depth 1 "$URL" "$REPO"
fi

echo "[bootstrap] installing (this runs apt/pip — may ask your sudo password)"
bash "$REPO/install.sh"

echo
echo "[bootstrap] ================= VERIFY ================="
if [ -x /usr/local/bin/jarvis ]; then
    JARVIS_BIN=/usr/local/bin/jarvis
else
    JARVIS_BIN="$HOME/.local/bin/jarvis"
fi
VER="$("$JARVIS_BIN" --version 2>/dev/null || echo UNKNOWN)"
echo "[bootstrap] jarvis --version  ->  $VER"
case "$VER" in
    "Jarvis 3."*) echo "[bootstrap] SUCCESS — you are on the new engine. Open it with: jarvis gui" ;;
    *) echo "[bootstrap] PROBLEM: expected 'Jarvis 3.x', got '$VER'."
       echo "            Screenshot this whole output and send it to the assistant." ;;
esac
