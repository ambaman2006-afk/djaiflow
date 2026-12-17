"""Skill: tor_tools — Tor privacy & anonymity toolkit for Kali Linux.

Actions:
  install  — installs Tor + Tor Browser (torbrowser-launcher) via apt
  launch   — opens Tor Browser
  status   — shows whether the tor service is running
  ip       — shows your public IP as seen through Tor (anonymity check)

Privacy tooling only. Use responsibly and within the law.
"""

import shutil
import subprocess

TOOL = {
    "name": "tor_tools",
    "description": (
        "Tor anonymity toolkit. Actions: 'install' (apt install tor + Tor "
        "Browser), 'launch' (open Tor Browser), 'status' (is tor service "
        "running), 'ip' (your public IP as seen through Tor — proves Tor "
        "works). Use for privacy, anonymous browsing and OPSEC."
    ),
    "args": {
        "action": "one of: install | launch | status | ip",
    },
    "example": {"tool": "tor_tools", "args": {"action": "ip"}},
}


def _run(cmd, timeout=120):
    proc = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                          timeout=timeout)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def do_install():
    code, out = _run("sudo -n apt-get install -y tor torbrowser-launcher 2>&1 || "
                     "echo NEED_PASSWORD", timeout=600)
    if "NEED_PASSWORD" in out:
        return ("Tor needs your sudo password, so run this once in a terminal:\n"
                "  sudo apt install -y tor torbrowser-launcher\n"
                "After that 'launch' and 'ip' work from here.")
    if code == 0:
        return "Tor + Tor Browser installed. Say 'launch Tor Browser' to open it."
    return f"ERROR: apt install failed — {out[-400:]}"


def do_launch():
    if not shutil.which("torbrowser-launcher"):
        return "Tor Browser is not installed yet. Ask me: 'install Tor'."
    subprocess.Popen(["torbrowser-launcher"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
    return "Tor Browser is opening — first launch may download updates."


def do_status():
    code, out = _run("systemctl is-active tor 2>/dev/null")
    if out == "active":
        code2, out2 = _run("ss -ltn 2>/dev/null | grep -q 127.0.0.1:9050 && echo up")
        if "up" in out2:
            return "tor service: RUNNING — SOCKS proxy live on 127.0.0.1:9050."
        return "tor service: active, but port 9050 not listening yet (still booting?)."
    return (f"tor service: NOT running ({out or 'inactive'}).\n"
            "Start it: sudo systemctl start tor")


def do_ip():
    if not shutil.which("torsocks"):
        return "torsocks missing — install first: sudo apt install -y tor torsocks"
    code, out = _run("torsocks curl -s --max-time 60 "
                     "https://check.torproject.org/api/ip", timeout=90)
    if code != 0 or not out:
        return ("ERROR: could not reach the check service through Tor. "
                "Is tor running? Ask me: 'Tor status'.")
    try:
        import json
        data = json.loads(out)
        ok = "YES" if data.get("IsTor") else "NO — traffic did NOT go through Tor"
        return f"Exit IP: {data.get('IP')} — Tor in use: {ok}"
    except (ValueError, AttributeError):
        return f"ERROR: unexpected response — {out[-300:]}"


def run(args, cfg=None, auto_yes=False):
    action = str((args or {}).get("action", "")).strip().lower()
    if action == "install":
        return do_install()
    if action == "launch":
        return do_launch()
    if action == "status":
        return do_status()
    if action == "ip":
        return do_ip()
    return "ERROR: action must be one of: install | launch | status | ip"
