---
name: eraser-privacy
description: >-
  Sends data-removal (opt-out) requests for the user's own personal data to
  750+ data brokers, free and open source. Runs the Eraser app (Go) inside the
  sandbox, with a web dashboard at http://localhost:8080. Use when the user
  says "delete my data from brokers", "remove my info from Spokeo",
  "data broker opt out", "how do I disappear from data brokers", or asks about
  Incogni/DeleteMe alternatives.
---

# Eraser — data broker removal for your own data

Eraser sends opt-out request emails to 750+ data brokers for **the user's own
personal data**. It never touches other people's data.

## Rules

1. Only ever set it up with **the user's own identity details**, entered by
   the user in the web dashboard. Never ask for or store more than the app
   itself needs.
2. The user must create their own Gmail App Password; the agent never asks for
   the raw password — direct the user to the web wizard instead.
3. This tool sends removal requests. It does not hack, scrape or attack
   anything — brokers receive legitimate privacy opt-out requests.

## Setup (first use)

Run these inside the sandbox terminal, then tell the user to open
**http://localhost:8080** in their browser:

```bash
which go || (apt-get update -qq && apt-get install -y -qq golang-go)
mkdir -p /opt/eraser && cd /opt/eraser
[ -d eraser ] || git clone --depth 1 https://github.com/digisamroc/eraser.git eraser
cd eraser && go build -o eraser ./cmd/eraser
nohup ./eraser serve > /tmp/eraser.log 2>&1 &
sleep 2 && curl -s -o /dev/null -w '%{http_code}' http://localhost:8080
```

The port mapping `127.0.0.1:8080 -> 8080` is part of the jarvis-zero install.
If the user cannot open the page, tell them to run the installer again or
recreate the container with the port mapping.

## Daily use

- The web wizard at http://localhost:8080 collects the user's details and
  email setup, then sends requests in bulk.
- Track status from the dashboard; some brokers reply with confirmation links
  the user must click themselves.
- Agent view: `cat /opt/eraser/eraser/data/history` (or the app's dashboard)
  to report progress to the user.
