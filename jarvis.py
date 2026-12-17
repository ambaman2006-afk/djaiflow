#!/usr/bin/env python3
"""Jarvis 3.0 (OpenJarvis) — unified launcher.

`jarvis` IS the app. The engine lives in jarvis-x/x.py; this shim runs it
from the repo checkout, or from the installed copy (~/.local/share/jarvis-x)
when the repo is not present. All subcommands: voice, chat, ask, doctor,
tools, models, model, authorize, update, skill-install.
"""

import runpy
import sys
from pathlib import Path

candidates = [
    Path(__file__).resolve().parent / "jarvis-x" / "x.py",
    Path.home() / ".local/share/jarvis-x" / "x.py",
]
engine = next((p for p in candidates if p.is_file()), None)
if engine is None:
    print("Jarvis engine not found. Install it:  bash install.sh")
    sys.exit(1)

sys.argv[0] = "jarvis"
runpy.run_path(str(engine), run_name="__main__")
