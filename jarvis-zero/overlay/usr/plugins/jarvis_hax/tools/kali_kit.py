import json
import re
import socket
import subprocess
import urllib.request

from helpers.tool import Tool, Response

TIMEOUT = 20

CHEATSHEET = """# Kali command reference (authorized targets only)

## Recon
- nmap -sV -sC -O <target>          full service/OS scan
- nmap -sS -p- <target>             full TCP port scan (SYN)
- nmap -sU --top-ports 100 <target> UDP top ports
- whois <domain> / dig any <domain> / dig -x <ip>

## Web
- gobuster dir -u http://<host> -w /usr/share/wordlists/dirb/common.txt
- whatweb <url> / nikto -h <url>
- sqlmap -u "http://<host>/page?id=1" --batch --dbs
- curl -sI <url>                    response headers only

## Passwords (authorized systems only)
- hydra -l <user> -P /usr/share/wordlists/rockyou.txt ssh://<host>
- john --wordlist=/usr/share/wordlists/rockyou.txt hash.txt
- hashcat -m 0 hash.txt rockyou.txt

## Tor
- tor_kit action=tor subaction=start   then use --socks5-hostname 127.0.0.1:9050
  Example: curl --socks5-hostname 127.0.0.1:9050 https://check.torproject.org/api/ip

## Notes
- Wordlists live under /usr/share/wordlists/ (unzip rockyou.txt.gz first).
- Install missing tools in the container: apt-get update && apt-get install -y <tool>.
"""


def _run(args, timeout=TIMEOUT):
    try:
        out = subprocess.run(
            args, capture_output=True, text=True, timeout=timeout,
        )
        text = (out.stdout or "").strip()
        err = (out.stderr or "").strip()
        if out.returncode != 0 and not text:
            text = err or f"exit code {out.returncode}"
        elif err and not text:
            text = err
        return text[:6000]
    except FileNotFoundError:
        return f"tool not installed: {args[0]} (run: apt-get install -y {args[0]})"
    except subprocess.TimeoutExpired:
        return f"{args[0]} timed out after {timeout}s"
    except Exception as e:
        return f"error: {e}"


def _http_headers(url):
    if not re.match(r"^https?://", url):
        url = "http://" + url
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            headers = dict(r.headers)
            return json.dumps({"status": r.status, "url": r.url, "headers": headers}, indent=2)
    except Exception as e:
        return f"error: {e}"


def _dns(domain):
    result = {}
    for rtype in ("A", "AAAA", "MX", "NS", "TXT"):
        out = _run(["dig", "+short", rtype, domain], timeout=10)
        if out and "not installed" not in out:
            result[rtype] = out.splitlines()[:10]
    if not result:
        try:
            infos = sorted(socket.getaddrinfo(domain, None))
            ips = []
            for info in infos:
                ip = info[4][0]
                if ip not in ips:
                    ips.append(ip)
            result["A"] = ips[:10]
        except Exception as e:
            return f"error: {e}"
    return json.dumps(result, indent=2)


def _tor(subaction):
    if subaction == "status":
        return _run(["systemctl", "is-active", "tor"]) + " | " + _tor("ip")
    if subaction == "start":
        return _run(["systemctl", "start", "tor"]) or "Tor started."
    if subaction == "stop":
        return _run(["systemctl", "stop", "tor"]) or "Tor stopped."
    if subaction == "newip":
        _run(["systemctl", "restart", "tor"])
        return "Tor restarted - IP will rotate in ~10s. Check with action=tor subaction=ip."
    if subaction == "ip":
        out = _run(
            ["curl", "-s", "--max-time", "15", "--socks5-hostname", "127.0.0.1:9050",
             "https://check.torproject.org/api/ip"], timeout=20
        )
        return out or "no answer - is Tor running?"
    return "unknown subaction - use status|start|stop|newip|ip"


class KaliKitTool(Tool):

    async def execute(self, **kwargs) -> Response:
        action = str(self.args.get("action", "")).strip().lower()
        target = str(self.args.get("target", "")).strip()
        subaction = str(self.args.get("subaction", "")).strip().lower()

        if action == "passive_recon":
            if not target:
                msg = "Missing target - pass a domain, e.g. target=example.com"
            elif "whois" in (self.args.get("mode") or ""):
                msg = _run(["whois", target], timeout=30)
            else:
                msg = _dns(target)
        elif action == "http_recon":
            msg = _http_headers(target) if target else "Missing target URL."
        elif action == "tor":
            msg = _tor(subaction or "status")
        elif action == "cheatsheet":
            msg = CHEATSHEET
        else:
            msg = ("Unknown action. Use action=passive_recon|http_recon|tor|cheatsheet. "
                   "For active scans, use the code_execution terminal instead.")
        return Response(message=msg, break_loop=False)
