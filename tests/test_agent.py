"""Offline end-to-end test for Jarvis 3.0 / OpenJarvis (no Ollama needed).

Runs the real CLI through the root jarvis.py shim against a mock Ollama
server. Run from the repo root:  python3 tests/test_agent.py
Exits 0 on success, 1 on failure.
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import tests.mock_ollama as mock  # noqa: E402

PORT = 18434
FAILURES = []


def check(label, passed, detail=""):
    print(f"  {'✓' if passed else '✗'} {label}" + (f" — {detail}" if detail and not passed else ""))
    if not passed:
        FAILURES.append(label)


def start_mock():
    server = threading.Thread(
        target=lambda: mock.HTTPServer(("127.0.0.1", PORT), mock.Handler).serve_forever(),
        daemon=True,
    )
    server.start()
    time.sleep(0.3)
    return server


def run_jarvis(args, env):
    return subprocess.run(
        [sys.executable, str(ROOT / "jarvis.py"), *args],
        capture_output=True, text=True, timeout=120, env=env,
    )


def main():
    print("Jarvis 3.0 offline test suite (via root jarvis.py shim)")
    start_mock()

    spec_src = ROOT / "jarvis-x" / "x.py"
    import importlib.util
    spec = importlib.util.spec_from_file_location("engine", spec_src)
    jarvis = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(jarvis)

    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ)
        env["JARVIS_X_HOME"] = str(Path(tmp) / "share")
        env["JARVIS_X_CONFIG_HOME"] = str(Path(tmp) / "config")
        (Path(tmp) / "config").mkdir(parents=True, exist_ok=True)
        (Path(tmp) / "config" / "config.json").write_text(json.dumps({
            "chat_model": "mock-model:latest",
            "coder_model": "mock-model:latest",
            "ollama_url": f"http://127.0.0.1:{PORT}",
            "authorized_at": "2026-01-01T00:00:00+00:00",
        }))

        print("\n[1] json extraction")
        positive = [
            '{"answer": "hi"}',
            'Sure!\n```json\n{"tool": "shell", "args": {"command": "ls"}}\n```',
            'blah {"tool":"sys_info","args":{}} trailing',
        ]
        for text in positive:
            out = jarvis.extract_json(text)
            check(f"extract: {text[:40]!r}", out is not None)
        check("rejects non-json", jarvis.extract_json("not json at all") is None)
        nested = jarvis.extract_json('{"answer": "has } brace inside"}')
        check("handles braces in strings", nested == {"answer": "has } brace inside"})

        print("\n[2] plugin loading")
        tools, errors = jarvis.load_plugins()
        check("built-in tools present", all(t in tools for t in ("shell", "read_file", "write_file")))
        check("skills loaded (nmap, headers, sys_info, kali_commands, tool_catalog, resources)",
              {"nmap_scan", "http_headers", "sys_info", "kali_commands",
               "tool_catalog", "resources"} <= set(tools))
        check("new skills loaded (tor_tools, passive_recon, self_improve)",
              {"tor_tools", "passive_recon", "self_improve"} <= set(tools))
        check("no load errors", not errors, "; ".join(errors))

        print("\n[3] two-model routing, no turbo anywhere")
        check("turbo_model not in defaults", "turbo_model" not in jarvis.DEFAULT_CONFIG)
        cfg = {"chat_model": "mock-model:latest", "coder_model": "qwen3-coder:latest",
               "routing": "auto", "_avail": ["mock-model:latest", "qwen3-coder:latest"]}
        check("light query -> chat model", jarvis.pick_model(cfg, "hello there") == "mock-model:latest")
        check("heavy query -> coder model", jarvis.pick_model(cfg, "scan target for exploits") == "qwen3-coder:latest")
        check("missing chat model -> coder fallback", jarvis.pick_model(
            dict(cfg, _avail=["qwen3-coder:latest"]), "hello") == "qwen3-coder:latest")

        print("\n[4] tools work standalone")
        out = jarvis.tool_shell({"command": "echo direct-shell-test"}, jarvis.load_config(), True)
        check("shell tool executes", "direct-shell-test" in out)
        out = jarvis.tool_shell({"command": ""}, jarvis.load_config(), True)
        check("shell tool rejects empty command", out.startswith("ERROR"))
        out = tools["tor_tools"]["run"]({"action": "status"}, jarvis.load_config(), True)
        check("tor_tools status runs", "tor service" in out)
        out = tools["passive_recon"]["run"]({"target": "bad;input"}, jarvis.load_config(), True)
        check("passive_recon rejects bad target", out.startswith("ERROR"))

        print("\n[5] doctor via CLI + shim")
        res = run_jarvis(["doctor"], env)
        check("doctor exits 0", res.returncode == 0, res.stdout + res.stderr)
        check("doctor lists models", "mock-model:latest" in res.stdout)

        print("\n[6] full agent loop (mock ollama): query -> tool -> answer")
        res = run_jarvis(["ask", "echo a test string", "--yes", "--assume-authorized"], env)
        check("ask exits 0", res.returncode == 0, res.stdout + res.stderr)
        check("agent used the shell tool", "[jarvis-x | shell]" in res.stdout, res.stdout)
        check("tool result reached the model loop", "hello-from-jarvis" in res.stdout)
        check("final answer printed", "Task complete" in res.stdout)

        print("\n[7] session log written")
        log_file = Path(tmp) / "share" / "session.log"
        log_text = log_file.read_text() if log_file.exists() else ""
        check("log records the query", "QUERY" in log_text)
        check("log records the shell command", "SHELL" in log_text)

        print("\n[8] unknown model -> automatic fallback (regression: 'model not found')")
        res = run_jarvis(["ask", "echo fallback test", "-y", "-m", "no-such-model:latest"], env)
        check("ask exits 0", res.returncode == 0, res.stdout + res.stderr)
        check("fallback notice shown", "switching to" in res.stdout, res.stdout)
        check("task still completed", "Task complete" in res.stdout, res.stdout)
        log_text2 = log_file.read_text() if log_file.exists() else ""
        check("fallback logged", "MODEL_FALLBACK" in log_text2)

    print(f"\n{'ALL TESTS PASSED' if not FAILURES else 'FAILURES: ' + '; '.join(FAILURES)}")
    return 0 if not FAILURES else 1


if __name__ == "__main__":
    sys.exit(main())
