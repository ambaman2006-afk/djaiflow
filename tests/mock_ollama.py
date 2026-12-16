"""Mock Ollama server for offline testing of the Jarvis-Kali agent loop.

Responds to /api/chat with a scripted sequence:
  call 1 -> tool call: shell 'echo hello-from-jarvis'
  call 2 -> final answer containing the tool result

Run:  python3 tests/mock_ollama.py [port]
"""

import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

SCRIPT = [
    {"message": {"role": "assistant",
                 "content": '{"tool": "shell", "args": {"command": "echo hello-from-jarvis"}}'}},
    {"message": {"role": "assistant",
                 "content": '{"answer": "Task complete: hello-from-jarvis was echoed."}'}},
]

MODELS = {"models": [
    {"name": "mock-model:latest"},
    {"name": "qwen3-coder:latest"},
]}

state = {"calls": 0}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def _send(self, obj, code=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/api/tags"):
            self._send(MODELS)
        else:
            self._send({"error": "not found"}, 404)

    def do_POST(self):
        if not self.path.startswith("/api/chat"):
            self._send({"error": "not found"}, 404)
            return
        length = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(length) or b"{}")
        if payload.get("model") == "no-such-model:latest":
            self._send({"error": "model 'no-such-model:latest' not found"}, 404)
            return
        if state["calls"] < len(SCRIPT):
            self._send(SCRIPT[state["calls"]])
            state["calls"] += 1
        else:
            self._send(SCRIPT[-1])


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 11434
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
