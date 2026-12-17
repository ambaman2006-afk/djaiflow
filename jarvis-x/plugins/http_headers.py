"""Skill: http_headers — fetch a URL and return response headers and status."""

import urllib.request

TOOL = {
    "name": "http_headers",
    "description": (
        "Fetch a URL with a HEAD request and report the HTTP status and response "
        "headers. Use for quick web reconnaissance of a server you are authorized "
        "to test."
    ),
    "args": {
        "url": "the URL to check, e.g. http://127.0.0.1:8080",
    },
    "example": {"tool": "http_headers", "args": {"url": "http://127.0.0.1:8080"}},
}


def run(args, cfg, auto_yes):
    url = str(args.get("url", "")).strip()
    if not url:
        return "ERROR: 'url' argument is required."
    if not url.startswith(("http://", "https://")):
        url = "http://" + url
    try:
        req = urllib.request.Request(url, method="GET",
                                     headers={"User-Agent": "jarvis-kali/1.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read(2048).decode("utf-8", errors="replace")
            headers = "\n".join(f"{k}: {v}" for k, v in resp.headers.items())
            return f"status: {resp.status} {resp.reason}\n{headers}\n\nbody (first 2KB):\n{body}"
    except urllib.error.HTTPError as exc:
        return f"status: {exc.code} {exc.reason}\n" + "\n".join(
            f"{k}: {v}" for k, v in exc.headers.items()
        )
    except Exception as exc:  # noqa: BLE001
        return f"ERROR: {exc}"
