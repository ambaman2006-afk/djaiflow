#!/usr/bin/env bash
# JARVIS ZERO - Agent Zero with Jarvis setup, for Kali Linux.
# One command: bash -c "$(curl -fsSL https://raw.githubusercontent.com/ambaman2006-afk/djaiflow/main/jarvis-zero/install-jarvis-zero.sh)"
set -uo pipefail

GREEN='\033[0;32m'; RED='\033[0;31m'; YELLOW='\033[1;33m'; CYAN='\033[0;36m'; RESET='\033[0m'
ok()   { echo -e "${GREEN}[OK]${RESET} $1"; }
info() { echo -e "${CYAN}[*]${RESET} $1"; }
warn() { echo -e "${YELLOW}[!]${RESET} $1"; }
fail() { echo -e "${RED}[X]${RESET} $1"; }

if [ "$(id -u)" -eq 0 ]; then SUDO=""; else SUDO="sudo"; fi
FAILURES=0

info "JARVIS ZERO - egatastasi Agent Zero me ta modela sou"

# ---------- prerequisites ----------
for c in curl git; do
  if ! command -v "$c" >/dev/null 2>&1; then
    info "Egkatastasi $c..."
    $SUDO apt-get update -qq && $SUDO apt-get install -y -qq "$c" >/dev/null 2>&1 || { fail "Apotyxia egkatastasis $c"; FAILURES=$((FAILURES+1)); }
  fi
  command -v "$c" >/dev/null 2>&1 && ok "$c etoimo" || warn "$c leipei - sinexizo"
done

# ---------- docker ----------
if ! command -v docker >/dev/null 2>&1; then
  info "Egkatastasi Docker (merika lepta)..."
  $SUDO apt-get update -qq >/dev/null 2>&1
  $SUDO apt-get install -y -qq docker.io >/dev/null 2>&1 || { fail "Apotyxia egkatastasis Docker"; FAILURES=$((FAILURES+1)); }
fi
if command -v docker >/dev/null 2>&1; then
  $SUDO systemctl enable --now docker >/dev/null 2>&1 || true
  for i in $(seq 1 15); do $SUDO docker info >/dev/null 2>&1 && break; sleep 2; done
  if $SUDO docker info >/dev/null 2>&1; then ok "Docker trexei"; else fail "Docker den apantaei"; FAILURES=$((FAILURES+1)); fi
else
  FAILURES=$((FAILURES+1))
fi

# ---------- ollama + models ----------
if ! command -v ollama >/dev/null 2>&1; then
  info "Egkatastasi Ollama..."
  curl -fsSL https://ollama.com/install.sh | sh >/dev/null 2>&1 || warn "Ollama installer apotixe - an ton exeis idi, agnoise auto"
fi
command -v ollama >/dev/null 2>&1 && ok "Ollama etoimo" || warn "Ollama leipei"

# Ollama must listen on all interfaces so the Agent Zero container can reach it
if systemctl list-unit-files 2>/dev/null | grep -q '^ollama.service'; then
  OV=/etc/systemd/system/ollama.service.d/override.conf
  if [ ! -f "$OV" ] || ! grep -q 'OLLAMA_HOST=0.0.0.0' "$OV"; then
    info "Ollama: anoigma sto Docker (OLLAMA_HOST=0.0.0.0)..."
    $SUDO mkdir -p /etc/systemd/system/ollama.service.d
    printf '[Service]\nEnvironment="OLLAMA_HOST=0.0.0.0"\n' | $SUDO tee "$OV" >/dev/null
    $SUDO systemctl daemon-reload
    $SUDO systemctl restart ollama
  fi
fi
if systemctl is-active ollama >/dev/null 2>&1; then ok "Ollama service trexei"; else
  info "Ekkinisi Ollama service..."
  $SUDO systemctl start ollama 2>/dev/null || (nohup ollama serve >/tmp/jarvis-zero-ollama.log 2>&1 &)
  sleep 2
  curl -s http://127.0.0.1:11434/ >/dev/null 2>&1 && ok "Ollama apantaei" || { warn "Ollama den apantaei - ektelese: sudo systemctl start ollama"; FAILURES=$((FAILURES+1)); }
fi

if command -v ollama >/dev/null 2>&1; then
  for m in "llama3.2:3b" "orcarouter/Qwen3.8-27B-Uncensored:latest" "qwen3-coder:latest" "nomic-embed-text"; do
    if ollama list 2>/dev/null | grep -qF "$m"; then
      ok "Model $m iparxei idi"
    else
      info "Katevasmo model $m (megalo, mporei na arkesei)..."
      if timeout 3600 ollama pull "$m" >/dev/null 2>&1; then ok "Model $m etoimo"; else warn "Model $m den katevike - ektelese xeirotera: ollama pull \"$m\""; FAILURES=$((FAILURES+1)); fi
    fi
  done
fi

# ---------- repo with the overlay ----------
REPO_URL="https://github.com/ambaman2006-afk/djaiflow"
REPO_DIR="$HOME/jarvis-zero/djaiflow"
OVERLAY=""
for BR in main vibe/jarvis-zero-36ac77; do
  info "Katevasmo jarvis-zero paketou ($BR)..."
  rm -rf "$REPO_DIR"
  mkdir -p "$HOME/jarvis-zero"
  if git clone --depth 1 -b "$BR" "$REPO_URL" "$REPO_DIR" >/dev/null 2>&1 \
     && [ -d "$REPO_DIR/jarvis-zero/overlay/usr" ]; then
    OVERLAY="$REPO_DIR/jarvis-zero/overlay/usr"
    ok "Paketo etoimo ($BR)"
    break
  fi
done
if [ -z "$OVERLAY" ]; then
  fail "Den vrethike overlay - tsekare internet i ektelese: git clone https://github.com/ambaman2006-afk/djaiflow ~/jarvis-zero/djaiflow"
  FAILURES=$((FAILURES+1))
fi

# ---------- agent-zero container ----------
if $SUDO docker ps -a --format '{{.Names}}' 2>/dev/null | grep -qx 'jarvis-zero'; then
  if $SUDO docker ps --format '{{.Names}}' 2>/dev/null | grep -qx 'jarvis-zero'; then
    ok "Agent Zero trexei idi"
  else
    info "Ekkinisi iparxontos Agent Zero..."
    $SUDO docker start jarvis-zero >/dev/null 2>&1 || { fail "Apotyxia ekkinisis container"; FAILURES=$((FAILURES+1)); }
  fi
else
  info "Katevasmo kai ekkinisi Agent Zero (image ~3GB, mporei na arkesei poly)..."
  $SUDO docker volume create a0_usr >/dev/null 2>&1 || true
  $SUDO docker run -d --name jarvis-zero --restart unless-stopped \
    --add-host=host.docker.internal:host-gateway \
    -p 127.0.0.1:5080:80 \
    -p 127.0.0.1:8080:8080 \
    -v a0_usr:/a0/usr \
    agent0ai/agent-zero:latest >/dev/null 2>&1 || { fail "Apotyxia ekkinisis container - tsekare: sudo docker logs jarvis-zero"; FAILURES=$((FAILURES+1)); }
fi

wait_ui() {
  for i in $(seq 1 150); do
    code=$($SUDO docker exec jarvis-zero curl -s -o /dev/null -w '%{http_code}' http://localhost:80/ 2>/dev/null || echo 000)
    [ "$code" != "000" ] && [ "$code" -lt 500 ] 2>/dev/null && return 0
    sleep 2
  done
  return 1
}
wait_ui && ok "Agent Zero UI etoimo" || { warn "UI den sikothike akoma - tsekare: sudo docker logs jarvis-zero"; FAILURES=$((FAILURES+1)); }

# ---------- install the Jarvis overlay (models, voice, tools, rules) ----------
if [ -d "$OVERLAY" ] && $SUDO docker ps --format '{{.Names}}' 2>/dev/null | grep -qx 'jarvis-zero'; then
  info "Rythmisi Jarvis (modela, foni, ergalia, kanones)..."
  $SUDO docker cp "$OVERLAY/." jarvis-zero:/a0/usr/ >/dev/null 2>&1 || { fail "Apotyxia antigrafis rythmiseon"; FAILURES=$((FAILURES+1)); }
  $SUDO docker restart jarvis-zero >/dev/null 2>&1
  wait_ui && ok "Agent Zero xana-sikothike me ta Jarvis setups" || warn "Yparxei alla sikonei - perimene 1 lepto kai anevase to http://localhost:5080"
  $SUDO docker exec jarvis-zero test -f /a0/usr/plugins/_model_config/presets.yaml >/dev/null 2>&1 && ok "Model presets topothetithikan (Default=27B, Jarvis Coder, Jarvis Fast)" || { warn "Presets den epivevaothikan"; FAILURES=$((FAILURES+1)); }
  $SUDO docker exec jarvis-zero test -f /a0/usr/plugins/jarvis_hax/plugin.yaml >/dev/null 2>&1 && ok "Jarvis Hax toolkit egatastithike (tor, passive recon, cheatsheet)" || { warn "jarvis_hax den epivevaothike"; FAILURES=$((FAILURES+1)); }
  $SUDO docker exec jarvis-zero test -f /a0/usr/plugins/_whisper_stt/config.json >/dev/null 2>&1 && ok "Foni (Whisper STT) rythmistike sta ellinika" || warn "Whisper config den epivevaothike"
  SKILL_COUNT=$($SUDO docker exec jarvis-zero sh -c 'ls /a0/usr/skills 2>/dev/null | wc -l' 2>/dev/null || echo 0)
  [ "$SKILL_COUNT" -ge 15 ] 2>/dev/null && ok "Skills etoima ($SKILL_COUNT): geo-sleuth, eraser, metatron, nuclei, garak, replica x11" || { warn "Skills den epivevaothikan"; FAILURES=$((FAILURES+1)); }
fi

# ---------- report ----------
echo
echo "============================================================"
if [ "$FAILURES" -eq 0 ]; then
  ok "TELOS! JARVIS ZERO etoimo."
else
  warn "Telos me $FAILURES problima - diavase ta [!] parakato"
fi
echo -e "${CYAN}Anoixe ston browser:${RESET}  http://localhost:5080"
echo
echo "Sto WebUI:"
echo "  1. Grafis stin sinomilia ellinika - o Jarvis apantaei sto idio."
echo "  2. Pano-pio aristera epiloges preset: Default (27B brain),"
echo "     Jarvis Coder (gia kodika), Jarvis Fast (grigorouli)."
echo "  3. Gia foni: patise to ikonidio mikrofonou kai mila."
echo "  4. Ta ergalia Jarvis Hax einai orata sto Settings > Plugins."
echo
echo "An ksevasi to pc, to Agent Zero xanatrexei mono tou."
echo "Gia logo tor: pe sto Jarvis 'start tor' i 'new ip'."
echo "============================================================"
exit 0
