"""Skill: nmap_scan — run an Nmap scan against a target you are authorized to test."""

import shutil
import subprocess

TOOL = {
    "name": "nmap_scan",
    "description": (
        "Run an Nmap port scan and return the result. Use when the user asks to "
        "scan ports, discover services, or fingerprint a host they are authorized "
        "to test. The built-in shell tool can also do this; use this skill for "
        "cleaner default output."
    ),
    "args": {
        "target": "IP address or hostname to scan (must be authorized)",
        "ports": "optional port spec, e.g. '1-1000' or '80,443,8080'",
        "extra_flags": "optional extra nmap flags, e.g. '-sV -O'",
    },
    "example": {"tool": "nmap_scan", "args": {"target": "127.0.0.1", "ports": "1-1000"}},
}


def run(args, cfg, auto_yes):
    if shutil.which("nmap") is None:
        return "ERROR: nmap is not installed. Run: sudo apt install -y nmap"
    target = str(args.get("target", "")).strip()
    if not target:
        return "ERROR: 'target' argument is required."
    cmd = ["nmap"]
    ports = str(args.get("ports", "")).strip()
    if ports:
        cmd += ["-p", ports]
    extra = str(args.get("extra_flags", "")).strip()
    if extra:
        cmd += extra.split()
    cmd += ["--", target]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=600
        )
    except subprocess.TimeoutExpired:
        return "ERROR: nmap timed out after 600s."
    out = proc.stdout or ""
    if proc.stderr:
        out += "\nstderr:\n" + proc.stderr
    return f"$ {' '.join(cmd)}\n{out}"
