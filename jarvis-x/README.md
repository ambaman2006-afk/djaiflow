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

## Install (Kali)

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
