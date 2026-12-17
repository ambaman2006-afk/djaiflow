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
jarvis-x voice     # TALK — mic in, spoken answers, tools run automatically
jarvis-x chat      # text mode
jarvis-x ask "install nikto and scan 127.0.0.1" -y
jarvis-x tools     # list skills
```

Voice mode executes agent actions **auto-approved** (hands-free) — everything
still lands in the session log. Say `τέλος` to quit.

## Voice: how it stays fast and never loses a word

- **VAD listening** — it records while you speak and stops 1.2s after you go
  quiet, with a live level meter. No fixed recording windows.
- **Instant answers** — time, date, IP, RAM, battery, uptime bypass the model
  completely and answer in under a second.
- **Smart routing** — `pick_model()` sends quick chat to the turbo model and
  heavy code/scan/exploit work to the 27B / coder models.
- **Work queue** — while the heavy model thinks, the mic keeps listening.
  Anything you say is written to
  `~/.local/share/jarvis-x/voice-transcript.log` (timestamped, never lost) and
  queued; each task is answered as soon as it is ready.
- **Two STT engines** — default `vosk` (offline, instant) or `whisper`
  (higher accuracy). Switch with:

```bash
bash install-x.sh whisper   # installs faster-whisper and switches config
```
