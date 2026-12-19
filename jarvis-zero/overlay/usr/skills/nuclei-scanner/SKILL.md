---
name: nuclei-scanner
description: >-
  Runs Nuclei by ProjectDiscovery inside the sandbox: fast, template-based
  vulnerability scanning for web apps and services (CVEs, misconfigurations,
  exposed panels, default credentials, subdomain takeover), with severity
  filtering and machine-readable output. Use when the user says "scan this
  with nuclei", "check this site for CVEs", "template scan this target",
  "find vulnerabilities in this web app", or wants a fast vulnerability
  assessment of a target they are authorized to test.
---

# Nuclei — template-based vulnerability scanner (authorized targets only)

Nuclei (ProjectDiscovery) scans targets against thousands of community
templates: known CVEs, misconfigurations, exposed panels, secrets in pages,
subdomain takeover. Installed as a single binary in the sandbox.

## Rules

1. **Authorized targets only** — the user's own systems, their lab, or
   explicitly authorized engagements (same rules as the rest of this agent).
2. Scans are active requests — never point it at systems outside the
   authorized scope, even "just to see".

## One-time setup

```bash
VER=$(curl -s https://api.github.com/repos/projectdiscovery/nuclei/releases/latest | grep -o '"tag_name": *"[^"]*"' | cut -d'"' -f4 | tr -d v)
curl -sL -o /tmp/nuclei.zip "https://github.com/projectdiscovery/nuclei/releases/download/v${VER}/nuclei_${VER}_linux_amd64.zip"
apt-get install -y -qq unzip >/dev/null 2>&1
unzip -o /tmp/nuclei.zip -d /usr/local/bin >/dev/null && chmod +x /usr/local/bin/nuclei
nuclei -version
nuclei -update-templates    # downloads the template pack (~100 MB, once)
```

## Common runs

```bash
nuclei -u https://TARGET -severity medium,high,critical          # web scan
nuclei -u https://TARGET -t cves -severity high,critical         # CVEs only
nuclei -l targets.txt -c 25 -o results.txt                       # many targets
nuclei -u https://TARGET -tags exposure,panel                    # exposed panels/secrets
nuclei -u https://TARGET -json -o results.jsonl                  # machine-readable
```

First real scan is slower (template loading). Use `-severity` to keep output
focused; `-rl 50` limits request rate if the target is sensitive.

## Reporting to the user

Summarize findings in the user's language: template name, severity, affected
URL and what the issue means in practice. Group by severity
(critical → info), suggest fixes for each finding, and save the raw output
file path for them. Results apply only to the authorized target scanned.
