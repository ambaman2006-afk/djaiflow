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
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import wave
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
    "quick_model": "qwen3:1.7b",
    "stt_engine": "vosk",
    "stt_whisper_model": "base",
    "ollama_url": "http://localhost:11434",
    "routing": "auto",
    "max_turns": 12,
    "shell_timeout": 300,
    "request_timeout": 3600,
    "voice_lang": "el",
    "tts_engine": "auto",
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

THINK_RE = re.compile(re.escape("<") + "think" + re.escape(">") +
                      ".*?" + re.escape("<") + "/think" + re.escape(">"),
                      re.S)


def strip_think(text):
    """Remove Qwen3 internal-thinking blocks from a reply."""
    return THINK_RE.sub("", str(text)).strip()


NO_THINK_NOTE = (
    "\n\nAnswer directly and immediately. Do NOT write internal reasoning, "
    "do NOT emit any thinking tags; give only the final reply. (/no_think)"
)

SYSTEM_LIGHT = (
    "You are Jarvis, a friendly, sharp assistant on the user's Kali Linux "
    "machine. Answer in the user's language, briefly and naturally, like a "
    "real assistant. You cannot run tools in this mode; if the request needs "
    "tools, code or scans, say you will switch to the heavy brain." + NO_THINK_NOTE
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

OLD_CONFIG_FILE = Path.home() / ".config" / "jarvis-kali" / "config.json"


def load_config():
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    migrated = False
    if not CONFIG_FILE.exists() and OLD_CONFIG_FILE.exists():
        try:
            CONFIG_FILE.write_text(OLD_CONFIG_FILE.read_text(encoding="utf-8"), encoding="utf-8")
            migrated = True
        except OSError:
            pass
    cfg = {}
    if CONFIG_FILE.exists():
        try:
            cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            cfg = {}
    merged = dict(DEFAULT_CONFIG)
    merged.update({k: v for k, v in cfg.items() if v is not None})
    for stale in ("turbo_model", "fast_model", "heavy_model"):
        merged.pop(stale, None)
    if migrated:
        try:
            save_config(merged)
        except OSError:
            pass
    return merged


def save_config(cfg):
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    persist = {k: v for k, v in cfg.items() if not k.startswith("_")}
    CONFIG_FILE.write_text(json.dumps(persist, indent=2) + "\n", encoding="utf-8")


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


def with_available(cfg):
    """Fetch the model list once per session so routing can avoid 404s."""
    try:
        cfg["_avail"] = ollama_models(cfg)
    except Exception:  # noqa: BLE001
        cfg["_avail"] = None
    return cfg


def _fallback_model(cfg, missing):
    """Best model that actually exists, when the chosen one 404s."""
    avail = cfg.get("_avail") or []
    for name in (cfg.get("chat_model"), cfg.get("coder_model"), cfg.get("quick_model")):
        if name and name != missing and name in avail:
            return name
    for name in avail:
        if name != missing:
            return name
    return None


def pick_model(cfg, query):
    avail = cfg.get("_avail")

    def have(name):
        return avail is None or name in avail

    chat = cfg.get("chat_model")
    coder = cfg.get("coder_model")
    quick = cfg.get("quick_model")
    if cfg.get("routing") == "off":
        return coder if have(coder) else chat
    if HEAVY_HINTS.search(query) or len(query) > 90:
        return coder if have(coder) else chat
    if quick and have(quick):
        return quick
    return chat if have(chat) else coder


def quick_answer(query, cfg=None):
    """Instant local answers for common questions — no model round-trip.
    Returns None when the query needs the agent."""
    q = query.lower().strip()
    if len(q) > 60 or HEAVY_HINTS.search(q):
        return None

    def has(*words):
        return any(w in q for w in words)

    now = time.localtime()
    if has("τι ώρα", "τι ωρα", "what time", "η ώρα"):
        return time.strftime("Είναι %H:%M.")
    if has("ημερομην", "what date", "σήμερα ποια", "ποια μερα"):
        days_el = ["Δευτέρα", "Τρίτη", "Τετάρτη", "Πέμπτη", "Παρασκευή", "Σάββατο", "Κυριακή"]
        return f"Σήμερα είναι {days_el[now.tm_wday]} {now.tm_mday:02d}/{now.tm_mon:02d}/{now.tm_year}."
    if re.search(r"\bip\b|διεύθυνσ|address", q) and has("μου", "my", "έχω", "εχει", "εχω", "το"):
        out = subprocess.run("hostname -I 2>/dev/null", shell=True,
                             capture_output=True, text=True).stdout.split()
        if out:
            return f"Η IP σου είναι {out[0]}."
        return "Δεν βρήκα διεύθυνση IP."
    if has("μνημη", "μνήμη", "ram", "μνήμης"):
        out = subprocess.run("free -h | awk 'NR==2{print $2, $7}'", shell=True,
                             capture_output=True, text=True).stdout.split()
        if len(out) == 2:
            return f"Μνήμη: {out[0]} συνολικά, {out[1]} διαθέσιμα."
    if has("μπαταρ", "battery"):
        cap = Path("/sys/class/power_supply/BAT0/capacity")
        if cap.is_file():
            return f"Μπαταρία στο {cap.read_text().strip()} τοις εκατό."
        return "Δεν εντόπισα μπαταρία — φαίνεται πως είσαι σε σταθερό τροφοδοτικό."
    if has("uptime", "πόσο ανοιχτ", "ποσο ανοιχτ"):
        out = subprocess.run("uptime -p 2>/dev/null", shell=True,
                             capture_output=True, text=True).stdout.strip()
        if out:
            return out.capitalize() + "."
    return None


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
    if model == cfg.get("quick_model"):
        system_prompt = SYSTEM_LIGHT
    else:
        system_prompt = (SYSTEM_PREAMBLE + "\n\nTools:\n" + tools_block(tools)
                         + NO_THINK_NOTE)
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": query},
    ]
    for _ in range(int(cfg["max_turns"])):
        spinner = Spinner(f"Jarvis thinking [{model}]")
        spinner.start()
        try:
            reply = ollama_chat(cfg, messages, model)
        except urllib.error.HTTPError as exc:
            spinner.stop()
            body = exc.read().decode("utf-8", errors="replace")[:500]
            if exc.code == 404:
                fallback = _fallback_model(cfg, model)
                if fallback and fallback != model:
                    log_session(f"MODEL_FALLBACK {model} -> {fallback}")
                    print(f"{YELLOW}[model '{model}' missing — switching to '{fallback}']{RESET}")
                    model = fallback
                    continue
                avail = cfg.get("_avail") or []
                listing = ", ".join(avail) if avail else "(ollama has no models)"
                return (f"{RED}Model '{model}' not found.{RESET}\n"
                        f"Available: {listing}\nFix: ollama pull {model}")
            if "memory" in body.lower():
                return (f"{RED}Model '{model}' does not fit in RAM.{RESET}\n"
                        f"Switch: jarvis-x model fast   (or pull a smaller model)")
            return f"{RED}Ollama HTTP {exc.code}: {body}{RESET}"
        except (urllib.error.URLError, OSError):
            spinner.stop()
            return (f"{RED}Cannot reach Ollama.{RESET} Try: sudo systemctl start ollama")
        spinner.stop()

        reply = strip_think(reply)
        data = extract_json(reply)
        if data is None or "tool" not in data:
            answer = data.get("answer") if isinstance(data, dict) else reply
            answer = strip_think(answer)
            if not str(answer).strip() and model == cfg.get("quick_model"):
                big = cfg.get("chat_model") if cfg.get("chat_model") != model else cfg.get("coder_model")
                if big and big != model:
                    log_session(f"EMPTY_ANSWER {model} -> retry with {big}")
                    print(f"{GRAY}[quick model came back empty — handing over to {big}]{RESET}")
                    return agent_loop(cfg, query, tools, auto_yes, model=big)
            if not str(answer).strip():
                answer = "Δεν έλαβα απάντηση από το μοντέλο — ξαναρώτα ή πρόσθεσε λεπτομέρειες."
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

def greeting(lang):
    hour = datetime.now().hour
    if lang == "el":
        part = "Καλημέρα" if 5 <= hour < 12 else "Καλησπέρα" if hour < 18 else "Καληνύχτα"
        return f"{part}, κύριε. Ο Τζαρβις Χ είναι έτοιμος. Σας ακούω."
    part = "Good morning" if 5 <= hour < 12 else "Good afternoon" if hour < 18 else "Good evening"
    return f"{part}, sir. Jarvis X is ready. I am listening."


TTS_ENGINE = "auto"


def _piper_model():
    directory = APP_HOME / "piper-voice"
    if directory.is_dir():
        found = sorted(directory.glob("*.onnx"))
        if found:
            return found[0]
    return None


def _speak_piper(text):
    model = _piper_model()
    if model is None:
        return False
    piper = shutil.which("piper")
    if piper is None:
        local = Path.home() / ".local/bin/piper"
        if local.is_file():
            piper = str(local)
        else:
            return False
    player = shutil.which("aplay") or shutil.which("paplay")
    if player is None:
        return False
    wav = APP_HOME / "tts-tmp.wav"
    try:
        proc = subprocess.run(
            [piper, "--model", str(model), "--output_file", str(wav)],
            input=text.encode("utf-8"), capture_output=True, timeout=180)
        if proc.returncode != 0 or not wav.is_file():
            return False
        subprocess.run([player, "-q", str(wav)], timeout=180,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:  # noqa: BLE001
        return False


def speak(text, lang):
    text = " ".join(str(text).split())[:600]
    if not text:
        return
    if TTS_ENGINE in ("auto", "piper") and lang == "el" and _speak_piper(text):
        return
    if shutil.which("espeak-ng"):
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
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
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


def _rms(data):
    if len(data) < 3200:
        return 0.0
    n = len(data) // 2
    samples = struct.unpack(f"<{n}h", data[:n * 2])
    return (sum(s * s for s in samples) / n) ** 0.5


def record_utterance(wav_path, silence_timeout=20, max_len=30, threshold=110, on_level=None):
    """Record from the mic with voice-activity detection: captures while the
    user speaks, stops 1.2s after they go quiet. Returns True if speech was
    captured (and writes a 16kHz mono WAV), False if the mic stayed silent."""
    proc = subprocess.Popen(
        ["arecord", "-q", "-r", "16000", "-c", "1", "-f", "S16_LE", "-t", "raw"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    frames = []
    speech = False
    start = time.monotonic()
    last_sound = start
    err_out = ""
    try:
        while True:
            data = proc.stdout.read(3200)
            if not data:
                break
            level = _rms(data)
            if on_level:
                on_level(level)
            now = time.monotonic()
            if level > threshold:
                speech = True
                last_sound = now
            if speech:
                frames.append(data)
                if now - last_sound > 1.2:
                    break
                if now - start > max_len:
                    break
            elif now - start > silence_timeout:
                break
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
        try:
            err_out = (proc.stderr.read() or b"").decode(errors="replace").strip()[-200:]
        except Exception:  # noqa: BLE001
            err_out = ""
    if not frames:
        if proc.returncode not in (0, None, -15, -2):
            raise OSError(f"arecord failed (rc={proc.returncode}): {err_out or 'no output'}")
        return False
    wav_path = Path(wav_path)
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"".join(frames))
    return True


WHISPER_FILES = ("model.bin", "config.json", "tokenizer.json",
                 "vocabulary.txt", "preprocessor_config.json")
WHISPER_MIN_MODEL_BIN = 50 * 1024 * 1024  # corrupted partial downloads break ctranslate2


def whisper_local_dir(name):
    """Existing local copy of the whisper model, if complete."""
    d = APP_HOME / "whisper-models" / name
    model_bin = d / "model.bin"
    if model_bin.is_file() and model_bin.stat().st_size >= WHISPER_MIN_MODEL_BIN:
        return d
    return None


def _whisper_hf_cache_dir(name):
    """Reuse a model already downloaded by huggingface_hub, if any."""
    cache = Path.home() / ".cache" / "huggingface" / "hub"
    pattern = f"models--Systran--faster-whisper-{name}"
    for snap in sorted((cache / pattern / "snapshots").glob("*") if (cache / pattern).is_dir() else []):
        if (snap / "model.bin").is_file() and (snap / "model.bin").stat().st_size >= WHISPER_MIN_MODEL_BIN:
            return snap
    return None


def download_whisper_model(name):
    """Download the whisper model directly (full files, no HF hub SDK,
    no token, no rate-limit warnings)."""
    d = APP_HOME / "whisper-models" / name
    d.mkdir(parents=True, exist_ok=True)
    for fname in WHISPER_FILES:
        dest = d / fname
        if dest.is_file() and dest.stat().st_size > 0:
            continue
        url = (f"https://huggingface.co/Systran/faster-whisper-{name}"
               f"/resolve/main/{fname}")
        tmp = dest.with_name(dest.name + ".part")
        print(f"{GRAY}   downloading {fname} ...{RESET}", flush=True)
        proc = subprocess.run(["curl", "-fL", "--retry", "3", "--retry-delay", "2",
                               "-o", str(tmp), url],
                              capture_output=True, text=True, timeout=1800)
        if proc.returncode != 0 or not tmp.is_file() or tmp.stat().st_size == 0:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"download failed for {fname}")
        if fname == "model.bin" and tmp.stat().st_size < WHISPER_MIN_MODEL_BIN:
            tmp.unlink(missing_ok=True)
            raise RuntimeError("model.bin downloaded incomplete — retry later")
        tmp.replace(dest)
    return d


def _whisper_model_arg(cfg):
    name = cfg.get("stt_whisper_model", "small")
    local = whisper_local_dir(name) or _whisper_hf_cache_dir(name)
    if local is not None:
        return str(local), None
    try:
        return str(download_whisper_model(name)), None
    except Exception as exc:  # noqa: BLE001
        return name, str(exc)


def stt_transcribe(wav_path, cfg, vmodel=None):
    """Transcribe a WAV with the configured engine. Returns (text, error)."""
    engine = cfg.get("stt_engine", "vosk")
    try:
        if engine == "whisper":
            from faster_whisper import WhisperModel
            model_arg, dl_err = _whisper_model_arg(cfg)
            if dl_err:
                return "", (f"whisper model unavailable ({dl_err}). "
                            "Fix your connection and try again, or switch: jarvis stt vosk")
            try:
                model = WhisperModel(model_arg, device="cpu", compute_type="int8")
            except TypeError:
                model = WhisperModel(model_arg)
            lang = cfg.get("voice_lang") or None
            segments, _ = model.transcribe(wav_path, language=lang)
            return " ".join(seg.text for seg in segments).strip(), None
        if vmodel is None:
            return "", "vosk model not loaded"
        if vmodel is None:
            return "", "vosk model not loaded"
        from vosk import KaldiRecognizer
        rec = KaldiRecognizer(vmodel, 16000)
        rec.SetWords(False)
        text = ""
        with wave.open(str(wav_path), "rb") as wf:
            while True:
                data = wf.readframes(2000)
                if not data:
                    break
                if rec.AcceptWaveform(data):
                    piece = json.loads(rec.Result()).get("text", "")
                    if piece:
                        text = piece
        text = json.loads(rec.FinalResult()).get("text", "") or text
        return text.strip(), None
    except Exception as exc:  # noqa: BLE001
        return "", str(exc)


def cmd_voice(cfg, args, tools):
    if not auth_gate(cfg, args.assume_authorized):
        return 1
    engine = cfg.get("stt_engine", "vosk")
    if engine == "whisper":
        if importlib.util.find_spec("faster_whisper") is None:
            print(f"{RED}stt_engine=whisper αλλά το faster-whisper δεν είναι εγκατεστημένο.{RESET}")
            print("Εγκατάσταση: bash install-x.sh whisper")
            return 1
    if not mic_visible():
        print(f"{RED}ΔΕΝ βλέπω μικρόφωνο στο Kali (arecord -l είναι κενό).{RESET}")
        print("Bare metal: σύνδεσε ένα. Σε VM:")
        print("  VirtualBox: Settings -> Audio -> Enable Audio (Host driver WASAPI),")
        print("              μετά στο Kali: sudo apt install -y pulseaudio && pulseaudio --start")
        print("  VMware: VM Settings -> Sound Card -> Connect + pick host microphone")
        return 1
    vmodel = None
    if engine == "vosk":
        if not VOICE_MODEL_DIR.is_dir():
            print(f"{RED}Voice model missing — run: bash install-x.sh{RESET}")
            return 1
        try:
            from vosk import Model, SetLogLevel
        except ImportError:
            print(f"{RED}Το πακέτο vosk λείπει. Εγκατάσταση: bash install-x.sh{RESET}")
            return 1
        SetLogLevel(-1)
        vmodel = Model(str(VOICE_MODEL_DIR))
    lang = cfg.get("voice_lang", "el")
    print(f"{GRAY}Έλεγχος μικροφώνου (1s)...{RESET}")
    level = mic_level()
    mic_threshold = 80
    if level == -1:
        print(f"{YELLOW}! Το mic υπάρχει αλλά δεν μπόρεσα να ηχογραφήσω (alsa/pulseaudio).{RESET}")
    elif level < 15:
        print(f"{YELLOW}! Το mic υπάρχει αλλά η ένταση είναι σχεδόν μηδέν (level={level:.0f}).")
        print("  Έλεγξε: pavucontrol -> Input Devices -> unmute + ανέβα volume.{RESET}")
    else:
        mic_threshold = max(45, int(level * 2.5))
        print(f"{GREEN}✓ Mic ζωντανό (level={level:.0f}, threshold={mic_threshold}).{RESET}")
    transcript = APP_HOME / "voice-transcript.log"
    transcript.parent.mkdir(parents=True, exist_ok=True)
    print(f"{BOLD}===== JARVIS-X VOICE ONLINE — LIVE ====={RESET}")
    print(f"{GRAY}Μίλα ελεύθερα — παύση 1.2s = τέλος πρότασης. Πες 'τέλος' για έξοδο.")
    print(f"Ό,τι λες γράφεται στο {transcript} — τίποτα δεν χάνεται.")
    print("Απλές ερωτήσεις απαντιούνται ΑΜΕΣΩΣ· οι βαριές μπαίνουν σε ουρά και")
    print(f"απαντιούνται μόλις ετοιμαστούν, εσύ συνεχίζεις να μιλάς κανονικά.{RESET}\n")
    hello = greeting(lang)
    print(f"{CYAN}JARVIS-X:{RESET} {hello}\n")
    speak(hello, lang)

    qlock = threading.Condition()
    qitems = []
    stop = threading.Event()

    def worker():
        while True:
            with qlock:
                while not qitems:
                    if stop.is_set():
                        return
                    qlock.wait()
                task = qitems.pop(0)
            print(f"{GRAY}[jarvis-X δουλεύει: {task[:70]}]{RESET}")
            try:
                reply = agent_loop(cfg, task, tools, auto_yes=True)
            except Exception as exc:  # noqa: BLE001
                reply = f"Σφάλμα: {exc}"
            stamp = datetime.now().strftime("%H:%M:%S")
            print(f"{CYAN}JARVIS-X {stamp}>{RESET} {reply}\n", flush=True)
            speak(reply, lang)

    worker_t = threading.Thread(target=worker, daemon=True)
    tmp_wav = APP_HOME / "voice-tmp.wav"
    empty_streak = 0
    while True:
        print(f"{YELLOW}🎙  ΜΙΛΑ ΕΛΕΥΘΕΡΑ...{RESET}", flush=True)
        try:
            spoke = record_utterance(
                str(tmp_wav), threshold=mic_threshold,
                on_level=lambda lvl: sys.stderr.write(
                    f"\r🎙 {'█' * min(30, int(lvl / 25)):<30}"))
        except OSError as exc:
            print(f"{RED}Mic error: {exc}{RESET}\nCheck: arecord -l")
            return 1
        sys.stderr.write("\r\x1b[K")
        sys.stderr.flush()
        if not spoke:
            empty_streak += 1
            if empty_streak == 2:
                print(f"{GRAY}(δύο κενές ακροάσεις — αν το mic δεν σε πιάνει, δοκίμασε:")
                print(" arecord -d 3 test.wav && aplay test.wav  για να ακούσεις τον εαυτό σου){RESET}")
            continue
        empty_streak = 0
        text, err = stt_transcribe(str(tmp_wav), cfg, vmodel)
        if err:
            print(f"{RED}STT error: {err}{RESET}")
            continue
        if not text:
            print(f"{GRAY}(δεν κατάλαβα — ξαναπες το){RESET}")
            continue
        print(f"{GREEN}you>{RESET} {text}", flush=True)
        with transcript.open("a", encoding="utf-8") as tf:
            tf.write(f"[{datetime.now().isoformat(timespec='seconds')}] user: {text}\n")
        if text.lower().strip(" .!?") in EXIT_WORDS:
            print(f"{GRAY}(τέλος — περιμένω να τελειώσουν τυχόν εκκρεμείς εργασίες...){RESET}")
            break
        qa = quick_answer(text, cfg)
        if qa:
            with transcript.open("a", encoding="utf-8") as tf:
                tf.write(f"instant: {qa}\n")
            print(f"{CYAN}JARVIS-X:{RESET} {qa}  {GRAY}(instant){RESET}\n")
            speak(qa, lang)
            continue
        with transcript.open("a", encoding="utf-8") as tf:
            tf.write("queued: heavy task\n")
        with qlock:
            qitems.append(text)
            qlock.notify()
        if not worker_t.is_alive():
            worker_t = threading.Thread(target=worker, daemon=True)
            worker_t.start()
    stop.set()
    with qlock:
        qlock.notify_all()
    try:
        worker_t.join()
    except KeyboardInterrupt:
        pass
    bye = "Αντίο. Εδώ είμαι." if lang == "el" else "Goodbye."
    print(f"{CYAN}JARVIS-X:{RESET} {bye}")
    speak(bye, lang)
    return 0


# ---------------------------------------------------------------- commands

def cmd_doctor(cfg, _args):
    ok = True
    warns = []

    def check(label, passed, hint="", warn_only=False):
        nonlocal ok
        mark = f"{GREEN}✓{RESET}" if passed else ("{0}{1}".format(YELLOW, "!") if warn_only else f"{RED}✗{RESET}")
        print(f"  {mark} {label}" + (f"{GRAY} — {hint}{RESET}" if hint and not passed else ""))
        if not passed:
            if warn_only:
                warns.append(label)
            else:
                ok = False

    print(f"{BOLD}jarvis-x doctor{RESET}")
    check("python3 >= 3.9", sys.version_info >= (3, 9))
    try:
        models = ollama_models(cfg)
        check("ollama reachable", True)
        print(f"    {GRAY}models: {', '.join(models) or '(none)'}{RESET}")
        for label, name in (("chat model", cfg["chat_model"]), ("coder model", cfg["coder_model"])):
            check(f"{label} present ({name})", name in models, f"ollama pull {name}")
        check(f"quick model present ({cfg.get('quick_model')})",
              cfg.get("quick_model") in models, "ollama pull " + str(cfg.get("quick_model")),
              warn_only=True)
    except Exception:  # noqa: BLE001
        check("ollama reachable", False, "sudo systemctl start ollama")
    tools, errors = load_plugins()
    check(f"tools loaded ({len(tools)})", not errors)
    for err in errors:
        print(f"    {RED}{err}{RESET}")
    check("voice model installed", VOICE_MODEL_DIR.is_dir(), "bash install-x.sh", warn_only=True)
    check("microphone visible", bool(subprocess.run("arecord -l 2>/dev/null", shell=True,
          capture_output=True, text=True).stdout.strip()), "plug a mic / VM audio passthrough", warn_only=True)
    check("authorization recorded", bool(cfg.get("authorized_at")), "run any command once and confirm")
    print(f"\n  {'All good.' if ok else f'{RED}Fix the ✗ items above.{RESET}'}")
    if warns:
        print(f"  {GRAY}(warnings — voice-only, the rest works: {'; '.join(warns)}){RESET}")
    return 0 if ok else 1


def cmd_models(cfg, _args):
    try:
        models = ollama_models(cfg)
    except Exception as exc:  # noqa: BLE001
        print(f"{RED}Cannot reach Ollama: {exc}{RESET}")
        return 1
    print(f"{BOLD}Ollama models:{RESET}")
    for m in models:
        mark = f"{GREEN}*{RESET}" if m in (cfg.get("chat_model"), cfg.get("coder_model"),
                                           cfg.get("quick_model")) else " "
        print(f"  {mark} {m}")
    print(f"{GRAY}(* = used by Jarvis. Set: jarvis model <name>){RESET}")
    return 0


def cmd_model(cfg, args, _tools):
    name = getattr(args, "name", None)
    if not name:
        print(f"{BOLD}current chat model:{RESET} {cfg['chat_model']}")
        print(f"{BOLD}current coder model:{RESET} {cfg['coder_model']}")
        print("Set with: jarvis model <name>   (list: jarvis models)")
        return 0
    if name in ("fast", "chat"):
        cfg["routing"] = "auto"
    elif name == "heavy":
        cfg["chat_model"] = cfg.get("coder_model", cfg["chat_model"])
        cfg["routing"] = "off"
    else:
        cfg["chat_model"] = name
        cfg["routing"] = "auto"
    save_config(cfg)
    print(f"{GREEN}chat model -> {cfg['chat_model']} (routing: {cfg['routing']}){RESET}")
    return 0


def cmd_fast(cfg, args, _tools):
    name = getattr(args, "name", None)
    if not name:
        print(f"{BOLD}quick model:{RESET} {cfg.get('quick_model')}")
        print("Πηγαίνει σε απλές συζητήσεις — οι βαριές δουλειές πάνε στα δύο μεγάλα.")
        print("Change: jarvis fast <model>   (list: jarvis models)")
        return 0
    if name == "off":
        cfg["quick_model"] = ""
        save_config(cfg)
        print(f"{GREEN}quick model disabled — everything routes to the two big models.{RESET}")
        return 0
    cfg["quick_model"] = name
    save_config(cfg)
    print(f"{GREEN}quick model -> {name}{RESET}")
    if name not in (cfg.get("_avail") or []):
        print(f"{YELLOW}Δεν το βλέπω στο Ollama — τράβηξέ το με: ollama pull {name}{RESET}")
        print(f"{GRAY}(μέχρι να το τραβήξεις, δεν θα χρησιμοποιείται ΚΑΘΟΛΟΥ — ούτε error ούτε καθυστέρηση){RESET}")
    return 0


def cmd_stt(cfg, args, _tools):
    val = getattr(args, "engine", None)
    choices = ("vosk", "whisper-tiny", "whisper-base", "whisper-small", "whisper-medium")
    if not val:
        eng = cfg.get("stt_engine", "vosk")
        model = cfg.get("stt_whisper_model", "base") if eng == "whisper" else ""
        print(f"{BOLD}speech recognition:{RESET} {eng} {model}".rstrip())
        print("Switch: jarvis stt whisper-small|whisper-base|whisper-tiny|vosk")
        return 0
    if val not in choices:
        print(f"Choose one of: {' | '.join(choices)}")
        return 1
    if val == "vosk":
        cfg["stt_engine"] = "vosk"
    else:
        cfg["stt_engine"] = "whisper"
        cfg["stt_whisper_model"] = val.split("-", 1)[1]
    save_config(cfg)
    print(f"{GREEN}speech recognition -> {val}{RESET}")
    if cfg["stt_engine"] == "whisper":
        print(f"{GRAY}(whisper downloads its model on first use and is much better at Greek){RESET}")
    return 0


def cmd_gui(_cfg, _args):
    gui = Path(__file__).resolve().parent / "gui.py"
    if not gui.is_file():
        print(f"{RED}GUI missing — reinstall: bash install.sh{RESET}")
        return 1
    if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        print(f"{RED}Δεν βλέπω γραφικό περιβάλλον (DISPLAY).{RESET}")
        print("Άνοιξε το terminal ΜΕΣΑ στο Kali (όχι SSH) και ξανατρέξε: jarvis gui")
        return 1
    print(f"{GRAY}Jarvis Studio ανοίγει... (κλείνει όταν κλείσεις το παράθυρο){RESET}")
    proc = subprocess.Popen([sys.executable, str(gui)])
    try:
        return proc.wait()
    except KeyboardInterrupt:
        proc.terminate()
        return 0


def cmd_update(cfg, _args):
    tools, errors = load_plugins()
    if errors:
        print(f"{GRAY}(plugin warnings: {len(errors)}){RESET}")
    tool = tools.get("self_improve")
    if tool is None:
        print(f"{RED}self_improve plugin missing — reinstall: bash install.sh{RESET}")
        return 1
    print(f"{BOLD}Jarvis self-update{RESET}")
    print(tool["run"]({"action": "update"}, cfg, True))
    return 0


def cmd_authorize(cfg, args):
    if not auth_gate(cfg, args.assume_authorized):
        return 1
    print(f"{GREEN}Already authorized — recorded in {CONFIG_FILE}{RESET}")
    return 0


def cmd_chat(cfg, args, tools):
    if not auth_gate(cfg, args.assume_authorized):
        return 1
    print(f"{BOLD}Jarvis-X chat{RESET} {GRAY}(fast/heavy routing: {cfg['routing']}){RESET}")
    hello = greeting(cfg.get("voice_lang", "el"))
    print(f"{CYAN}JARVIS-X:{RESET} {hello}\n")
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
    parser.add_argument("--version", action="version", version="Jarvis 3.2 (OpenJarvis — whisper voice)")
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

    sub.add_parser("models", help="list models available in Ollama")
    p_model = sub.add_parser("model", help="set the default chat model")
    p_model.add_argument("name", nargs="?")
    p_auth = sub.add_parser("authorize", help="record the authorization confirmation")
    p_auth.add_argument("-y", "--yes", action="store_true")
    p_auth.add_argument("--assume-authorized", action="store_true")

    sub.add_parser("update", help="update Jarvis from GitHub and hot-install it")
    sub.add_parser("gui", help="open the Jarvis Studio window")
    p_fast = sub.add_parser("fast", help="show or set the quick model (jarvis fast <name>, or: jarvis fast off)")
    p_fast.add_argument("name", nargs="?")

    p_stt = sub.add_parser("stt", help="show or switch the speech engine (jarvis stt whisper-small)")
    p_stt.add_argument("engine", nargs="?")

    args = parser.parse_args(argv)
    if getattr(args, "yes", False):
        args.assume_authorized = True
    if not args.command:
        parser.print_help()
        return 0
    cfg = load_config()
    global TTS_ENGINE
    TTS_ENGINE = cfg.get("tts_engine", "auto")
    if args.command in ("ask", "chat", "voice"):
        with_available(cfg)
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
    if args.command == "models":
        return cmd_models(cfg, args)
    if args.command == "model":
        return cmd_model(cfg, args, tools)
    if args.command == "authorize":
        return cmd_authorize(cfg, args)
    if args.command == "update":
        return cmd_update(cfg, args)
    if args.command == "gui":
        return cmd_gui(cfg, args)
    if args.command == "fast":
        return cmd_fast(cfg, args, tools)
    if args.command == "stt":
        return cmd_stt(cfg, args, tools)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print(f"\n{GRAY}interrupted{RESET}")
        sys.exit(130)
