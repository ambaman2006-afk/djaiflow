### kali_kit
security toolkit for authorized targets only
args:
- action: `passive_recon` | `http_recon` | `tor` | `cheatsheet`
- target: domain or URL (for passive_recon and http_recon)
- subaction: for tor: `status` | `start` | `stop` | `newip` | `ip`
- mode: optional; `whois` with passive_recon returns full WHOIS instead of DNS
Use `cheatsheet` when planning scans or attacks; for active commands use the code_execution terminal.
Never use this or any other tool against systems the user does not own or is not authorized to test.
