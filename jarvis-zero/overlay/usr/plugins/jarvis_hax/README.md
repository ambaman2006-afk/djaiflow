# Jarvis Hax

Security toolkit plugin for Agent Zero, carried over from the Jarvis project.

Adds one tool, `kali_kit`, with four actions:

| Action | What it does |
| --- | --- |
| `passive_recon` | WHOIS and DNS lookup for a domain (no contact with the target). |
| `http_recon` | Fetch HTTP response headers for a URL (like `curl -sI`). |
| `tor` | `status`, `start`, `stop`, `newip`, `ip` - control Tor inside the container. |
| `cheatsheet` | Returns a curated Kali / pentest command reference (nmap, gobuster, hydra, sqlmap, ...). |

It also appends authorization rules to the agent system prompt: the agent must
only work on targets the user owns or is explicitly authorized to test, and it
must refuse attacks on systems, accounts or credentials outside that scope.

For active scanning and exploitation, use the built-in `code_execution`
terminal tool - install what you need with `apt-get` inside the container.
