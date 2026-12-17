#!/usr/bin/env python3
"""Jarvis-X — voice-first AI hacking & coding workstation for Kali Linux.

Separate app from jarvis-kali. Highlights:
  - Voice: talk (offline Vosk STT), it answers out loud (espeak-ng)
  - Fast: automatic model routing — small fast model for chat, heavy model
    (your uncensored 27B) for code/scans/exploit work
  - Runs real shell commands on Kali, installs hacking tools on demand
  - Skills/plugins, session logging, approval gates

Authorization: use only on systems you own or have written permission to test.
USB devices that bypass authentication on computers are NOT supported and are
out of scope for this project.
"""

import argparse
import importlib.util
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

APP_NAME = "jarvis-x"
APP_HOME = Path(os.environ.get("JARVIS_X_HOME", str(Path.home() / ".local/share" / APP_NAME)))
CONFIG_FILE = Path(os.environ.get("JARVIS_X_CONFIG_HOME", str(Path.home() / ".config" / APP_NAME))) / "config.json"
PLUGIN_DIR = Path(__file__).resolve().parent / "plugins"
LOG_FILE = APP_HOME / "session.log"
VOICE_MODEL_DIR = APP_HOME / "vosk-model"

DEFAULT_CONFIG = {
    "chat_model": "orcarouter/Qwen3.8-27B-Uncensored:latest",
    "coder_model": "qwen3-coder:latest",
    "ollama_url": "http://localhost:11434",
    "routing": "auto",
    "max_turns": 12,
    "shell_timeout": 300,
    "request_timeout": 3600,
    "voice_lang": "el",
    "authorized_at": None,
}

YELLOW = "\033[93m"; CYAN = "\033[96m"; GREEN = "\033[92m"
RED = "\033[91m"; GRAY = "\033[90m"; BOLD = "\033[1m"; RESET = "\033[0m"

SYSTEM_PREAMBLE = (
    "You are Jarvis-X, a cybersecurity and coding agent running locally on the "
    "user's own Kali Linux machine, controlling a real terminal. You help with "
    "authorized security testing, tooling, automation and development. The user "
    "confirms they only act on systems they own or have written permission to "
    "test; refuse targets without authorization.\n\n"
    "Reply with EXACTLY one JSON object and nothing else:\n"
    '  {"tool": "<tool-name>", "args": { ... }}   to use a tool\n'
    '  {"answer": "<reply>"}                      to reply directly\n'
    "After each TOOL_RESULT continue with the next tool call or the final answer. "
    "For big missions (full audits, end-to-end tasks) deploy the agent_team tool "
    "instead of doing everything alone."
)

HEAVY_HINTS = re.compile(
    r"script|code|python|c\+\+|write|build|scan|nmap|exploit|vulnerab|analy|brute"
    r"|hydra|sqlmap|payload|shell|report|patch|decompile|reverse|malware|forensic",
    re.I,
)

TEAM_ROLES = {
    "recon": (
        "You are the RECON specialist of the team. Map the target fully: host "
        "discovery, port/service scanning, technology identification, shares, "
        "DNS, OSINT where relevant. Use kali_commands/tool_catalog when unsure "
        "of syntax. End with a compact findings list."
    ),
    "web": (
        "You are the WEB APPLICATION specialist. Given recon findings, probe "
        "web services: technologies, directories, known CVEs via searchsploit, "
        "injection points (sqlmap in safe/batch mode), CMS-specific checks. "
        "Authorized targets only. End with a findings list."
    ),
    "creds": (
        "You are the CREDENTIALS specialist. Only test logins/hashes on targets "
        "the user is authorized for. Identify hash types, choose the right "
        "cracking mode, use wordlists from /usr/share/wordlists. If cracking "
        "is impractical, say so and suggest the next best step. End with findings."
    ),
    "coder": (
        "You are the CODER specialist. Write any custom scripts/tools the team "
        "needs (python/bash), save them with write_file under ~/jarvis-x/, test "
        "them with shell, and fix errors until they run. End with what you built "
        "and how to run it."
    ),
    "reporter": (
        "You are the REPORTER. You receive the whole team's findings. Organize "
        "them into a clean penetration-test style report (executive summary, "
        "findings with severity, evidence/commands, next steps) and SAVE it with "
        "write_file to ~/jarvis-x/report-<date>.md. Return the file path and a "
        "3-line summary."
    ),
}


# ---------------------------------------------------------------- config/log

def load_config():
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    cfg = {}
    if CONFIG_FILE.exists():
        try:
            cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            cfg = {}
    merged = dict(DEFAULT_CONFIG)
    merged.update({k: v for k, v in cfg.items() if v is not None})
    return merged


def save_config(cfg):
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")


def log_session(entry):
    try:
        APP_HOME.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with LOG_FILE.open("a", encoding="utf-8") as fh:
            fh.write(f"[{stamp}] {entry}\n")
    except OSError:
        pass


# ---------------------------------------------------------------- ollama

def http_json(url, payload=None, timeout=600):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"},
        method="POST" if data is not None else "GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def ollama_models(cfg):
    url = cfg["ollama_url"].rstrip("/") + "/api/tags"
    return [m["name"] for m in http_json(url, None, timeout=15).get("models", [])]


def ollama_chat(cfg, messages, model):
    url = cfg["ollama_url"].rstrip("/") + "/api/chat"
    payload = {"model": model, "messages": messages, "stream": False}
    return http_json(url, payload, timeout=int(cfg["request_timeout"]))["message"]["content"]


def pick_model(cfg, query):
    if cfg.get("routing") != "auto":
        return cfg.get("coder_model") or cfg.get("chat_model")
    if HEAVY_HINTS.search(query) or len(query) > 90:
        return cfg.get("coder_model") or cfg.get("chat_model")
    return cfg.get("chat_model") or cfg.get("coder_model")


# ---------------------------------------------------------------- spinner

class Spinner:
    FRAMES = itertools.cycle("⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏")

    def __init__(self, label):
        self.label = label
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        if not sys.stderr.isatty():
            print(f"{GRAY}{self.label}...{RESET}", file=sys.stderr, flush=True)
            return
        self._thread = threading.Thread(target=self._spin, daemon=True)
        self._thread.start()

    def _spin(self):
        start = time.monotonic()
        while not self._stop.wait(1.0):
            sys.stderr.write(
                f"\r{GRAY}{next(self.FRAMES)} {self.label} — {int(time.monotonic() - start)}s{RESET}\x1b[K"
            )
            sys.stderr.flush()

    def stop(self):
        if self._thread is not None:
            self._stop.set()
            self._thread.join(timeout=2)
            self._thread = None
            try:
                sys.stderr.write("\r\x1b[K")
                sys.stderr.flush()
            except OSError:
                pass


# ---------------------------------------------------------------- json

def extract_json(text):
    t = text.strip()
    if t.startswith("```"):
        t = t.strip("`").lstrip()
        if t[:4].lower() == "json":
            t = t[4:]
    start = t.find("{")
    if start == -1:
        return None
    depth, in_str, esc = 0, False, False
    for i in range(start, len(t)):
        ch = t[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(t[start:i + 1])
                except json.JSONDecodeError:
                    return None
    return None


# ---------------------------------------------------------------- helpers

def _clip(text, limit=4000):
    text = text or ""
    if len(text) <= limit:
        return text
    cut = len(text) - limit
    return text[:limit // 2] + f"\n...[{cut} chars clipped]...\n" + text[-limit // 2:]


def confirm(prompt, auto_yes):
    if auto_yes:
        return True
    try:
        return input(f"{YELLOW}{prompt} [y/N] {RESET}").strip().lower() in ("y", "yes")
    except (EOFError, KeyboardInterrupt):
        return False


# ---------------------------------------------------------------- tools

def tool_shell(args, cfg, auto_yes):
    command = str(args.get("command", "")).strip()
    if not command:
        return "ERROR: 'command' is required."
    if not confirm(f"Run command: {command!r}", auto_yes):
        return "User declined."
    try:
        proc = subprocess.run(command, shell=True, capture_output=True, text=True,
                              timeout=int(cfg["shell_timeout"]))
    except subprocess.TimeoutExpired:
        return f"ERROR: timed out after {cfg['shell_timeout']}s."
    log_session(f"SHELL rc={proc.returncode} cmd={command!r}")
    out = f"exit code: {proc.returncode}\nstdout:\n{_clip(proc.stdout)}"
    if proc.stderr:
        out += f"\nstderr:\n{_clip(proc.stderr)}"
    return out


def tool_read_file(args, cfg, auto_yes):
    path = Path(str(args.get("path", ""))).expanduser()
    if not path.is_file():
        return f"ERROR: no such file: {path}"
    try:
        content = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return f"ERROR: {exc}"
    log_session(f"READ_FILE {path}")
    return f"file: {path}\n{_clip(content)}"


def tool_write_file(args, cfg, auto_yes):
    raw_path = str(args.get("path", "")).strip()
    if not raw_path:
        return "ERROR: 'path' is required."
    path = Path(raw_path).expanduser()
    content = str(args.get("content", ""))
    if not confirm(f"Write {len(content)} chars to {path}?", auto_yes):
        return "User declined."
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    except OSError as exc:
        return f"ERROR: {exc}"
    log_session(f"WRITE_FILE {path} ({len(content)} chars)")
    return f"wrote {len(content)} chars to {path}"


def tool_install_tool(args, cfg, auto_yes):
    pkg = str(args.get("package", "")).strip()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.+-]*", pkg):
        return f"ERROR: invalid package name {pkg!r}"
    if subprocess.run(["sudo", "-n", "true"]).returncode != 0:
        return ("ERROR: sudo needs a password and I run without one.\n"
                "Type 'sudo -v' in your terminal first (valid for ~15 min), then ask me again.")
    if not confirm(f"Install '{pkg}' via apt (sudo)?", auto_yes):
        return "User declined."
    log_session(f"APT_INSTALL {pkg}")
    try:
        proc = subprocess.run(["sudo", "apt-get", "install", "-y", "-qq", pkg],
                              capture_output=True, text=True, timeout=900)
    except subprocess.TimeoutExpired:
        return f"ERROR: apt timed out installing {pkg}."
    ok = proc.returncode == 0
    return f"install {'succeeded' if ok else 'FAILED'} (rc={proc.returncode})\n{_clip(proc.stdout or proc.stderr, 1500)}"


def tool_download_tool(args, cfg, auto_yes):
    repo = str(args.get("git_url", "")).strip()
    if not re.fullmatch(r"https://[a-zA-Z0-9./_.-]+", repo):
        return "ERROR: invalid git URL."
    dest = Path("~/tools").expanduser() / re.sub(r"[^a-zA-Z0-9._-]", "_", repo.rstrip("/").split("/")[-1])
    if not confirm(f"git clone {repo} -> {dest}?", auto_yes):
        return "User declined."
    log_session(f"GIT_CLONE {repo} -> {dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run(["git", "clone", "--depth", "1", repo, str(dest)],
                              capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        return "ERROR: clone timed out."
    return f"rc={proc.returncode}\n{_clip(proc.stdout + proc.stderr, 1500)}"


BUILTINS = {
    "shell": {
        "description": "Run any shell command on this Kali machine (scans, builds, everything in the terminal).",
        "args": {"command": "shell command to run"},
        "example": {"tool": "shell", "args": {"command": "nmap -sV 127.0.0.1"}},
        "run": tool_shell,
    },
    "read_file": {
        "description": "Read a text file.",
        "args": {"path": "file path"},
        "example": {"tool": "read_file", "args": {"path": "~/report.md"}},
        "run": tool_read_file,
    },
    "write_file": {
        "description": "Create or overwrite a text file (scripts, configs, reports).",
        "args": {"path": "file path", "content": "full text"},
        "example": {"tool": "write_file", "args": {"path": "~/tool.py", "content": "print('hi')"}},
        "run": tool_write_file,
    },
    "install_tool": {
        "description": "Install a Kali/hacking tool package via apt (nmap, hydra, sqlmap, nikto, wireshark, ...).",
        "args": {"package": "apt package name"},
        "example": {"tool": "install_tool", "args": {"package": "nikto"}},
        "run": tool_install_tool,
    },
    "download_tool": {
        "description": "git clone a hacking tool repository into ~/tools/ (from GitHub).",
        "args": {"git_url": "https GitHub URL of the tool"},
        "example": {"tool": "download_tool", "args": {"git_url": "https://github.com/kaolin-ai/tool"}},
        "run": tool_download_tool,
    },
    "agent_team": {
        "description": (
            "Deploy the specialist agent team (recon/web/creds/coder/reporter) "
            "on one objective. Use for complex multi-step missions: roles run in "
            "sequence, share findings, and a reporter saves a report file."
        ),
        "args": {"objective": "the mission", "roles": "optional list like ['recon','web','reporter']"},
        "example": {"tool": "agent_team", "args": {"objective": "full audit of 127.0.0.1",
                                                   "roles": ["recon", "web", "reporter"]}},
        "run": None,
    },
}


def run_team(cfg, args, tools, auto_yes):
    objective = str(args.get("objective", "")).strip()
    if not objective:
        return "ERROR: 'objective' is required."
    roles = [r for r in (args.get("roles") or ["recon", "web", "reporter"]) if r in TEAM_ROLES]
    if not roles:
        roles = ["recon", "reporter"]
    if "reporter" not in roles:
        roles.append("reporter")
    model = cfg.get("chat_model") or cfg.get("coder_model")
    findings = []
    log_session(f"TEAM objective={objective!r} roles={roles}")
    for i, role in enumerate(roles, 1):
        print(f"{GRAY}[team {i}/{len(roles)}] {role} specialist working...{RESET}")
        messages = [
            {"role": "system", "content": SYSTEM_PREAMBLE + "\n\nTools:\n" + tools_block(tools)
             + "\n\nYOUR ROLE: " + TEAM_ROLES[role]},
            {"role": "user", "content": f"TEAM OBJECTIVE: {objective}"
             + ("\n\nFindings from previous team members:\n" + "\n\n".join(findings) if findings else "")},
        ]
        role_out = []
        for _ in range(6):
            spinner = Spinner(f"Jarvis-X team [{role}]")
            spinner.start()
            try:
                reply = ollama_chat(cfg, messages, model)
            except Exception as exc:  # noqa: BLE001
                spinner.stop()
                role_out.append(f"({role} stopped: {exc})")
                break
            spinner.stop()
            data = extract_json(reply)
            if data is None or "tool" not in data:
                role_out.append(str(data.get("answer") if isinstance(data, dict) else reply)[:3000])
                break
            tname = str(data.get("tool", ""))
            targs = data.get("args") or {}
            if tname == "agent_team":
                role_out.append("(nested teams are not allowed)")
                break
            if tname not in tools:
                feedback = f"TOOL_ERROR: unknown tool '{tname}'. Available: {', '.join(tools)}"
            else:
                print(f"{GRAY}[{role} | {tname}] {json.dumps(targs)[:160]}{RESET}")
                try:
                    result = _clip(str(tools[tname]["run"](targs, cfg, auto_yes)))
                except Exception as exc:  # noqa: BLE001
                    result = f"ERROR in {tname}: {exc}"
                feedback = f"TOOL_RESULT for {tname}:\n{result}"
            messages.append({"role": "assistant", "content": reply})
            messages.append({"role": "user", "content": feedback})
        findings.append(f"### {role} specialist\n" + ("\n".join(role_out) or "(no output)"))
    log_session("TEAM done")
    return "TEAM REPORT:\n\n" + "\n\n".join(findings)


# ---------------------------------------------------------------- plugins

def load_plugins():
    tools = dict(BUILTINS)
    errors = []
    if PLUGIN_DIR.is_dir():
        for path in sorted(PLUGIN_DIR.glob("*.py")):
            if path.name.startswith("_"):
                continue
            try:
                spec = importlib.util.spec_from_file_location(f"jx_{path.stem}", path)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                tool = dict(getattr(module, "TOOL"))
                for key in ("name", "description", "args"):
                    if key not in tool:
                        raise ValueError(f"missing '{key}'")
                if tool["name"] in tools:
                    raise ValueError(f"duplicate '{tool['name']}'")
                tool["run"] = module.run
                tools[tool["name"]] = tool
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{path.name}: {exc}")
    return tools, errors


# ---------------------------------------------------------------- auth

def auth_gate(cfg, assume_authorized=False):
    if cfg.get("authorized_at") or assume_authorized:
        return True
    print(
        f"{BOLD}Authorization confirmation (one time){RESET}\n"
        "Jarvis-X executes real commands and attacks real targets — only on\n"
        "systems you own or have written permission to test.\n"
    )
    if input("Type exactly: I CONFIRM\n> ").strip() != "I CONFIRM":
        print(f"{RED}Not confirmed. Exiting.{RESET}")
        return False
    cfg["authorized_at"] = datetime.now(timezone.utc).isoformat()
    save_config(cfg)
    log_session(f"authorization recorded {cfg['authorized_at']}")
    print(f"{GREEN}Confirmed and saved.{RESET}\n")
    return True


# ---------------------------------------------------------------- agent

def tools_block(tools):
    lines = []
    for name, tool in tools.items():
        args = ", ".join(f'"{k}": <{v}>' for k, v in tool["args"].items())
        lines.append(f"- {name}: {tool['description']}\n  args: {{{args}}}\n  example: {json.dumps(tool.get('example', {}))}")
    return "\n".join(lines)


def agent_loop(cfg, query, tools, auto_yes, model=None):
    model = model or pick_model(cfg, query)
    log_session(f"QUERY model={model} {query!r}")
    messages = [
        {"role": "system", "content": SYSTEM_PREAMBLE + "\n\nTools:\n" + tools_block(tools)},
        {"role": "user", "content": query},
    ]
    for _ in range(int(cfg["max_turns"])):
        spinner = Spinner(f"Jarvis-X thinking [{model}]")
        spinner.start()
        try:
            reply = ollama_chat(cfg, messages, model)
        except urllib.error.HTTPError as exc:
            spinner.stop()
            body = exc.read().decode("utf-8", errors="replace")[:500]
            if exc.code == 404:
                return f"{RED}Model '{model}' not found. Fix: ollama pull {model}{RESET}"
            if "memory" in body.lower():
                return (f"{RED}Model '{model}' does not fit in RAM.{RESET}\n"
                        f"Switch: jarvis-x model fast   (or pull a smaller model)")
            return f"{RED}Ollama HTTP {exc.code}: {body}{RESET}"
        except (urllib.error.URLError, OSError):
            spinner.stop()
            return (f"{RED}Cannot reach Ollama.{RESET} Try: sudo systemctl start ollama")
        spinner.stop()

        data = extract_json(reply)
        if data is None or "tool" not in data:
            answer = data.get("answer") if isinstance(data, dict) else reply
            log_session(f"ANSWER {answer!r}")
            return answer

        tool_name = str(data.get("tool", ""))
        tool_args = data.get("args") or {}
        if tool_name == "agent_team":
            print(f"{GRAY}[agent team deployed]{RESET}")
            feedback = run_team(cfg, tool_args, tools, auto_yes)
        elif tool_name not in tools:
            feedback = f"TOOL_ERROR: unknown tool '{tool_name}'. Available: {', '.join(tools)}"
        else:
            print(f"{GRAY}[jarvis-x | {tool_name}] {json.dumps(tool_args)[:200]}{RESET}")
            try:
                result = _clip(str(tools[tool_name]["run"](tool_args, cfg, auto_yes)))
            except Exception as exc:  # noqa: BLE001
                result = f"ERROR in {tool_name}: {exc}"
            feedback = f"TOOL_RESULT for {tool_name}:\n{result}"
        messages.append({"role": "assistant", "content": reply})
        messages.append({"role": "user", "content": feedback})
    return f"{YELLOW}Stopped after {cfg['max_turns']} turns — ask me to continue.{RESET}"


# ---------------------------------------------------------------- voice

def speak(text, lang):
    text = " ".join(str(text).split())[:600]
    if text and shutil.which("espeak-ng"):
        subprocess.run(["espeak-ng", f"-v{lang}", "-s", "135", text],
                       timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def mic_visible():
    return bool(subprocess.run("arecord -l 2>/dev/null", shell=True,
                               capture_output=True, text=True).stdout.strip())


def mic_level():
    """Record 1s and return RMS level (0 = silence, -1 = mic broken)."""
    import struct
    try:
        proc = subprocess.run(
            ["arecord", "-q", "-d", "1", "-r", "16000", "-c", "1",
             "-f", "S16_LE", "-t", "raw"],
            capture_output=True, timeout=15)
        data = proc.stdout
        if len(data) < 3200:
            return -1
        n = len(data) // 2
        samples = struct.unpack(f"<{n}h", data[:n * 2])
        return (sum(s * s for s in samples) / n) ** 0.5
    except Exception:  # noqa: BLE001
        return -1


def listen_utterance(vmodel, silence_timeout=20):
    """Live continuous listening: streams the mic through Vosk, shows what it
    hears in real time, and returns the utterance once the user stops talking
    (1.2s of silence). Returns '' if nobody spoke within silence_timeout."""
    from vosk import KaldiRecognizer

    rec = KaldiRecognizer(vmodel, 16000)
    rec.SetWords(False)
    proc = subprocess.Popen(
        ["arecord", "-q", "-r", "16000", "-c", "1", "-f", "S16_LE", "-t", "raw"],
        stdout=subprocess.PIPE)
    text, partial = "", ""
    last_change = time.monotonic()
    started = time.monotonic()
    try:
        while True:
            data = proc.stdout.read(2000)
            if not data:
                break
            if rec.AcceptWaveform(data):
                piece = json.loads(rec.Result()).get("text", "")
                if piece:
                    text = piece
                    last_change = time.monotonic()
            new_partial = json.loads(rec.PartialResult()).get("partial", "")
            if new_partial != partial:
                partial = new_partial
                last_change = time.monotonic()
                if partial:
                    sys.stderr.write(f"\r\U0001F3A4 {partial[:70]}  ")
                    sys.stderr.flush()
            had_speech = bool(text or partial)
            if had_speech and time.monotonic() - last_change > 1.2:
                break
            if not had_speech and time.monotonic() - started > silence_timeout:
                break
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
    sys.stderr.write("\r\x1b[K")
    sys.stderr.flush()
    return (text or partial).strip()


EXIT_WORDS = {"exit", "quit", "bye", "stop", "τελος", "τέλος", "σταματα", "σταμάτα", "αντιο", "αντίο"}


def cmd_voice(cfg, args, tools):
    if not auth_gate(cfg, args.assume_authorized):
        return 1
    if not VOICE_MODEL_DIR.is_dir():
        print(f"{RED}Voice model missing — run: bash install-x.sh{RESET}")
        return 1
    if not mic_visible():
        print(f"{RED}ΔΕΝ βλέπω μικρόφωνο στο Kali (arecord -l είναι κενό).{RESET}")
        print("Bare metal: σύνδεσε ένα. Σε VM:")
        print("  VirtualBox: Settings -> Audio -> Enable Audio (Host driver WASAPI),")
        print("              μετά στο Kali: sudo apt install -y pulseaudio && pulseaudio --start")
        print("  VMware: VM Settings -> Sound Card -> Connect + pick host microphone")
        return 1
    from vosk import Model, SetLogLevel
    SetLogLevel(-1)
    vmodel = Model(str(VOICE_MODEL_DIR))
    lang = cfg.get("voice_lang", "el")
    print(f"{GRAY}Έλεγχος μικροφώνου (1s)...{RESET}")
    level = mic_level()
    if level == -1:
        print(f"{YELLOW}! Το mic υπάρχει αλλά δεν μπόρεσα να ηχογραφήσω (alsa/pulseaudio).{RESET}")
    elif level < 15:
        print(f"{YELLOW}! Το mic υπάρχει αλλά η ένταση είναι σχεδόν μηδέν (level={level:.0f}).")
        print("  Έλεγξε: pavucontrol -> Input Devices -> unmute + ανέβα volume.{RESET}")
    else:
        print(f"{GREEN}✓ Mic ζωντανό (level={level:.0f}).{RESET}")
    print(f"{BOLD}===== JARVIS-X VOICE ONLINE — LIVE ====={RESET}")
    print(f"{GRAY}Μίλα ελεύθερα — θα δεις ζωντανά τι ακούει. Παύση 1.2s = τέλος πρότασης.")
    print(f"Πες 'τέλος' για έξοδο. Εντολές τρέχουν αυτόματα, όλα καταγράφονται.{RESET}\n")
    speak("Τζαρβις Χ ονλάιν. Σας ακούω." if lang == "el" else "Jarvis X online. I am listening.", lang)
    empty_streak = 0
    while True:
        print(f"{YELLOW}🎙  ΜΙΛΑ ΕΛΕΥΘΕΡΑ...{RESET}", flush=True)
        try:
            text = listen_utterance(vmodel)
        except OSError as exc:
            print(f"{RED}Mic error: {exc}{RESET}\nCheck: arecord -l")
            return 1
        if not text:
            empty_streak += 1
            if empty_streak == 2:
                print(f"{GRAY}(δύο κενές ακροάσεις — αν το mic δεν σε πιάνει, δοκίμασε:")
                print(f" arecord -d 3 test.wav && aplay test.wav  για να ακούσεις τον εαυτό σου){RESET}")
            continue
        empty_streak = 0
        print(f"{GREEN}you>{RESET} {text}")
        if text.lower().strip(" .!?") in EXIT_WORDS:
            bye = "Αντίο. Εδώ είμαι." if lang == "el" else "Goodbye."
            print(f"{CYAN}JARVIS-X:{RESET} {bye}")
            speak(bye, lang)
            return 0
        print(f"{GRAY}[jarvis-X εργάζεται — μπορεί να τρέξει εντολές/tools]{RESET}")
        reply = agent_loop(cfg, text, tools, auto_yes=True)
        print(f"{CYAN}JARVIS-X:{RESET} {reply}\n")
        speak(reply, lang)


# ---------------------------------------------------------------- commands

def cmd_doctor(cfg, _args):
    ok = True

    def check(label, passed, hint=""):
        nonlocal ok
        mark = f"{GREEN}✓{RESET}" if passed else f"{RED}✗{RESET}"
        print(f"  {mark} {label}" + (f"{GRAY} — {hint}{RESET}" if hint and not passed else ""))
        if not passed:
            ok = False

    print(f"{BOLD}jarvis-x doctor{RESET}")
    check("python3 >= 3.9", sys.version_info >= (3, 9))
    try:
        models = ollama_models(cfg)
        check("ollama reachable", True)
        print(f"    {GRAY}models: {', '.join(models) or '(none)'}{RESET}")
        for label, name in (("chat model", cfg["chat_model"]), ("coder model", cfg["coder_model"])):
            check(f"{label} present ({name})", name in models, f"ollama pull {name}")
    except Exception:  # noqa: BLE001
        check("ollama reachable", False, "sudo systemctl start ollama")
    tools, errors = load_plugins()
    check(f"tools loaded ({len(tools)})", not errors)
    for err in errors:
        print(f"    {RED}{err}{RESET}")
    check("voice model installed", VOICE_MODEL_DIR.is_dir(), "bash install-x.sh")
    check("microphone visible", bool(subprocess.run("arecord -l 2>/dev/null", shell=True,
          capture_output=True, text=True).stdout.strip()), "plug a mic / VM audio passthrough")
    check("authorization recorded", bool(cfg.get("authorized_at")), "run any command once and confirm")
    print(f"\n  {'All good.' if ok else f'{RED}Fix the ✗ items above.{RESET}'}")
    return 0 if ok else 1


def cmd_chat(cfg, args, tools):
    if not auth_gate(cfg, args.assume_authorized):
        return 1
    print(f"{BOLD}Jarvis-X chat{RESET} {GRAY}(fast/heavy routing: {cfg['routing']}){RESET}")
    print(f"{GRAY}/tools /model fast|heavy|<name> /exit{RESET}\n")
    while True:
        try:
            line = input(f"{GREEN}you>{RESET} ").strip()
        except (KeyboardInterrupt, EOFError):
            return 0
        if not line:
            continue
        if line == "/exit":
            return 0
        if line == "/tools":
            for name, tool in tools.items():
                print(f"  {BOLD}{name}{RESET}: {tool['description']}")
            continue
        if line.startswith("/model "):
            val = line.split(None, 1)[1].strip()
            cfg["routing"] = "off"
            cfg["chat_model"] = {"chat": cfg["chat_model"], "code": cfg["coder_model"]}.get(val, val)
            save_config(cfg)
            print(f"{GRAY}chat model -> {cfg['chat_model']}{RESET}")
            continue
        reply = agent_loop(cfg, line, tools, args.yes)
        print(f"{CYAN}JARVIS-X:{RESET} {reply}\n")


def cmd_skill_install(cfg, args):
    url = args.git_url
    if not re.fullmatch(r"https://[a-zA-Z0-9./_.-]+", url):
        print(f"{RED}ERROR: invalid GitHub URL{RESET}")
        return 1
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        proc = subprocess.run(["git", "clone", "--depth", "1", url, tmp],
                              capture_output=True, text=True, timeout=300)
        if proc.returncode != 0:
            print(f"{RED}clone failed:{RESET} {(proc.stderr or proc.stdout)[:300]}")
            return 1
        candidates = [p for p in sorted(Path(tmp).rglob("*.py"))
                      if p.name != "__init__.py" and "TOOL" in p.read_text(encoding="utf-8", errors="replace")[:2000]
                      and "def run(" in p.read_text(encoding="utf-8", errors="replace")]
        if not candidates:
            print("No Jarvis-X skills (files with TOOL + run()) found in that repo.")
            return 1
        print(f"Found {len(candidates)} skill file(s):")
        for p in candidates:
            print(f"  - {p.name}")
        print(f"{YELLOW}WARNING: skills are Python code from the internet — review them"
              f" before use. They will be copied into {PLUGIN_DIR}{RESET}")
        if input("Install? [y/N] ").strip().lower() not in ("y", "yes"):
            return 0
        PLUGIN_DIR.mkdir(parents=True, exist_ok=True)
        copied = 0
        for p in candidates:
            dest = PLUGIN_DIR / p.name
            if dest.exists():
                print(f"  {YELLOW}skip (exists): {p.name}{RESET}")
                continue
            shutil.copy(p, dest)
            copied += 1
        tools, errors = load_plugins()
        print(f"Installed {copied} skill(s). Tools now: {len(tools)}"
              + (f" — {len(errors)} broken (run: jarvis-x tools)" if errors else ""))
    log_session(f"SKILL_INSTALL {url} ({copied} files)")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="jarvis-x", description="Jarvis-X — voice hacking & coding agent")
    parser.add_argument("--version", action="version", version="jarvis-x 1.0.0")
    sub = parser.add_subparsers(dest="command")

    p_ask = sub.add_parser("ask", help="one task")
    p_ask.add_argument("query")
    p_ask.add_argument("-y", "--yes", action="store_true")
    p_ask.add_argument("-m", "--model")
    p_ask.add_argument("--assume-authorized", action="store_true")

    p_chat = sub.add_parser("chat", help="text chat with tools")
    p_chat.add_argument("-y", "--yes", action="store_true")
    p_chat.add_argument("--assume-authorized", action="store_true")

    sub.add_parser("tools", help="list tools/skills")
    sub.add_parser("doctor", help="health check")

    p_skill = sub.add_parser("skill-install", help="import skills from a GitHub repo")
    p_skill.add_argument("git_url", help="https GitHub URL containing skill .py files")

    p_voice = sub.add_parser("voice", help="talk to Jarvis-X")
    p_voice.add_argument("--assume-authorized", action="store_true")

    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    cfg = load_config()
    if args.command == "doctor":
        return cmd_doctor(cfg, args)
    if args.command == "tools":
        tools, errors = load_plugins()
        for name, tool in tools.items():
            print(f"  {BOLD}{name}{RESET}: {tool['description']}")
        for err in errors:
            print(f"  {RED}{err}{RESET}")
        return 0
    if args.command == "skill-install":
        return cmd_skill_install(cfg, args)
    tools, errors = load_plugins()
    if args.command == "ask":
        if not auth_gate(cfg, args.assume_authorized):
            return 1
        print(f"{CYAN}JARVIS-X:{RESET} {agent_loop(cfg, args.query, tools, args.yes, args.model)}")
        return 0
    if args.command == "chat":
        return cmd_chat(cfg, args, tools)
    if args.command == "voice":
        return cmd_voice(cfg, args, tools)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print(f"\n{GRAY}interrupted{RESET}")
        sys.exit(130)
