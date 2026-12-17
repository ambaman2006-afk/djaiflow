"""Skill: sys_info — snapshot of the local machine (OS, kernel, CPU, memory, disk)."""

import platform
import subprocess

TOOL = {
    "name": "sys_info",
    "description": (
        "Return a quick snapshot of this machine: OS, kernel, CPU, memory, disk "
        "usage, and network interfaces. Safe to run automatically."
    ),
    "args": {},
    "example": {"tool": "sys_info", "args": {}},
}


def run(args, cfg, auto_yes):
    lines = [
        f"system     : {platform.system()} {platform.release()} ({platform.machine()})",
        f"distro     : {_cmd('cat /etc/os-release | head -2') or 'unknown'}",
        f"cpu        : {platform.processor() or 'unknown'} x {os_cpu()} cores",
        f"memory     : {_cmd('free -h | head -2')}",
        f"disk       : {_cmd('df -h / | tail -1')}",
        f"interfaces : {_cmd('ip -brief address show 2>/dev/null || ifconfig 2>/dev/null | head -20')}",
    ]
    return "\n".join(lines)


def os_cpu():
    try:
        import os
        return str(os.cpu_count())
    except Exception:  # noqa: BLE001
        return "?"


def _cmd(cmd):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True,
                              timeout=10).stdout.strip()
    except Exception:  # noqa: BLE001
        return ""
