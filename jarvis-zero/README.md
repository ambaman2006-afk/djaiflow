# JARVIS ZERO — Agent Zero edition (Kali Linux)

Ο Jarvis σου, πάνω στο **Agent Zero** (https://github.com/agent0ai/agent-zero):
Web UI, πολλαπλά agents, terminal sandbox, φωνή, και **όλα τοπικά με τα Ollama
μοντέλα σου**.

## Τι έχει μέσα

| Στοιχείο | Τι είναι |
| --- | --- |
| **Default preset** | `orcarouter/Qwen3.8-27B-Uncensored` — το μεγάλο brain |
| **Jarvis Coder preset** | `qwen3-coder` — για κώδικα και hacking εργασίες |
| **Jarvis Fast preset** | `llama3.2:3b` — το γρήγορο, για μικρές ερωτήσεις |
| **embedding** | `nomic-embed-text` (μνήμη Agent Zero, τοπικά) |
| **Whisper STT** | Φωνή→κείμενο, ρυθμισμένο σε ελληνικά (`el`) |
| **jarvis_hax plugin** | Tor (start/stop/new ip), passive recon (WHOIS/DNS), HTTP recon, Kali cheatsheet |
| **Κανόνες ασφαλείας** | Μόνο εξουσιοδοτημένοι στόχοι — μπαίνουν αυτόματα στο system prompt |

## Εγκατάσταση — ΜΙΑ εντολή (στο Kali, στο terminal)

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/ambaman2006-afk/djaiflow/main/jarvis-zero/install-jarvis-zero.sh)"
```

Η εντολή κάνει ΤΑ ΠΑΝΤΑ μόνη της: Docker, Ollama, τα 4 μοντέλα, το Agent Zero
(σε Docker container που ξανανοίγει μόνο του), φωνή, εργαλεία, κανόνες.
Στο τέλος τυπώνει SUCCESS ή ποιο ακριβώς πρόβλημα έμεινε.

## Μετά την εγκατάσταση

1. Άνοιξε **http://localhost:5080** στον browser του Kali.
2. Γράψε στα ελληνικά· ο Jarvis απαντά στα ελληνικά.
3. Πάνω αριστερά στην κουβέντα διάλεξε preset: **Default** (27B),
   **Jarvis Coder**, **Jarvis Fast**.
4. Φωνή: πάτα το εικονίδιο μικροφώνου και μίλα.
5. Tor: πες του «start tor» ή «new ip».

## Σημειώσεις

- Το **Ollama** πρέπει να τρέχει στο Kali (ο installer το ρυθμίζει να το
  βλέπει το container· αν σταματήσει: `sudo systemctl start ollama`).
- Για ενεργητικά scans/attacks, ο Jarvis δουλεύει μέσα στο δικό του sandbox
  container και εγκαθιστά ό,τι εργαλείο χρειαστεί με `apt-get`.
- **Κανόνας:** δουλεύει ΜΟΝΟ σε στόχους που σου ανήκουν ή έχεις άδεια να
  τεστάρεις. Αυτό είναι γραμμένο και στο system prompt του agent.

## Δομή φακέλων

```
jarvis-zero/
├── install-jarvis-zero.sh          # ο installer μιας εντολής
├── overlay/usr/
│   ├── plugins/_model_config/presets.yaml   # τα 3 presets
│   ├── plugins/_whisper_stt/config.json     # φωνή: ελληνικά
│   └── plugins/jarvis_hax/                  # το toolkit plugin
│       ├── plugin.yaml
│       ├── tools/kali_kit.py
│       ├── prompts/agent.system.tool.kali_kit.md
│       └── extensions/python/system_prompt/10_security_rules.py
└── README.md
```
