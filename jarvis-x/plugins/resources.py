"""Skill: resources — the best security/hacking resources on GitHub, curated.

The agent can recommend and clone these into ~/tools/ for deeper knowledge.
"""

import subprocess
from pathlib import Path

TOOL = {
    "name": "resources",
    "description": (
        "Curated list of the best security knowledge repos on GitHub (cheat "
        "sheets, payloads, wordlists, AI pentest frameworks). action='list' to "
        "see them; action='clone' with 'name' to git clone one into ~/tools/."
    ),
    "args": {
        "action": "'list' or 'clone'",
        "name": "for clone: repo name from the list (e.g. 'hacktricks')",
    },
    "example": {"tool": "resources", "args": {"action": "list"}},
}

RESOURCES = [
    ("hacktricks", "https://github.com/HackTricks-wiki/hacktricks", 12981,
     "13k★ — the encyclopedia: technique + command for EVERY service/platform"),
    ("payloadsallthethings", "https://github.com/swisskyrepo/PayloadsAllTheThings", 83582,
     "83k★ — payloads & bypasses for every web vuln class (SQLi, XSS, SSTI...)"),
    ("seclists", "https://github.com/danielmiessler/SecLists", 75368,
     "75k★ — THE wordlist collection (also via apt: seclists)"),
    ("pentestgpt", "https://github.com/GreyDGL/PentestGPT", 16934,
     "17k★ — LLM-powered pentesting agent framework (reference/ideas)"),
    ("hacking-cheatsheets", "https://github.com/Ilias1988/Hacking-Cheatsheets", 753,
     "753★ — comprehensive pentest cheatsheets collection"),
    ("gtfobins", "https://github.com/GTFOBins/gtfobins", 0,
     "sudo/SUID Linux privilege escalation tricks (site: gtfobins.github.io)"),
    ("lolbas", "https://github.com/LOLBAS-Project/LOLBAS", 0,
     "Living-off-the-land Windows binaries (site: lolbas-project.github.io)"),
]


def run(args, cfg, auto_yes):
    action = str(args.get("action", "list")).strip().lower()
    name = str(args.get("name", "")).strip().lower()

    if action == "clone":
        hit = next((r for r in RESOURCES if r[0] == name), None)
        if hit is None:
            return f"ERROR: unknown resource {name!r}. List them with action='list'."
        url = hit[1]
        dest = str(Path.home() / "tools" / hit[0])
        proc = subprocess.run(["git", "clone", "--depth", "1", url, dest],
                              capture_output=True, text=True, timeout=600)
        ok = proc.returncode == 0
        return (f"clone {'succeeded' if ok else 'FAILED'} -> {dest}\n"
                f"{(proc.stdout or proc.stderr)[:800]}")

    lines = ["Best security knowledge repos (curated for Jarvis-X):\n"]
    for rname, url, stars, desc in RESOURCES:
        star_txt = f"{stars}★" if stars else "classic"
        lines.append(f"- {rname} ({star_txt}): {desc}\n    {url}")
    lines.append("\nClone one into ~/tools/ with: action='clone', name='<name>'")
    return "\n".join(lines)
