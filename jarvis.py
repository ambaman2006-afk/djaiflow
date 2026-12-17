#!/usr/bin/env python3
"""Jarvis-Kali — a local AI agent for Kali Linux, powered by Ollama.

Zero third-party dependencies: Python 3.9+ standard library only.

Features
  - Chat with any local Ollama model (default: your uncensored 27B, coder fallback)
  - Agent mode: the model can run shell commands, read and write files (with your approval)
  - Skills/plugins: drop a .py file in plugins/ and it becomes a tool the agent can use
  - Session logging for full audit of every command the agent runs
  - `jarvis doctor` health check

Safety model
  - Every shell command and file write requires your approval unless you pass --yes
  - First run requires you to confirm you only test systems you own or are authorized to test
"""

import argparse
import importlib.util
import itertools
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

APP_NAME = "jarvis-kali"
APP_HOME = Path(os.environ.get("JARVIS_HOME", str(Path.home() / ".local/share" / APP_NAME)))
CONFIG_DIR = Path(os.environ.get("JARVIS_CONFIG_HOME", str(Path.home() / ".config" / APP_NAME)))
CONFIG_FILE = CONFIG_DIR / "config.json"
LOG_FILE = APP_HOME / "session.log"
PLUGIN_DIR = Path(__file__).resolve().parent / "plugins"

DEFAULT_CONFIG = {
    "model": os.environ.get(
        "JARVIS_MODEL", "orcarouter/Qwen3.8-27B-Uncensored:latest"
    ),
    "fallback_model": "qwen3-coder:latest",
    "ollama_url": os.environ.get("JARVIS_OLLAMA_URL", "http://localhost:11434"),
    "max_turns": 12,
    "shell_timeout": 300,
    "request_timeout": 3600,
    "auto_approve": False,
    "authorized_at": None,
}

YELLOW = "\033[93m"
CYAN = "\033[96m"
GREEN = "\033[92m"
RED = "\033[91m"
GRAY = "\033[90m"
BOLD = "\033[1m"
RESET = "\033[0m"

SYSTEM_PREAMBLE = (
    "You are Jarvis, a cybersecurity and coding assistant running locally on the user's "
    "own Kali Linux machine. You help with authorized security testing, system "
    "administration, and software development. The user confirms they only test systems "
    "they own or have explicit written permission to test; refuse requests that would "
    "target systems without authorization.\n\n"
    "You can use tools. Reply with EXACTLY one JSON object and nothing else:\n"
    '  {"tool": "<tool-name>", "args": { ... }}   to call a tool\n'
    '  {"answer": "<your reply>"}                 to reply directly\n'
    "Never wrap the JSON in markdown fences or add text outside it. After each tool "
    "result you receive, continue: either call another tool or give the final answer. "
    "Prefer the built-in shell tool for anything available on the system; use "
    "specialized tools when their description matches better."
)


# --------------------------------------------------------------------------
# config / logging
# --------------------------------------------------------------------------

def load_config():
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if CONFIG_FILE.exists():
        try:
            cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            cfg = {}
    else:
        cfg = {}
    merged = dict(DEFAULT_CONFIG)
    merged.update({k: v for k, v in cfg.items() if v is not None})
    return merged


def save_config(cfg):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")


def log_session(entry):
    try:
        APP_HOME.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with LOG_FILE.open("a", encoding="utf-8") as fh:
            fh.write(f"[{stamp}] {entry}\n")
    except OSError:
        pass


# --------------------------------------------------------------------------
# ollama http client (stdlib only)
# --------------------------------------------------------------------------

def http_json(url, payload=None, timeout=600):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST" if data is not None else "GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def ollama_error_hint(err):
    return (
        f"{RED}Cannot reach Ollama at {err}{RESET}\n"
        f"Is it running? Try:\n"
        f"  ollama serve                     (or: sudo systemctl start ollama)\n"
        f"  ollama list                      (see your models)\n"
        f"  jarvis model <name>              (pick a model you have)\n"
    )


def ollama_chat(cfg, messages, model=None):
    url = cfg["ollama_url"].rstrip("/") + "/api/chat"
    payload = {"model": model or cfg["model"], "messages": messages, "stream": False}
    timeout = int(cfg.get("request_timeout", 3600))
    return http_json(url, payload, timeout=timeout)["message"]["content"]


def ollama_models(cfg):
    url = cfg["ollama_url"].rstrip("/") + "/api/tags"
    return [m["name"] for m in http_json(url, None, timeout=10).get("models", [])]


# --------------------------------------------------------------------------
# thinking spinner — the model can take minutes on CPU; show it's alive
# --------------------------------------------------------------------------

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
            secs = int(time.monotonic() - start)
            frame = next(self.FRAMES)
            sys.stderr.write(f"\r{GRAY}{frame} {self.label} — {secs}s{RESET}\x1b[K")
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


# --------------------------------------------------------------------------
# json extraction (models sometimes add prose or code fences)
# --------------------------------------------------------------------------

def extract_json(text):
    t = text.strip()
    if t.startswith("```"):
        t = t.strip("`").lstrip()
        if t[:4].lower() == "json":
            t = t[4:]
    start = t.find("{")
    if start == -1:
        return None
    depth = 0
    in_str = False
    esc = False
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
                    return json.loads(t[start : i + 1])
                except json.JSONDecodeError:
                    return None
    return None


# --------------------------------------------------------------------------
# built-in tools
# --------------------------------------------------------------------------

def _clip(text, limit=4000):
    text = text or ""
    if len(text) <= limit:
        return text
    cut = len(text) - limit
    return (
        text[: limit // 2]
        + f"\n...[output clipped: {cut} characters hidden]...\n"
        + text[-limit // 2 :]
    )


def confirm(prompt, auto_yes):
    if auto_yes:
        return True
    try:
        answer = input(f"{YELLOW}{prompt} [y/N] {RESET}").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return answer in ("y", "yes")


def tool_shell(args, cfg, auto_yes):
    command = str(args.get("command", "")).strip()
    if not command:
        return "ERROR: 'command' argument is required."
    if not confirm(f"Run command: {command!r}", auto_yes):
        return "User declined to run this command."
    try:
        proc = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=int(cfg["shell_timeout"]),
        )
    except subprocess.TimeoutExpired:
        return f"ERROR: command timed out after {cfg['shell_timeout']}s."
    out = f"exit code: {proc.returncode}\nstdout:\n{_clip(proc.stdout)}"
    if proc.stderr:
        out += f"\nstderr:\n{_clip(proc.stderr)}"
    log_session(f"SHELL rc={proc.returncode} cmd={command!r}")
    return out


def tool_read_file(args, cfg, auto_yes):
    path = Path(args.get("path", "")).expanduser()
    if not path.is_file():
        return f"ERROR: no such file: {path}"
    try:
        content = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return f"ERROR: {exc}"
    log_session(f"READ_FILE {path}")
    return f"file: {path} ({path.stat().st_size} bytes)\n{_clip(content)}"


def tool_write_file(args, cfg, auto_yes):
    raw_path = str(args.get("path", "")).strip()
    if not raw_path:
        return "ERROR: 'path' argument is required."
    path = Path(raw_path).expanduser()
    content = str(args.get("content", ""))
    preview = content if len(content) <= 400 else content[:400] + "..."
    if not confirm(f"Write {len(content)} chars to {path}?\n--- preview ---\n{preview}", auto_yes):
        return "User declined the file write."
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    except OSError as exc:
        return f"ERROR: {exc}"
    log_session(f"WRITE_FILE {path} ({len(content)} chars)")
    return f"wrote {len(content)} chars to {path}"


BUILTINS = {
    "shell": {
        "description": (
            "Run a shell command on the local Kali machine and return its output. "
            "Use for every system task: scans, code execution, package installs, "
            "file inspection, anything available in the terminal."
        ),
        "args": {
            "command": "the shell command to run, e.g. 'nmap -sV 127.0.0.1'"
        },
        "example": {"tool": "shell", "args": {"command": "whoami && uname -a"}},
        "run": tool_shell,
    },
    "read_file": {
        "description": "Read a text file from the local machine.",
        "args": {"path": "absolute or ~-relative file path"},
        "example": {"tool": "read_file", "args": {"path": "~/scan-results.txt"}},
        "run": tool_read_file,
    },
    "write_file": {
        "description": "Create or overwrite a text file on the local machine.",
        "args": {"path": "file path", "content": "full text to write"},
        "example": {"tool": "write_file", "args": {"path": "~/report.md", "content": "# Findings\n"}},
        "run": tool_write_file,
    },
}


# --------------------------------------------------------------------------
# plugin (skill) loader
# --------------------------------------------------------------------------

def plugin_template(name="my_skill"):
    return f'''TOOL = {{
    "name": "{name}",
    "description": "Describe what this skill does so the agent knows when to use it.",
    "args": {{"input": "describe each argument"}},
    "example": {{"tool": "{name}", "args": {{"input": "example"}}}},
}}


def run(args, cfg, auto_yes):
    return "Skill result for: " + str(args)
'''


def load_plugins():
    tools = dict(BUILTINS)
    if not PLUGIN_DIR.is_dir():
        return tools, []
    errors = []
    for path in sorted(PLUGIN_DIR.glob("*.py")):
        if path.name.startswith("_"):
            continue
        try:
            spec = importlib.util.spec_from_file_location(f"jarvis_plugin_{path.stem}", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            tool = getattr(module, "TOOL")
            for key in ("name", "description", "args"):
                if key not in tool:
                    raise ValueError(f"TOOL is missing '{key}'")
            if not callable(getattr(module, "run")):
                raise ValueError("plugin has no run() function")
            if tool["name"] in tools:
                raise ValueError(f"duplicate tool name '{tool['name']}'")
            tool = dict(tool)
            tool["run"] = module.run
            tools[tool["name"]] = tool
        except Exception as exc:  # noqa: BLE001 — one bad plugin must not kill the app
            errors.append(f"{path.name}: {exc}")
    return tools, errors


def run_plugin(tool, args, cfg, auto_yes):
    try:
        return _clip(str(tool["run"](args, cfg, auto_yes)))
    except Exception as exc:  # noqa: BLE001
        return f"ERROR in tool {tool['name']}: {exc}"


# --------------------------------------------------------------------------
# authorization gate
# --------------------------------------------------------------------------

def auth_gate(cfg, assume_authorized=False):
    if cfg.get("authorized_at") or assume_authorized:
        return True
    print(
        f"{BOLD}Authorization confirmation (one time){RESET}\n"
        "This agent can execute real commands on this machine and against targets\n"
        "you point it at. You confirm that you will only use it on systems you own\n"
        "or have explicit written permission to test.\n"
    )
    answer = input("Type exactly: I CONFIRM\n> ").strip()
    if answer != "I CONFIRM":
        print(f"{RED}Not confirmed. Exiting.{RESET}")
        return False
    cfg["authorized_at"] = datetime.now(timezone.utc).isoformat()
    save_config(cfg)
    log_session(f"authorization recorded at {cfg['authorized_at']}")
    print(f"{GREEN}Confirmed and saved.{RESET}\n")
    return True


# --------------------------------------------------------------------------
# agent loop
# --------------------------------------------------------------------------

def tools_block(tools):
    lines = []
    for name, tool in tools.items():
        args = ", ".join(f'"{k}": <{v}>' for k, v in tool["args"].items())
        example = json.dumps(tool.get("example", {"tool": name, "args": {}}))
        lines.append(f"- {name}: {tool['description']}\n  args: {{{args}}}\n  example: {example}")
    return "\n".join(lines)


def agent_loop(cfg, query, tools, auto_yes, model=None):
    messages = [
        {"role": "system", "content": SYSTEM_PREAMBLE + "\n\nAvailable tools:\n" + tools_block(tools)},
        {"role": "user", "content": query},
    ]
    log_session(f"QUERY {query!r}")
    for _ in range(int(cfg["max_turns"])):
        spinner = Spinner(
            f"Jarvis is thinking (model: {model or cfg['model']}) — big models can need minutes"
        )
        spinner.start()
        try:
            reply = ollama_chat(cfg, messages, model=model)
        except urllib.error.HTTPError as exc:
            spinner.stop()
            body = exc.read().decode("utf-8", errors="replace")[:500]
            if exc.code == 404:
                return (
                    f"{RED}Model '{model or cfg['model']}' not found in Ollama.{RESET}\n"
                    f"See what you have: ollama list\n"
                    f"Then set it: jarvis model <name>"
                )
            if "memory" in body.lower() or "out of memory" in body.lower():
                return (
                    f"{RED}The model does not fit in this machine's memory.{RESET}\n"
                    f"Ollama said: {body}\n"
                    f"Options:\n"
                    f"  jarvis model qwen3-coder:latest          (switch model)\n"
                    f"  ollama pull <smaller-model>              (smaller quant/size)\n"
                    f"  close other apps, or run on a machine with more RAM/GPU"
                )
            return f"{RED}Ollama HTTP {exc.code}: {body}{RESET}"
        except TimeoutError:
            spinner.stop()
            return (
                f"{RED}Ollama did not answer in time.{RESET}\n"
                f"The model may be too big for this machine. Check: ollama ps\n"
                f"Or switch: jarvis model <smaller-model>"
            )
        except urllib.error.URLError as exc:
            spinner.stop()
            if isinstance(exc.reason, TimeoutError):
                return (
                    f"{RED}Ollama did not answer in time.{RESET}\n"
                    f"The model may be too big for this machine. Check: ollama ps\n"
                    f"Or switch: jarvis model <smaller-model>"
                )
            return ollama_error_hint(cfg["ollama_url"])
        except (urllib.error.URLError, OSError):
            spinner.stop()
            return ollama_error_hint(cfg["ollama_url"])
        spinner.stop()

        data = extract_json(reply)
        if data is None or "tool" not in data:
            answer = data.get("answer") if isinstance(data, dict) else reply
            log_session(f"ANSWER {answer!r}")
            return answer

        tool_name = str(data.get("tool", ""))
        tool_args = data.get("args") or {}
        if tool_name not in tools:
            feedback = f"TOOL_ERROR: unknown tool '{tool_name}'. Available: {', '.join(tools)}"
        else:
            tool = tools[tool_name]
            print(f"{GRAY}[jarvis] using tool: {tool_name} {json.dumps(tool_args)}{RESET}")
            if tool_name in BUILTINS:
                result = tool["run"](tool_args, cfg, auto_yes)
            else:
                result = run_plugin(tool, tool_args, cfg, auto_yes)
            print(f"{GRAY}[jarvis] tool finished.{RESET}")
            feedback = f"TOOL_RESULT for {tool_name}:\n{result}"

        messages.append({"role": "assistant", "content": reply})
        messages.append({"role": "user", "content": feedback})

    return (
        f"{YELLOW}Stopped after {cfg['max_turns']} tool turns "
        "(max_turns in config). Ask me to continue if needed.{RESET}"
    )


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------

def cmd_doctor(cfg, _args):
    ok = True

    def check(label, passed, hint=""):
        nonlocal ok
        mark = f"{GREEN}✓{RESET}" if passed else f"{RED}✗{RESET}"
        print(f"  {mark} {label}" + (f"{GRAY} — {hint}{RESET}" if hint and not passed else ""))
        if not passed:
            ok = False

    print(f"{BOLD}jarvis doctor{RESET}")
    check(f"python3 >= 3.9 ({sys.version.split()[0]})", sys.version_info >= (3, 9))
    try:
        models = ollama_models(cfg)
        check(f"ollama reachable at {cfg['ollama_url']}", True)
        print(f"    {GRAY}models: {', '.join(models) or '(none — run: ollama pull <model>)'}{RESET}")
        if models:
            check(f"default model present ({cfg['model']})", cfg["model"] in models,
                  f"run: jarvis model <name>  (fallback: {cfg['fallback_model']})")
        check("at least one model downloaded", bool(models), "run: ollama pull <model>")
    except Exception:  # noqa: BLE001
        check(f"ollama reachable at {cfg['ollama_url']}", False,
              "run: ollama serve  (or: sudo systemctl start ollama)")
    tools, errors = load_plugins()
    check(f"tools loaded ({len(tools)} total: 3 built-in + {len(tools) - len(BUILTINS)} skills)", not errors)
    for err in errors:
        print(f"    {RED}skill error: {err}{RESET}")
    check("authorization recorded", bool(cfg.get("authorized_at")),
          "run any jarvis command once and confirm, or: jarvis authorize")
    print(f"\n  {'All good.' if ok else f'{RED}Fix the ✗ items above.{RESET}'}")
    return 0 if ok else 1


def cmd_ask(cfg, args, tools):
    if not auth_gate(cfg, args.assume_authorized):
        return 1
    answer = agent_loop(cfg, args.query, tools, args.yes, model=args.model)
    print(f"{CYAN}JARVIS:{RESET} {answer}")
    return 0


def cmd_chat(cfg, args, tools):
    if not auth_gate(cfg, args.assume_authorized):
        return 1
    print(f"{BOLD}Jarvis chat — model: {args.model or cfg['model']}{RESET}")
    print(f"{GRAY}Type your message. Commands: /tools /model <name> /exit{RESET}\n")
    while True:
        try:
            line = input(f"{GREEN}you>{RESET} ").strip()
        except (KeyboardInterrupt, EOFError):
            print()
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
            args.model = line.split(None, 1)[1].strip()
            print(f"{GRAY}model -> {args.model}{RESET}")
            continue
        answer = agent_loop(cfg, line, tools, args.yes, model=args.model)
        print(f"{CYAN}JARVIS:{RESET} {answer}\n")


def cmd_tools(_cfg, _args):
    tools, errors = load_plugins()
    for name, tool in tools.items():
        src = "built-in" if name in BUILTINS else "skill"
        print(f"  {BOLD}{name}{RESET} ({src})\n    {tool['description']}")
    for err in errors:
        print(f"  {RED}broken skill: {err}{RESET}")
    print(
        f"\n{GRAY}Add your own: put a .py file in {PLUGIN_DIR} "
        f"(copy any skill as a template; skeleton: jarvis skill-new my_skill){RESET}"
    )
    return 0


def cmd_models(cfg, _args):
    try:
        for name in ollama_models(cfg):
            print(f"  {name}")
    except Exception:  # noqa: BLE001
        print(ollama_error_hint(cfg["ollama_url"]))
        return 1
    return 0


def cmd_model(cfg, args):
    cfg["model"] = args.name
    save_config(cfg)
    print(f"default model -> {args.name}")
    return 0


def cmd_authorize(cfg, _args):
    if cfg.get("authorized_at"):
        print(f"already authorized at {cfg['authorized_at']}")
        return 0
    return 0 if auth_gate(cfg) else 1


def cmd_skill_new(_cfg, args):
    PLUGIN_DIR.mkdir(parents=True, exist_ok=True)
    path = PLUGIN_DIR / f"{args.name}.py"
    if path.exists():
        print(f"{RED}{path} already exists{RESET}")
        return 1
    path.write_text(plugin_template(args.name), encoding="utf-8")
    print(f"skill created: {path}\nEdit TOOL and run(), then check with: jarvis tools")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="jarvis", description="Jarvis-Kali — local AI agent (Ollama)")
    parser.add_argument("--version", action="version", version="jarvis-kali 1.1.0")
    sub = parser.add_subparsers(dest="command")

    p_ask = sub.add_parser("ask", help="ask one question / give one task")
    p_ask.add_argument("query")
    p_ask.add_argument("-y", "--yes", action="store_true", help="auto-approve tool actions")
    p_ask.add_argument("-m", "--model", help="model override for this run")
    p_ask.add_argument("--assume-authorized", action="store_true",
                       help="skip the authorization prompt (for scripts/labs)")

    p_chat = sub.add_parser("chat", help="multi-turn chat with tools")
    p_chat.add_argument("-y", "--yes", action="store_true")
    p_chat.add_argument("-m", "--model")
    p_chat.add_argument("--assume-authorized", action="store_true")

    sub.add_parser("tools", help="list tools and skills")
    sub.add_parser("models", help="list models available in Ollama")

    p_model = sub.add_parser("model", help="set the default model")
    p_model.add_argument("name")

    sub.add_parser("doctor", help="health check")
    sub.add_parser("authorize", help="record the authorization confirmation")
    p_skill = sub.add_parser("skill-new", help="create a new skill plugin")
    p_skill.add_argument("name")

    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0

    cfg = load_config()
    if args.command == "doctor":
        return cmd_doctor(cfg, args)
    if args.command == "models":
        return cmd_models(cfg, args)
    if args.command == "model":
        return cmd_model(cfg, args)
    if args.command == "authorize":
        return cmd_authorize(cfg, args)
    if args.command == "skill-new":
        return cmd_skill_new(cfg, args)
    if args.command == "tools":
        return cmd_tools(cfg, args)

    tools, errors = load_plugins()
    if errors:
        for err in errors:
            print(f"{RED}skill error: {err}{RESET}", file=sys.stderr)
    if args.command == "ask":
        return cmd_ask(cfg, args, tools)
    if args.command == "chat":
        return cmd_chat(cfg, args, tools)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print(f"\n{GRAY}interrupted{RESET}")
        sys.exit(130)
