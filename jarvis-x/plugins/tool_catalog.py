"""Skill: tool_catalog — curated catalog of Kali tools with install + usage hints."""

import re
import shutil
import subprocess

TOOL = {
    "name": "tool_catalog",
    "description": (
        "Curated catalog of essential Kali tools: what each does, its apt "
        "package, and a usage example. action='search' with a keyword to find "
        "tools; action='install' with 'package' to install one via apt."
    ),
    "args": {
        "action": "'search' or 'install'",
        "query": "for search: keyword (e.g. 'web', 'password', 'recon')",
        "package": "for install: exact package name from a previous search",
    },
    "example": {"tool": "tool_catalog", "args": {"action": "search", "query": "web"}},
}

CATALOG = [
    ("nmap", "recon", "port scanner / service detection", "nmap -sV -sC TARGET"),
    ("nikto", "web", "web server vulnerability scanner", "nikto -h http://TARGET"),
    ("gobuster", "web", "directory/vhost brute force", "gobuster dir -u http://TARGET -w WORDLIST"),
    ("dirsearch", "web", "web path discovery", "dirsearch -u http://TARGET"),
    ("sqlmap", "web", "SQL injection automation", "sqlmap -u URL --batch --dbs"),
    ("wfuzz", "web", "web fuzzer", "wfuzz -c -z file,WORDLIST URL/FUZZ"),
    ("wpscan", "web", "WordPress scanner", "wpscan --url http://TARGET"),
    ("whatweb", "web", "web technology identification", "whatweb http://TARGET"),
    ("hydra", "passwords", "login brute force (many protocols)", "hydra -l user -P pass.txt TARGET ssh"),
    ("john", "passwords", "offline hash cracker", "john --wordlist=rockyou.txt hashes.txt"),
    ("hashcat", "passwords", "GPU hash cracker", "hashcat -m 0 hashes.txt rockyou.txt"),
    ("medusa", "passwords", "parallel login brute force", "medusa -h TARGET -U u.txt -P p.txt -M ssh"),
    ("crunch", "passwords", "wordlist generator", "crunch 8 12 abc -o list.txt"),
    ("cewl", "passwords", "wordlist from website content", "cewl -d 2 http://TARGET -w list.txt"),
    ("enum4linux", "recon", "Windows/SMB enumeration", "enum4linux -a TARGET"),
    ("smbclient", "recon", "SMB share access", "smbclient -L //TARGET -N"),
    ("snmp", "recon", "SNMP tools (snmpwalk)", "snmpwalk -v2c -c public TARGET"),
    ("dnsrecon", "recon", "DNS enumeration", "dnsrecon -d DOMAIN"),
    ("theharvester", "recon", "OSINT: emails/subdomains", "theHarvester -d DOMAIN -b all"),
    ("amass", "recon", "deep subdomain enumeration", "amass enum -d DOMAIN"),
    ("netdiscover", "recon", "ARP host discovery", "netdiscover -r 192.168.1.0/24"),
    ("seclists", "wordlists", "the wordlist collection (installs to /usr/share/seclists)", "ls /usr/share/seclists"),
    ("wordlists", "wordlists", "kali default wordlists (rockyou etc.)", "ls /usr/share/wordlists"),
    ("aircrack-ng", "wifi", "wifi suite: capture + crack (own AP/lab only)", "aircrack-ng -w list.txt capture.cap"),
    ("responder", "network", "LLMNR/NBT-NS poisoner (lab networks)", "responder -I eth0"),
    ("tcpdump", "network", "packet capture", "tcpdump -i eth0 -w cap.pcap"),
    ("wireshark", "network", "GUI packet analysis", "wireshark"),
    ("netcat-openbsd", "network", "swiss army networking (nc)", "nc -lvnp 4444"),
    ("proxychains4", "network", "chain tools through proxies", "proxychains4 nmap -sT TARGET"),
    ("metasploit-framework", "exploit", "exploitation framework", "msfconsole"),
    ("exploitdb", "exploit", "searchsploit local exploit DB", "searchsploit apache 2.4"),
    ("binwalk", "forensics", "firmware/binary extraction", "binwalk -e file.bin"),
    ("volatility3", "forensics", "memory forensics", "vol -f mem.dmp windows.info"),
    ("exiftool", "forensics", "file metadata reader", "exiftool photo.jpg"),
    ("linpeas", "privesc", "Linux privesc enumeration (auto-installed to /usr/share)", "see kali_commands skill"),
    ("chisel", "pivoting", "TCP/UDP tunnel over HTTP", "chisel server -p 8000 --reverse"),
    ("mitmproxy", "network", "interactive HTTP proxy", "mitmproxy -p 8080"),
]


def run(args, cfg, auto_yes):
    action = str(args.get("action", "search")).strip().lower()
    query = str(args.get("query", "")).strip().lower()
    package = str(args.get("package", "")).strip()

    if action == "install":
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.+-]*", package):
            return f"ERROR: invalid package name {package!r} — search first, then install."
        if not shutil.which("apt-get"):
            return "ERROR: apt-get not found (not Debian/Kali?)."
        if subprocess.run(["sudo", "-n", "true"]).returncode != 0:
            return ("ERROR: sudo needs a password and I run without one.\n"
                    "Type 'sudo -v' in your terminal first (valid for ~15 min), then ask me again.")
        proc = subprocess.run(["sudo", "apt-get", "install", "-y", "-qq", package],
                              capture_output=True, text=True, timeout=900)
        ok = proc.returncode == 0
        return (f"install {'succeeded' if ok else 'FAILED'} (rc={proc.returncode})\n"
                f"{(proc.stdout or proc.stderr)[:1200]}")

    hits = [t for t in CATALOG if not query or query in t[0] or query in t[1] or query in t[2]]
    if not hits:
        topics = sorted({t[1] for t in CATALOG})
        return f"No tools match {query!r}. Topics: {', '.join(topics)}."
    lines = [f"{len(hits)} tools:\n"]
    for name, topic, desc, usage in hits[:20]:
        installed = "installed" if shutil.which(name) else "not installed"
        lines.append(f"- {name} [{topic}] ({installed}): {desc}\n    usage: {usage}")
    lines.append("\nInstall one with: action='install', package='<name>'")
    return "\n".join(lines)
