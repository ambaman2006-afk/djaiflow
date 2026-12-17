# Jarvis-X

Voice-first AI hacking & coding workstation for Kali Linux. Separate app from
jarvis-kali — you can keep both.

- **Voice**: talk in (offline Greek/English STT), answers out loud (TTS)
- **Fast**: automatic model routing — small model replies to quick questions in
  seconds; your heavy uncensored model handles code, scans and exploit work
- **Real terminal**: runs shell commands, installs hacking tools (`install_tool`),
  clones tool repos (`download_tool`), reads/writes files
- **Skills**: plugins in `plugins/`

## Rules (non-negotiable, built in)

Use only on systems **you own or have written permission to test** (your lab,
your router, TryHackMe/HackTheBox machines). Authentication-bypass devices
(USB unlockers etc.) are out of scope and not included. Every action is logged
to `~/.local/share/jarvis-x/session.log`.

## Install / Update (Kali)

One command — it updates itself from GitHub, then installs everything:

```bash
cd jarvis-x
bash install-x.sh
source ~/.bashrc
jarvis-x doctor
```

Make sure the two models exist (these are the ONLY two it uses):

```bash
ollama pull orcarouter/Qwen3.8-27B-Uncensored:latest   # chat & voice brain
ollama pull qwen3-coder:latest                          # code & hacking brain
```

## Use

```bash
jarvis voice       # TALK — mic in, spoken answers, tools run automatically
jarvis chat        # text mode
jarvis ask "install nikto and scan 127.0.0.1" -y
jarvis tools       # list skills
jarvis update      # self-update from GitHub, compile-check, hot-install
jarvis doctor      # health check
```

All commands also work as `jarvis-x ...` and `jarvis-voice` (same engine).
The mic threshold auto-calibrates to your room's ambient noise at startup,
and the GUI supports both vosk and whisper STT engines.

Voice mode executes agent actions **auto-approved** (hands-free) — everything
still lands in the session log. Say `τέλος` to quit.

## Voice: how it stays fast and never loses a word

- **VAD listening** — it records while you speak and stops 1.2s after you go
  quiet, with a live level meter. No fixed recording windows.
- **Natural voice** — Piper neural TTS (offline, human-like Greek voice from
  the `rapunzelina` model), with espeak-ng as automatic fallback. Set
  `"tts_engine": "espeak"` in `~/.config/jarvis-x/config.json` to force the old voice.
- **Instant answers** — time, date, IP, RAM, battery, uptime bypass the model
  completely and answer in under a second.
- **Three-model routing** — `pick_model()` uses exactly your models: the
  quick model (`qwen3:1.7b`, optional) for light chat in seconds, the
  uncensored 27B for conversation, qwen3-coder for code/scan/exploit work.
  If the quick model is not pulled, it is silently skipped — never an error.
  Manage it with `jarvis fast` (show), `jarvis fast <name>` (set),
  `jarvis fast off` (disable).
- **Work queue** — while the heavy model thinks, the mic keeps listening.
  Anything you say is written to
  `~/.local/share/jarvis-x/voice-transcript.log` (timestamped, never lost) and
  queued; each task is answered as soon as it is ready.
- **Two STT engines** — default `vosk` (offline, instant) or `whisper`
  (higher accuracy). Switch with:

```bash
bash install-x.sh whisper   # installs faster-whisper and switches config
```

## Self-improvement

Jarvis-X can update and repair itself — ask it in chat or voice
("update yourself", "run your tests", "what errors do you have?") or use the
`self_improve` tool directly. Actions:

- `update` — git pull from GitHub, hot-install the new files, compile-check
  everything and auto-rollback if the new code is broken
- `test` — run the offline test suite and report results
- `diagnose` — summarize recent errors from `~/.local/share/jarvis-x/session.log`

If a model is missing (404), routing auto-falls back to a model that exists
instead of failing.
