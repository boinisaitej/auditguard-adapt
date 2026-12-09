# LinkedIn post (attach video/auditguard-adapt-demo.mp4)

Drop a folder. Get every privacy and security risk, already redacted, without a byte leaving your laptop. 🛡️

For the Adaption Adaptive Intelligence Challenge I built AuditGuard-Adapt, a 4B open model fine-tuned to audit
contracts, logs and code against DPDP, SLA and security rules. In this demo I upload a client folder (contract PDF,
Word addendum, a payments service with config, logs and code, plus a scanned page and a spreadsheet) and get:

✅ every violation with file, page and line, severity, redacted evidence and a suggested fix
✅ passwords, tokens, emails, phone, Aadhaar, PAN and UPI IDs masked
✅ unreadable files listed with the reason (no silent gaps)
✅ one-click CSV export

How it works:
1️⃣ Walk the folder (skips .git, node_modules)
2️⃣ Read PDF text, Word, logs, code, config
3️⃣ Split contracts by clause and logs/code into ~1,400-character blocks, the size the model was trained on
4️⃣ Skip pieces with no personal data and no risk words
5️⃣ Fine-tuned model → strict JSON
6️⃣ Merge into one report

Why fine-tune? On 250 unseen documents:
📈 Violation F1: 69.4% (base) → 91.0%, while regex rules score 0
📈 Personal-data redaction: 55.1% → 99.1%
📈 Valid JSON: 97.2% → 100%

Why Qwen3.5-4B? 2.7 GB in 4-bit, runs on a 4 GB laptop GPU, open weights (Apache-2.0).
Speed: about 8 s per piece. A 3-page contract takes about a minute, and a 100-page PDF about half an hour.

Built with Adaption (Adaptive Data + AutoScientist). Open weights on Hugging Face and Kaggle, so try it with one command:
ollama run hf.co/boinisaitej/auditguard-adapt-4b-GGUF

🤗 Model: https://huggingface.co/boinisaitej/auditguard-adapt-4b
🏆 Kaggle: https://www.kaggle.com/models/saitejboini/auditguard-adapt
💻 Code: https://github.com/boinisaitej/auditguard-adapt

#AdaptiveIntelligenceChallenge #Adaption #HackCulture #FineTuning #DataPrivacy #DPDP #CyberSecurity #OpenSource #AI
