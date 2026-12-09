# LinkedIn post (attach video/auditguard-adapt-linkedin.mp4)

I fine-tuned my own AI model for the Adaptive Intelligence Challenge by @Adaption × @HackCulture, and it runs offline on my laptop. 🛡️

𝗧𝗵𝗲 𝗽𝗿𝗼𝗯𝗹𝗲𝗺: system logs and contracts quietly leak passwords, API keys, Aadhaar, PAN and UPI IDs. Under India's DPDP Act that is a real compliance risk, and you can't paste sensitive logs into a cloud chatbot to check them.

𝗪𝗵𝗮𝘁 𝗜 𝗯𝘂𝗶𝗹𝘁: AuditGuard-Adapt-4B reads a contract clause or an incident log, redacts personal data and credentials, flags violations of a 10-rule DPDP / SLA / security rulebook, and answers in strict JSON.

𝗛𝗼𝘄, 𝗼𝗻 𝗔𝗱𝗮𝗽𝘁𝗶𝗼𝗻:
🔹 100 hand-built seed examples with exact answers
🔹 Adaptive Data (Adapt + Expand) → 2,000 new examples
🔹 My own quality gate → 2,193 clean training rows
🔹 AutoScientist fine-tuned Qwen3.5-4B (LoRA, 3 iterations, 72.5% win-rate vs base)
🔹 Shrunk to a 2.7 GB 4-bit GGUF that runs in Ollama on a 4 GB GPU

𝗥𝗲𝘀𝘂𝗹𝘁𝘀 𝗼𝗻 𝟮𝟱𝟬 𝘂𝗻𝘀𝗲𝗲𝗻 𝗱𝗼𝗰𝘂𝗺𝗲𝗻𝘁𝘀 (same model size, same 4-bit format):
✅ Finding violations (F1): 69% → 91%
✅ Hiding personal data: 55% → 99%
✅ Valid JSON: 97% → 100%
✅ Evidence quotes grounded in the document: 83% → 100%

𝗕𝗶𝗴𝗴𝗲𝘀𝘁 𝗹𝗲𝘀𝘀𝗼𝗻: verify your synthetic data. My checks caught 763 evidence quotes leaking raw secrets and 146 labels that contradicted the rulebook. Fixing the data mattered more than any training setting.

Honest note: one rule (uptime/service credits) got worse. It had the fewest training examples, so that's what I'll fix next.

Everything is open:
🤗 Model: https://huggingface.co/boinisaitej/auditguard-adapt-4b
📊 Data: https://huggingface.co/datasets/boinisaitej/auditguard-adapt-data
🏆 Kaggle: https://www.kaggle.com/models/saitejboini/auditguard-adapt
💻 Code: https://github.com/boinisaitej/auditguard-adapt

Thanks to the Adaption and HackCulture teams for the platform and credits.

#AdaptiveIntelligenceChallenge #Adaption #HackCulture #LLM #FineTuning #DPDP #DataPrivacy #OpenSource #AI
