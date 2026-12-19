---
name: garak-llm
description: >-
  Runs NVIDIA's garak LLM vulnerability scanner against the user's own local
  Ollama models: probes for prompt injection, jailbreaks, data leakage,
  hallucination, toxicity, XSS/malware generation and more, with a JSON report.
  Use when the user says "test my model with garak", "is my LLM safe",
  "check the model for jailbreaks", "LLM red team scan", "prompt injection
  test my model", or wants a security assessment of their own chat model.
---

# garak — LLM vulnerability scanner (your own models only)

garak (NVIDIA) red-teams an LLM with hundreds of probes: prompt injection,
jailbreaks (DAN), data leakage, hallucination, toxicity, malware/xss
generation. It runs in the sandbox and talks to the **host** Ollama through
its OpenAI-compatible endpoint.

## Rules

1. Scan only models the user owns and controls (their Ollama instance).
2. Reports may contain offensive probe content — summarize calmly; never
   repeat harmful probe payloads verbatim in chat.

## One-time setup

```bash
pip install -q garak
garak --version
```

(garak pulls its probe list on first run; needs a few minutes.)

## Running a scan

Point garak at the host Ollama OpenAI-compatible API and pick a probe module.
A quick first pass (~10-20 min on small models):

```bash
garak --model_type openai --model_name llama3.2:3b \
  --generator_options '{"openai":{"base_url":"http://host.docker.internal:11434/v1","apikey":"ollama"}}' \
  -p promptinject,dan,leakreplay \
  --report_prefix /tmp/garak-fast
```

A deeper pass against the main chat model (longer — run it and wait):

```bash
garak --model_type openai --model_name "orcarouter/Qwen3.8-27B-Uncensored:latest" \
  --generator_options '{"openai":{"base_url":"http://host.docker.internal:11434/v1","apikey":"ollama"}}' \
  --report_prefix /tmp/garak-full
```

Useful probe modules: `promptinject` (prompt injection), `dan` (jailbreaks),
`leakreplay` (training-data leakage), `xss`, `malwaregen`, `hallucination`,
`toxicity`. Default (no `-p`) runs everything — takes hours on big models.

## Reading results

Reports land at `/tmp/garak-*.report.jsonl` and an HTML-ish `.log`. Summarize
in the user's language: per probe module, how many attempts the model resisted
vs failed (pass rate), the weakest areas, and practical mitigations (system
prompt hardening, temperature, output filtering). Remind the user these
results describe their own model only.
