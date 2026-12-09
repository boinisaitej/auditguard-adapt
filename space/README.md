---
title: AuditGuard-Adapt
emoji: 🛡️
colorFrom: blue
colorTo: green
sdk: docker
app_port: 7860
pinned: false
license: apache-2.0
short_description: Offline DPDP/SLA/security auditor that redacts PII to JSON
models:
- boinisaitej/auditguard-adapt-4b-GGUF
- boinisaitej/auditguard-adapt-4b
datasets:
- boinisaitej/auditguard-adapt-data
---

# AuditGuard-Adapt: public demo

Paste a contract clause or an incident log (or click an example). The model redacts personal data and
credentials, flags violations of a 10-rule DPDP / SLA / security rulebook, and returns strict JSON.

- **Model:** Qwen3.5-4B fine-tuned with [Adaption](https://adaptionlabs.ai) (Adaptive Data + AutoScientist),
  served here as the 2.7 GB Q4_K_M GGUF through Ollama on free CPU, so an audit takes about 1-3 minutes.
- **Results (250 held-out documents):** violation F1 69.4% → 91.0%, PII redaction recall 55.1% → 99.1%,
  100% valid JSON, 100% grounded evidence.
- **Use synthetic text only here.** The point of the model is that it runs *offline*: for real documents run it
  on your own machine (`ollama run hf.co/boinisaitej/auditguard-adapt-4b-GGUF`) or see the
  [code](https://github.com/boinisaitej/auditguard-adapt).
