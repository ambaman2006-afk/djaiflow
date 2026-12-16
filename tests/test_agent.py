"""Offline end-to-end test for Jarvis-Kali (no Ollama needed).

Run from the repo root:  python3 tests/test_agent.py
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
        capture_output=True, text=True, timeout=60, env=env,
    )


def main():
    print(f"{BOLD if hasattr(sys.modules['__main__'], 'BOLD') else ''}Jarvis-Kali offline test suite")
    start_mock()

    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ)
        env["JARVIS_HOME"] = str(Path(tmp) / "share")
        env["JARVIS_CONFIG_HOME"] = str(Path(tmp) / "config")
        env["JARVIS_OLLAMA_URL"] = f"http://127.0.0.1:{PORT}"
        env["JARVIS_MODEL"] = "mock-model:latest"
        (Path(tmp) / "config").mkdir(parents=True, exist_ok=True)
        (Path(tmp) / "config" / "config.json").write_text(json.dumps({
            "model": "mock-model:latest",
            "ollama_url": f"http://127.0.0.1:{PORT}",
            "authorized_at": "2026-01-01T00:00:00+00:00",
        }))

        import importlib
        jarvis = importlib.import_module("jarvis")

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
        check("3 built-in tools present", all(t in tools for t in ("shell", "read_file", "write_file")))
        check("skills loaded (nmap_scan, http_headers, sys_info)",
              {"nmap_scan", "http_headers", "sys_info"} <= set(tools))
        check("no load errors", not errors, "; ".join(errors))

        print("\n[3] tools work standalone")
        out = jarvis.tool_shell({"command": "echo direct-shell-test"}, jarvis.load_config(), True)
        check("shell tool executes", "direct-shell-test" in out)
        out = jarvis.tool_shell({"command": ""}, jarvis.load_config(), True)
        check("shell tool rejects empty command", out.startswith("ERROR"))
        out = jarvis.load_plugins()[0]["sys_info"]["run"]({}, jarvis.load_config(), True)
        check("sys_info skill runs", "system" in out)

        print("\n[4] doctor against mock server")
        res = run_jarvis(["doctor"], env)
        check("doctor exits 0", res.returncode == 0, res.stdout + res.stderr)
        check("doctor lists models", "mock-model:latest" in res.stdout)

        print("\n[5] full agent loop (mock ollama): query -> tool -> answer")
        res = run_jarvis(["ask", "echo a test string", "--yes", "--assume-authorized"], env)
        check("ask exits 0", res.returncode == 0, res.stdout + res.stderr)
        check("agent used the shell tool", "using tool: shell" in res.stdout)
        check("tool result reached the model loop", "hello-from-jarvis" in res.stdout)
        check("final answer printed", "Task complete" in res.stdout)

        print("\n[6] session log written")
        log_file = Path(tmp) / "share" / "session.log"
        log_text = log_file.read_text() if log_file.exists() else ""
        check("log records the query", "QUERY" in log_text)
        check("log records the shell command", "SHELL" in log_text)

        print("\n[7] unknown model error path")
        res = run_jarvis(["ask", "hi", "-m", "no-such-model:latest",
                          "--assume-authorized"], env)
        check("ask exits 0 even on model error", res.returncode == 0)
        check("friendly 404 message", "not found in Ollama" in res.stdout or "not found" in res.stdout)

        print("\n[8] skill-new")
        res = run_jarvis(["skill-new", "test_skill"], env)
        check("skill-new exits 0", res.returncode == 0, res.stderr)
        skill_file = ROOT / "plugins" / "test_skill.py"
        if skill_file.exists():
            skill_file.unlink()
            check("skill template written", True)
        else:
            # created relative to plugin dir in repo — verify path handling instead
            check("skill template written", False, "plugins/test_skill.py not found")

    print(f"\n{'ALL TESTS PASSED' if not FAILURES else 'FAILURES: ' + '; '.join(FAILURES)}")
    return 0 if not FAILURES else 1


if __name__ == "__main__":
    sys.exit(main())
