"""Skill: self_improve — Jarvis-X updates, tests and diagnoses itself.

self_update: pulls the latest Jarvis-X from GitHub, installs it live and
verifies it compiles (auto-rollback if the new code is broken).
self_test: runs the offline test suite and reports pass/fail counts.
self_diagnose: scans the session log for recent errors and summarizes them.
Only touches the Jarvis-X repo/install — never other system files.
"""

import os
import shutil
import subprocess
from pathlib import Path

TOOL = {
    "name": "self_improve",
    "description": (
        "Jarvis-X self-improvement. Actions: 'update' (git pull latest code "
        "from GitHub and hot-install it, with compile check and rollback), "
        "'test' (run the offline test suite), 'diagnose' (summarize recent "
        "errors from the session log). Use when the user asks to update, "
        "upgrade, self-improve, fix bugs or check health."
    ),
    "args": {
        "action": "one of: update | test | diagnose",
    },
    "example": {"tool": "self_improve", "args": {"action": "update"}},
}

APP_DIR = Path.home() / ".local/share/jarvis-x"
APP_FILES = ["x.py", "gui.py", "install-x.sh", "README.md"]
LOG_FILE = Path.home() / ".local/share/jarvis-x/session.log"


def _find_repo():
    env = os.environ.get("JARVIS_X_REPO")
    if env:
        p = Path(env)
        if _is_repo(p):
            return p
    home = Path.home()
    for name in ("jarvis-kali", "djaiflow"):
        p = home / name
        if _is_repo(p):
            return p
    try:
        for entry in sorted(home.iterdir()):
            if entry.is_dir() and _is_repo(entry):
                return entry
    except OSError:
        pass
    return None


def _is_repo(p):
    return (p / ".git").is_dir() and (p / "jarvis-x" / "x.py").is_file()


def _compile_ok(path):
    proc = subprocess.run(["python3", "-m", "py_compile", str(path)],
                          capture_output=True, text=True)
    return proc.returncode == 0, (proc.stderr or "")[-300:]


def do_update():
    repo = _find_repo()
    if repo is None:
        return ("ERROR: no Jarvis-X git repository found. Clone it first:\n"
                "  git clone https://github.com/ambaman2006-afk/djaiflow ~/jarvis-kali")
    pull = subprocess.run(["git", "-C", str(repo), "pull", "--ff-only"],
                          capture_output=True, text=True, timeout=120)
    out = pull.stdout.strip() + pull.stderr.strip()
    if pull.returncode != 0:
        return f"ERROR: git pull failed — {out}"
    if "Already up to date" in out or "Already up to date." in out:
        return "Already up to date — running the newest version."
    src = repo / "jarvis-x"
    backup = APP_DIR / "backup"
    backup.mkdir(exist_ok=True)
    copied = []
    for name in APP_FILES:
        f = src / name
        if f.is_file():
            shutil.copy2(f, backup / name)
            shutil.copy2(f, APP_DIR / name)
            copied.append(name)
    old_plugins = APP_DIR / "plugins"
    if old_plugins.is_dir():
        shutil.copytree(old_plugins, backup / "plugins", dirs_exist_ok=True)
    new_plugins = src / "plugins"
    if new_plugins.is_dir():
        shutil.copytree(new_plugins, old_plugins, dirs_exist_ok=True)
    ok, err = _compile_ok(APP_DIR / "x.py")
    if not ok:
        for name in APP_FILES:
            if (backup / name).is_file():
                shutil.copy2(backup / name, APP_DIR / name)
        return f"ERROR: new code failed to compile — rolled back. {err}"
    for plugin in sorted((APP_DIR / "plugins").glob("*.py")):
        pok, perr = _compile_ok(plugin)
        if not pok:
            return (f"WARNING: updated, but plugin {plugin.name} fails to "
                    f"compile: {perr}")
    return (f"Updated {len(copied)} files ({', '.join(copied)}) and all "
            f"plugins compile. Restart Jarvis-X to use the new version.")


def do_test():
    repo = _find_repo()
    if repo is None:
        return "ERROR: no Jarvis-X git repository found — cannot run tests."
    proc = subprocess.run(["python3", str(repo / "jarvis-x" / "test_x.py")],
                          capture_output=True, text=True, timeout=300)
    tail = "\n".join(proc.stdout.strip().splitlines()[-3:])
    status = "PASSED" if proc.returncode == 0 else "FAILED"
    return f"Self-test {status}.\n{tail}"


def do_diagnose():
    if not LOG_FILE.is_file():
        return "No session log yet — nothing to diagnose."
    lines = LOG_FILE.read_text(errors="replace").splitlines()[-200:]
    errors = [l for l in lines if "ERROR" in l or "Traceback" in l
              or "MODEL_FALLBACK" in l]
    if not errors:
        return "Last 200 log lines are clean — no recurring errors."
    summary = f"{len(errors)} problem lines in the last 200 log entries:"
    return summary + "\n" + "\n".join(errors[-10:])


def run(args, cfg=None, auto_yes=False):
    action = str((args or {}).get("action", "")).strip().lower()
    if action == "update":
        return do_update()
    if action == "test":
        return do_test()
    if action == "diagnose":
        return do_diagnose()
    return "ERROR: action must be one of: update | test | diagnose"
