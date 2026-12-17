#!/usr/bin/env bash
# Voice installer — kept for compatibility. The unified installer
# (jarvis-x/install-x.sh) already sets up voice; passing "whisper" switches
# the speech engine to faster-whisper.
set -euo pipefail
exec bash "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/jarvis-x/install-x.sh" "${1:-}"
