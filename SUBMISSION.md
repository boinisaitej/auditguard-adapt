# HackCulture submission: AuditGuard-Adapt

Copy these fields into the HackCulture form (window: **10 Dec 2026 18:00 IST → 17 Dec 23:59 IST**;
**cannot be edited after submitting**, so submit only after `python finalize_docs.py` reports all placeholders filled). Optional: add your YouTube
explainer link and LinkedIn post link to *Supporting resources* if you have posted them.

## Links

| Field | Value |
|---|---|
| Hugging Face (weights) | https://huggingface.co/boinisaitej/auditguard-adapt-4b |
| Hugging Face (GGUF, offline) | https://huggingface.co/boinisaitej/auditguard-adapt-4b-GGUF |
| Kaggle | https://www.kaggle.com/models/saitejboini/auditguard-adapt |
| Dataset | https://huggingface.co/datasets/boinisaitej/auditguard-adapt-data |
| Project repository | https://github.com/boinisaitej/auditguard-adapt |
| Supporting resources | Demo video (5:43): https://youtu.be/uGi1ToxW7Vk · Adaption Visualize chart: https://adaptionlabs.ai/app/chat/visualize/a6009544-1b35-43a8-859c-73f16a090085 · Try it in one click: https://www.kaggle.com/code/saitejboini/auditguard-adapt-demo · Model card (HF README) · Results: https://github.com/boinisaitej/auditguard-adapt/blob/main/results/final_v2/benchmark.md |

## Idea description (paste as-is)

**AuditGuard-Adapt** is a compact (4B, runs offline as a 2.7 GB 4-bit GGUF) compliance auditor for Indian
enterprises. It reads a raw vendor contract clause or a production incident log and returns one strictly valid
JSON report:

- the text with every Aadhaar, PAN, UPI ID, email, phone, IP, API key and password redacted (including
  obfuscated forms like "name dot surname at domain dot in"),
- the exact rules broken from a fixed 10-rule rulebook derived from the DPDP Act 2023, DPDP Rules 2025 and
  enterprise SLA/security practice,
- a verbatim evidence quote for each violation and a compliant redline.

**Why it matters.** Reviewing contracts and logs under the DPDP Act is slow, and pasting logs that contain
Aadhaar numbers or live keys into a hosted LLM is itself a breach. AuditGuard-Adapt does the review locally, and
every output is machine-checkable.

**How we used Adaption.**
- *Adaptive Data (Improve + Blueprint + Expand):* 100 hand-designed seeds were expanded to 2,100 rows, with the
  full rulebook as the Blueprint.
- *Quality gate:* every generated row was checked for strict schema, zero residual PII, evidence grounding,
  verbatim-faithful redaction and rulebook consistency. The gate found and fixed real issues in the generated
  data: 1,747 doubled documents, 763 evidence quotes that leaked raw PII (re-redacted exactly), and 146
  labels contradicting the rulebook (rejected). 2,193 clean rows were kept for v1.
- *AutoScientist:* LoRA SFT of Qwen3.5-4B, loss on the answer only: v1 (3 iterations, 2,193 rows) and v2 (5 iterations, 2,928 rows).
- *Visualize:* Asked Visualize how often each rule appears in the 2,193 training completions. Security rules dominate (SEC-02 767, SEC-01 543, SEC-03 371 rows) while every DPDP/SLA rule has 145 or fewer, and **SLA-03 has the fewest (72)**. That is exactly the one rule that regressed in v1 (70.8% → 58.3%), and none of its rows showed the "sole remedy without exception" violation the model kept missing. Visualize chart: https://adaptionlabs.ai/app/chat/visualize/a6009544-1b35-43a8-859c-73f16a090085

- *Iteration (v2):* 600 targeted rows for SLA-03, SLA-01 and DPDP-01 plus a second Adaption Expand run on targeted seeds. The gate rejected 777 of those Expand rows for unfaithful redaction, so most new SLA-03 rows came from the targeted templates (SLA-03: 72 → 254 rows). AutoScientist trained v2 on 2,928 rows; it fixed SLA-03 (58.3% → 91.4%) and is the released model.

**Results** (250-document holdout, never trained on, phrasing templates disjoint from training, temperature 0):

| Model | JSON valid | Violation F1 | PII recall* | Evidence grounding | Exact rule set |
|---|---:|---:|---:|---:|---:|
| Regex redactor | 100.0% | 0.0% | 87.5% | n/a | 31.6% |
| Qwen3.5-4B base (Q4_K_M) | 97.2% | 69.4% | 55.1% | 83.0% | 51.6% |
| AuditGuard-Adapt v1 (Q4_K_M) | 100.0% | 91.0% | 99.1% | 100.0% | 84.8% |
| **AuditGuard-Adapt v2 (Q4_K_M, released)** | 99.2% | **95.5%** | 98.4% | 100.0% | **92.4%** |

**v2 vs base:** violation F1 +26.0 pp, PII recall +43.3 pp. **v2 vs v1:** F1 +4.5 pp, SLA-03 58.3% → 91.4%,
with small trade-offs reported openly (JSON validity −0.8 pp, PII recall −0.7 pp).
**Fresh 60-document probe** (written after v1, never trained on): F1 base 55.4% → v1 88.3% → **v2 99.1%**.

\*PII leakage is measured over everything the model emits, including evidence quotes, not only the redacted text.

**Reproducible:** `generate_seeds.py` (fixed seed) → `adaption_pipeline.py` → `eval_benchmark.py` →
`export_and_publish.py`. All 46 tests pass.
