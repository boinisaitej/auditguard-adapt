# Publish kit: YouTube + LinkedIn

**Which video to upload, on both platforms:** `video/auditguard-adapt-hackathon.mp4` (5:43, 1080p, male voice, burned-in captions).
**Thumbnail:** `video/auditguard-adapt-hackathon-thumb.jpg` (1280×720).

After uploading, send the YouTube link to Claude. It goes into `SUBMISSION.md` (Supporting resources) and the README.

---

## 1. YouTube

**Settings**
- Visibility: **Public** (or **Unlisted** if you only want judges to see it). Never Private: judges can't open it.
- Audience: "No, it's not made for kids".
- Category: Science & Technology.
- Language and caption language: English. Captions are already burned into the video.
- Altered or synthetic content: **Yes**. The narration voice is AI-generated (text-to-speech); YouTube asks you to disclose this.
- License: Standard YouTube License.

**Title** (max 100 characters)

```
AuditGuard-Adapt: Offline DPDP Compliance Auditor Fine-Tuned with Adaption | Adaptive Intelligence Challenge
```

**Description** (paste as-is)

```
AuditGuard-Adapt is a 4B open-weights model that audits vendor contracts and incident logs for India's DPDP Act, SLA and security rules, fully offline. It masks every Aadhaar, PAN, UPI ID, email, phone, IP, API key and password, flags the exact rule broken, quotes the evidence word for word, and suggests a fix, all as strict JSON.

Built end to end on Adaption for the Adaptive Intelligence Challenge (Adaption × HackCulture):
Adaptive Data (Improve + Blueprint + Expand) → my own quality gate → AutoScientist (LoRA on Qwen3.5-4B) → Visualize → open release.

Results on 250 unseen documents (same 4-bit quantization for every model):
• Violation F1: 69.4% (base) → 91.0% (v1) → 95.5% (v2, released)
• PII redaction recall: 55.1% → 98.4%
• Exact rule-set match: 51.6% → 92.4%
• Fresh 60-document probe: F1 55.4% → 99.1%

The iteration story: v1 got worse on one rule (SLA-03, uptime and service credits). Adaption Visualize showed why: that rule had the fewest training rows (72) and none of the violation the model kept missing. Targeted data for v2 fixed it: 58.3% → 91.4%.

Honest notes: my quality gate rejected 777 rows of the targeted Adaption Expand run for unfaithful redaction, so most new SLA-03 rows came from my own templates. v2 trades a little: valid JSON 100% → 99.2%, PII recall 99.1% → 98.4%.

Chapters
0:00 The problem: checking logs can leak data
0:27 What it does: one document in, one auditable JSON out
0:52 Live demo on my laptop
1:02 Auditing a whole folder
1:21 How I built it with Adaption
1:50 What my quality gate caught
2:20 Original dataset, honest test
2:44 Results vs baseline
3:21 Per-rule results: one rule got worse
3:37 Adaption Visualize: why
3:59 Targeted data fix (v2)
4:30 Did the fix work?
4:49 Real-world impact: runs on an ordinary laptop
5:10 Open release and reproducibility
5:30 Links

Links
🤗 Model: https://huggingface.co/boinisaitej/auditguard-adapt-4b
📦 4-bit GGUF (Ollama, offline): https://huggingface.co/boinisaitej/auditguard-adapt-4b-GGUF
📊 Dataset (with every rejected row): https://huggingface.co/datasets/boinisaitej/auditguard-adapt-data
🏆 Kaggle model: https://www.kaggle.com/models/saitejboini/auditguard-adapt
▶️ Try it on a free GPU: https://www.kaggle.com/code/saitejboini/auditguard-adapt-demo
💻 Code: https://github.com/boinisaitej/auditguard-adapt
📈 Adaption Visualize chart: https://adaptionlabs.ai/app/chat/visualize/a6009544-1b35-43a8-859c-73f16a090085

Run it locally: ollama run hf.co/boinisaitej/auditguard-adapt-4b-GGUF

Not legal advice: the model enforces a fixed 10-rule rulebook derived from the DPDP Act 2023, DPDP Rules 2025 and enterprise SLA/security practice. Treat its output as first-pass triage for a human reviewer. All data shown is synthetic.

Narration voice: AI text-to-speech.

#AdaptiveIntelligenceChallenge #Adaption #HackCulture #FineTuning #LLM #DPDP #DataPrivacy #OpenSource
```

**Tags** (paste into the Tags box; under 500 characters)

```
Adaption, Adaptive Intelligence Challenge, HackCulture, AuditGuard-Adapt, AutoScientist, Adaptive Data, Adaption Visualize, fine-tuning, LoRA, Qwen3.5-4B, small language model, open weights, GGUF, Ollama, offline AI, DPDP Act, data privacy India, PII redaction, compliance AI, contract review, log analysis, synthetic data, data quality, Hugging Face, Kaggle
```

**After publishing**
- Pin a comment: `Code, model, data and a free-GPU notebook are linked in the description. Questions welcome.`

---

## 2. LinkedIn

**How:** Start a post → Media → upload `auditguard-adapt-hackathon.mp4` (native upload plays better than a YouTube link) → paste the text below.
Replace `@Adaption` and `@HackCulture` by typing `@` and picking their company pages from the dropdown, so they are real tags.
Put the YouTube link in the **first comment**, not in the post (LinkedIn shows posts with external links to fewer people).

**Post text**

```
I fine-tuned my own AI model for the Adaptive Intelligence Challenge by @Adaption × @HackCulture, and it runs fully offline on my laptop. 🛡️

𝗧𝗵𝗲 𝗽𝗿𝗼𝗯𝗹𝗲𝗺: teams paste incident logs and vendor contracts into AI chatbots to check them against India's DPDP Act. If that log holds an Aadhaar number or a live API key, the paste itself is a data breach.

𝗪𝗵𝗮𝘁 𝗜 𝗯𝘂𝗶𝗹𝘁: AuditGuard-Adapt, a 4B model that reads a contract clause or log, masks every secret, flags which of 10 DPDP / SLA / security rules is broken, quotes the evidence word for word, and answers in strict JSON. 2.7 GB, runs on a 4 GB laptop GPU.

𝗛𝗼𝘄, 𝗼𝗻 𝗔𝗱𝗮𝗽𝘁𝗶𝗼𝗻:
🔹 100 hand-built seeds with exact answers
🔹 Adaptive Data (Improve + Blueprint + Expand) → 2,100 new examples
🔹 My own quality gate: caught 1,747 doubled documents, 763 evidence quotes leaking raw secrets, 146 wrong labels
🔹 AutoScientist fine-tuned Qwen3.5-4B (LoRA)
🔹 Visualize showed me where the data was weak

𝗥𝗲𝘀𝘂𝗹𝘁𝘀 𝗼𝗻 𝟮𝟱𝟬 𝘂𝗻𝘀𝗲𝗲𝗻 𝗱𝗼𝗰𝘂𝗺𝗲𝗻𝘁𝘀:
✅ Finding violations (F1): 69% → 95.5%
✅ Hiding personal data: 55% → 98%
✅ Exact rule match: 52% → 92%
✅ On 60 brand-new documents: 99% F1

𝗧𝗵𝗲 𝗽𝗮𝗿𝘁 𝗜'𝗺 𝗽𝗿𝗼𝘂𝗱𝗲𝘀𝘁 𝗼𝗳: my first model got worse on one rule (uptime and service credits). Instead of guessing, I asked Visualize: that rule had only 72 training examples, and none of the violation the model kept missing. I fixed the data, not the prompt, and v2 took that rule from 58% to 91%.

𝗕𝗶𝗴𝗴𝗲𝘀𝘁 𝗹𝗲𝘀𝘀𝗼𝗻: generated data is not automatically good data. Checking every row mattered more than any training setting.

Everything is open: weights on Hugging Face and Kaggle, the dataset with every rejected row, and a one-click notebook. Links in the first comment 👇

Thanks to the Adaption and HackCulture teams for the platform and credits.

#AdaptiveIntelligenceChallenge #Adaption #HackCulture #LLM #FineTuning #DPDP #DataPrivacy #OpenSource #AI #MachineLearning
```

**First comment** (post right after publishing)

```
🎥 Full walkthrough: https://youtu.be/uGi1ToxW7Vk
🤗 Model: https://huggingface.co/boinisaitej/auditguard-adapt-4b
📊 Data: https://huggingface.co/datasets/boinisaitej/auditguard-adapt-data
🏆 Kaggle: https://www.kaggle.com/models/saitejboini/auditguard-adapt
▶️ Free-GPU notebook: https://www.kaggle.com/code/saitejboini/auditguard-adapt-demo
💻 Code: https://github.com/boinisaitej/auditguard-adapt
```

**Order:** YouTube first → copy its link into the LinkedIn first comment → post on LinkedIn → send both links to Claude.
