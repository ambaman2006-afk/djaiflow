#!/usr/bin/env python3
"""Jarvis-Kali Voice — talk to Jarvis, he talks back.

Microphone -> offline speech recognition (Vosk) -> jarvis agent (tools, skills,
shell commands) -> spoken reply through the speakers (espeak-ng).

Usage:
    jarvis-voice            # Greek (default)
    jarvis-voice en         # English

Requires install-voice.sh to have been run once (deps + voice model).
Everything the agent runs is logged to ~/.local/share/jarvis-kali/session.log
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

APP_DIR = Path(os.environ.get("JARVIS_VOICE_HOME", Path.home() / ".local/share/jarvis-kali"))
MODEL_DIR = APP_DIR / "vosk-model"
JARVIS_PY = APP_DIR / "jarvis.py"

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
EXIT_WORDS = {"exit", "quit", "bye", "stop", "τελος", "τέλος", "σταματα", "σταμάτα", "αντιο", "αντίο"}
GREET_BYE = {
    "el": "Αντίο. Εδώ είμαι όταν με χρειαστείς.",
    "en": "Goodbye. Here when you need me.",
}
SAMPLE_RATE = 16000
RECORD_SECONDS = 8


def fail(msg):
    print(f"\033[91m{msg}\033[0m")
    sys.exit(1)


def check_environment():
    if not MODEL_DIR.is_dir():
        fail(
            "Voice model missing. Run the installer first:\n"
            "  bash install-voice.sh"
        )
    if not JARVIS_PY.is_file():
        fail(
            "jarvis.py not found at " + str(JARVIS_PY) + "\n"
            "Reinstall: bash install.sh   (from the jarvis-kali folder)"
        )
    for tool in ("arecord", "espeak-ng"):
        if shutil.which(tool) is None:
            fail(f"'{tool}' is missing. Run: sudo apt install -y alsa-utils espeak-ng")


def speak(text, lang="el"):
    text = " ".join(str(text).split())
    if not text:
        return
    try:
        subprocess.run(
            ["espeak-ng", f"-v{lang}", "-s", "135", text[:600]],
            timeout=60,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.TimeoutExpired):
        pass


def transcribe(model, seconds=RECORD_SECONDS):
    from vosk import KaldiRecognizer

    rec = KaldiRecognizer(model, SAMPLE_RATE)
    rec.SetWords(False)
    proc = subprocess.Popen(
        ["arecord", "-q", "-r", str(SAMPLE_RATE), "-c", "1",
         "-f", "S16_LE", "-d", str(seconds), "-t", "raw"],
        stdout=subprocess.PIPE,
    )
    final = ""
    try:
        while True:
            data = proc.stdout.read(4000)
            if not data:
                break
            if rec.AcceptWaveform(data):
                piece = json.loads(rec.Result()).get("text", "")
                if piece:
                    final = piece
    finally:
        proc.terminate()
        proc.wait(timeout=5)
    tail = json.loads(rec.FinalResult()).get("text", "")
    return (tail or final).strip()


def ask_jarvis(text):
    result = subprocess.run(
        [sys.executable, str(JARVIS_PY), "ask", text, "--yes", "--assume-authorized"],
        capture_output=True,
        text=True,
        timeout=1800,
    )
    out = ANSI_RE.sub("", result.stdout or "")
    jarvis_lines = [ln for ln in out.splitlines() if ln.startswith("JARVIS:")]
    if jarvis_lines:
        return jarvis_lines[-1][len("JARVIS:"):].strip()
    if out.strip():
        return out.strip()[-600:]
    return "Δεν πήρα απάντηση. Τρέξε jarvis doctor για έλεγχο."


def main():
    lang = "el"
    if len(sys.argv) > 1 and sys.argv[1].lower().startswith("en"):
        lang = "en"
    check_environment()

    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(MODEL_DIR))

    print("\033[1m===== JARVIS VOICE ONLINE =====\033[0m")
    print("\033[90mΜίλα όταν δεις LISTENING. Πες 'τέλος' για έξοδο.\033[0m")
    print("\033[90mΤο Jarvis εκτελεί εντολές αυτόματα (--yes) — όλα καταγράφονται.\033[0m\n")
    speak("Τζαρβις ONLINE. Σας ακούω." if lang == "el" else "Jarvis online. I am listening.", lang)

    while True:
        print("\033[93m🎙  LISTENING...\033[0m", flush=True)
        try:
            text = transcribe(model)
        except KeyboardInterrupt:
            break
        except OSError as exc:
            fail(
                f"Microphone error: {exc}\n"
                "Check: arecord -l   (does a mic exist?)\n"
                "In a VM: enable audio passthrough of the host microphone."
            )
        if not text:
            print("\033[90m(δεν άκουσα τίποτα)\033[0m")
            continue
        print(f"\033[92myou>\033[0m {text}")
        if text.lower().strip(" .!?") in EXIT_WORDS:
            bye = GREET_BYE[lang]
            print(f"\033[96mJARVIS:\033[0m {bye}")
            speak(bye, lang)
            break
        print("\033[90m[jarvis εργάζεται — μπορεί να τρέξει εντολές]\033[0m")
        try:
            reply = ask_jarvis(text)
        except subprocess.TimeoutExpired:
            reply = "Η εντολή άργησε πολύ και σταμάτησε."
        print(f"\033[96mJARVIS:\033[0m {reply}\n")
        speak(reply, lang)

    return 0


if __name__ == "__main__":
    sys.exit(main())
