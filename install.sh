#!/usr/bin/env bash
# Jarvis — ONE app now. This installer delegates to the unified engine
# (jarvis-x) which provides the `jarvis`, `jarvis-voice`, `jarvis-x` and
# `jarvis-x-gui` commands. The old separate jarvis-kali app is retired.
set -euo pipefail
exec bash "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/jarvis-x/install-x.sh" "$@"
