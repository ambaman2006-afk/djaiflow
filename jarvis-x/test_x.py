"""Offline test suite for Jarvis-X (no Ollama needed). Run: python3 test_x.py"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # repo root
sys.path.insert(0, str(ROOT))
import tests.mock_ollama as mock  # noqa: E402

PORT = 18435
FAILURES = []


def check(label, passed, detail=""):
    print(f"  {'✓' if passed else '✗'} {label}" + (f" — {detail}" if detail and not passed else ""))
    if not passed:
        FAILURES.append(label)


spec = importlib.util.spec_from_file_location("x", Path(__file__).resolve().parent / "x.py")
x = importlib.util.module_from_spec(spec)
spec.loader.exec_module(x)


def main():
    server = threading.Thread(
        target=lambda: mock.HTTPServer(("127.0.0.1", PORT), mock.Handler).serve_forever(),
        daemon=True)
    server.start()
    time.sleep(0.3)

    print("[1] model routing")
    cfg = {"routing": "auto", "chat_model": "uncensored:27b", "coder_model": "qwen3-coder:latest"}
    check("short chat -> uncensored model", x.pick_model(cfg, "geia sou ti kaneis") == "uncensored:27b")
    check("scan keyword -> coder model", x.pick_model(cfg, "scan 127.0.0.1 for open ports") == "qwen3-coder:latest")
    check("code keyword -> coder model", x.pick_model(cfg, "write a python script") == "qwen3-coder:latest")
    check("long query -> coder model", x.pick_model(cfg, "x" * 120) == "qwen3-coder:latest")
    off = dict(cfg, routing="off")
    check("routing off -> always coder", x.pick_model(off, "hi") == "qwen3-coder:latest")

    print("[2] tool guards")
    out = x.tool_install_tool({"package": "evil; rm -rf /"}, cfg, True)
    check("blocks package-name injection", out.startswith("ERROR"))
    out = x.tool_download_tool({"git_url": "http://insecure.com/x"}, cfg, True)
    check("blocks non-https clone", out.startswith("ERROR"))
    out = x.tool_shell({"command": ""}, cfg, True)
    check("blocks empty command", out.startswith("ERROR"))

    print("[3] json extraction")
    check("plain json", x.extract_json('{"answer":"ok"}') == {"answer": "ok"})
    check("fenced json", x.extract_json('```json\n{"tool":"shell","args":{}}\n```') is not None)
    check("prose-wrapped json", x.extract_json('here: {"answer":"x"} bye') == {"answer": "x"})
    check("non-json rejected", x.extract_json("hello world") is None)

    print("[4] plugins load")
    tools, errors = x.load_plugins()
    check("6 built-ins present (incl. agent_team)", set(x.BUILTINS) <= set(tools))
    check("skills loaded (kali_commands, tool_catalog)",
          {"kali_commands", "tool_catalog"} <= set(tools))
    check("no errors", not errors, "; ".join(errors))

    print("[4b] knowledge base skills work")
    out = tools["kali_commands"]["run"]({"keyword": "smb"}, cfg, True)
    check("kali_commands finds smb entries", "smb" in out.lower() and "matching" in out.lower())
    out = tools["tool_catalog"]["run"]({"action": "search", "query": "web"}, cfg, True)
    check("tool_catalog searches", "nikto" in out or "sqlmap" in out)
    out = tools["tool_catalog"]["run"]({"action": "install", "package": "bad name; rm"}, cfg, True)
    check("tool_catalog blocks injection", out.startswith("ERROR"))

    print("[4c] agent team (in-process vs mock ollama)")
    team_cfg = dict(cfg, ollama_url=f"http://127.0.0.1:{PORT}",
                    chat_model="mock-model:latest", coder_model="mock-model:latest",
                    max_turns=6, shell_timeout=30, request_timeout=60)
    out = x.run_team(team_cfg, {"objective": "test mission"}, tools, True)
    check("team runs roles", "### recon specialist" in out and "### reporter specialist" in out)
    check("team collects tool results", "hello-from-jarvis" in out)

    print("[5] agent loop vs mock ollama (query -> tool -> answer)")
    mock.state["calls"] = 0
    with tempfile.TemporaryDirectory() as tmp:
        cfgdir = Path(tmp) / "config"
        cfgdir.mkdir()
        (cfgdir / "config.json").write_text(json.dumps({
            "chat_model": "mock-model:latest",
            "coder_model": "mock-model:latest",
            "ollama_url": f"http://127.0.0.1:{PORT}",
            "authorized_at": "2026-01-01T00:00:00+00:00",
        }))
        env = dict(os.environ)
        env["JARVIS_X_CONFIG_HOME"] = str(cfgdir)
        env["JARVIS_X_HOME"] = str(Path(tmp) / "home")
        res = subprocess.run(
            [sys.executable, str(Path(__file__).resolve().parent / "x.py"),
             "ask", "echo test", "--yes", "--assume-authorized"],
            capture_output=True, text=True, timeout=60, env=env)
        check("ask exits 0", res.returncode == 0, res.stdout + res.stderr)
        check("tool was used", "tool: shell" in res.stdout or "shell" in res.stdout)
        check("final answer present", "Task complete" in res.stdout)

        print("[6] doctor vs mock")
        res = subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "x.py"), "doctor"],
                             capture_output=True, text=True, timeout=60, env=env)
        check("doctor completes", res.returncode in (0, 1), res.stdout + res.stderr)
        check("doctor prints summary", "All good." in res.stdout or "Fix the" in res.stdout)
        check("doctor sees models", "mock-model:latest" in res.stdout)

    print(f"\n{'ALL TESTS PASSED' if not FAILURES else 'FAILURES: ' + '; '.join(FAILURES)}")
    return 0 if not FAILURES else 1


if __name__ == "__main__":
    sys.exit(main())
