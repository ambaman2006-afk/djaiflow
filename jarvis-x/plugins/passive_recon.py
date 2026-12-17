"""Skill: passive_recon — passive OSINT reconnaissance on a domain or IP.

Only passive lookups (whois, DNS, reverse DNS, MX). Nothing is probed,
scanned or contacted beyond public directories — safe and legal.

Actions (args):
  target   — domain or IP (required)
  action   — all (default) | whois | dns | reverse
"""

import subprocess

TOOL = {
    "name": "passive_recon",
    "description": (
        "Passive OSINT recon on a domain or IP: whois registration data, DNS "
        "records (A/AAAA/MX/NS/TXT), reverse DNS. 100% passive — no packets "
        "to the target, safe for any target. Use before any authorized test."
    ),
    "args": {
        "target": "domain or IP, e.g. 'example.com'",
        "action": "all (default) | whois | dns | reverse",
    },
    "example": {"tool": "passive_recon", "args": {"target": "example.com"}},
}


def _sh(cmd, timeout=60):
    try:
        proc = subprocess.run(cmd, shell=True, capture_output=True,
                              text=True, timeout=timeout)
        out = (proc.stdout + proc.stderr).strip()
        return out[:3000] if out else "(no output)"
    except subprocess.TimeoutExpired:
        return "(timeout)"
    except OSError as exc:
        return f"(error: {exc})"


def _safe_target(t):
    t = str(t).strip()
    if not t or any(c in t for c in ";|&$`><\\\n"):
        return None
    return t[:200]


def run(args, cfg=None, auto_yes=False):
    args = args or {}
    target = _safe_target(args.get("target", ""))
    if target is None:
        return "ERROR: invalid target"
    action = str(args.get("action", "all")).strip().lower()
    parts = []
    if action in ("all", "whois"):
        if subprocess.run("command -v whois", shell=True,
                          capture_output=True).returncode == 0:
            out = _sh(f"whois {target} | grep -viE 'comment|#|^$' | head -40")
            parts.append(f"WHOIS\n{out}")
        else:
            parts.append("WHOIS\n  (whois not installed — sudo apt install -y whois)")
    if action in ("all", "dns"):
        if not subprocess.run("command -v dig", shell=True,
                              capture_output=True).returncode == 0:
            parts.append("DNS\n  (dig not installed — sudo apt install -y dnsutils)")
        else:
            sections = []
            for rtype in ("A", "AAAA", "MX", "NS", "TXT"):
                out = _sh(f"dig +short {rtype} {target}", timeout=30)
                sections.append(f"  {rtype}: " + (out if out != "(no output)" else "—"))
            parts.append("DNS\n" + "\n".join(sections))
    if action in ("all", "reverse"):
        if subprocess.run("command -v dig", shell=True,
                          capture_output=True).returncode == 0:
            out = _sh(f"dig +short -x {target}", timeout=30)
            parts.append(f"REVERSE DNS\n  {out}")
        else:
            parts.append("REVERSE DNS\n  (dig not installed)")
    if not parts:
        return "ERROR: action must be one of: all | whois | dns | reverse"
    return f"Passive recon for {target}:\n\n" + "\n\n".join(parts)
