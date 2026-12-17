# Jarvis-Kali


> **Jarvis 2.0 — unified app.** The old separate jarvis-kali engine is retired:
> `install.sh` now installs ONE engine. `jarvis`, `jarvis-voice`, `jarvis-x`
> and `jarvis-x-gui` all run it. Your old config, authorization and logs are
> migrated automatically. Verify after install:  `jarvis --version`  →  Jarvis 2.0


A local AI agent for **Kali Linux**, powered entirely by your own **Ollama** models.
Zero third-party Python dependencies — Python 3.9+ standard library only, so the
install cannot break.

## What it does

- **Chat** with your local models (`jarvis chat`) — exactly two: the
  uncensored 27B for conversation, qwen3-coder for code/hacking work
- **Voice**: `jarvis voice` — offline Greek STT + natural Piper TTS, work
  queue so nothing you say is lost while the model thinks
- **Agent mode**: the model can run shell commands, read/write files, and use
  skills — shown for approval (or auto-approved with `--yes` / in voice mode)
- **Cybersecurity skills built in** (15 tools): nmap, http headers, system
  info, Kali command cheat-sheet, tool catalog (37 hacking tools, one-command
  install), curated GitHub arsenal, **Tor toolkit** (install/launch/status/
  anonymity check), **passive recon** (whois/DNS/reverse — OSINT, no packets
  to the target), agent team (recon/web/creds/coder/reporter), self-improvement
- **Session log**: every command and file write is recorded to
  `~/.local/share/jarvis-x/session.log`
- **Health check**: `jarvis doctor` — and `jarvis update` self-updates the app

## Safety model

The agent executes real commands on real machines. Rules built into the app:

1. First run asks you to confirm you only test systems **you own or have written
   permission to test**.
2. Every shell command and file write is shown and needs your `y` unless you pass `--yes`.
3. Everything is logged locally for audit.

## Install (Kali Linux)

```bash
# 1. Ollama (skip if you already have it)
curl -fsSL https://ollama.com/install.sh | sh
sudo systemctl start ollama

# 2. Your models (adjust to what you have)
ollama pull qwen3-coder:latest

# 3. Jarvis
cd jarvis-kali
bash install.sh
source ~/.bashrc

# 4. Check
jarvis doctor
```

Point it at your model:

```bash
jarvis models                    # see what Ollama has
jarvis model <model-name>        # set as default
```

## Usage

```bash
jarvis ask "show me my system info"
jarvis ask "scan 127.0.0.1 for open ports on 1-1000"
jarvis ask "write a python port scanner to ~/scanner.py and test it on localhost" --yes
jarvis chat                       # multi-turn session with tools
jarvis tools                      # list built-in tools + skills
jarvis skill-new my_skill         # create a skill template
```

### Model override for one run

```bash
jarvis ask -m qwen3-coder:latest "write a reverse string function in C"
```

## Built-in tools

| Tool | What it does |
|---|---|
| `shell` | run any shell command (with approval) |
| `read_file` | read a file |
| `write_file` | create/overwrite a file (with approval) |

## Skills included

| Skill | What it does |
|---|---|
| `nmap_scan` | Nmap port scan wrapper (`sudo apt install -y nmap` first) |
| `http_headers` | fetch a URL, report status + headers + first 2 KB of body |
| `sys_info` | OS/kernel/CPU/RAM/disk/network snapshot |

## Voice — talk to Jarvis (mic in, spoken answers out)

```bash
bash install-voice.sh        # Greek voice model (41 MB); use "en" for English
jarvis-voice                 # start talking
```

- Speak when you see `LISTENING` — speech recognition is fully offline (Vosk).
- Jarvis executes your request through the same agent (tools, skills, shell —
  auto-approved in voice mode, everything logged) and **answers out loud**.
- Say `τέλος` (or `exit`) to quit.
- Microphone not detected? Run `arecord -l` — if empty, no mic is visible to
  Linux (in a VM: enable host microphone passthrough first).

## Writing your own skill

Run `jarvis skill-new recon_tool`, edit `plugins/recon_tool.py`:

```python
TOOL = {
    "name": "recon_tool",
    "description": "What it does — the agent reads this to decide when to use it.",
    "args": {"target": "description of the argument"},
    "example": {"tool": "recon_tool", "args": {"target": "127.0.0.1"}},
}

def run(args, cfg, auto_yes):
    return "result text"
```

Save, then `jarvis tools` to confirm it loads. The agent discovers it automatically.

## Troubleshooting

| Problem | Fix |
|---|---|
| `Cannot reach Ollama` | `sudo systemctl start ollama` or run `ollama serve` |
| `Model not found` | `jarvis models` then `jarvis model <name>` |
| `nmap is not installed` | `sudo apt install -y nmap` |
| `jarvis: command not found` | open a new terminal, or `source ~/.bashrc` |

## Files

| Path | What |
|---|---|
| `~/.local/share/jarvis-kali/` | app + session log |
| `~/.config/jarvis-kali/config.json` | settings (model, timeouts) |
| `~/.local/bin/jarvis` | launcher |