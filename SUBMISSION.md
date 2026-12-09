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
| Supporting resources | Try it in one click: https://www.kaggle.com/code/saitejboini/auditguard-adapt-demo · Model card (HF README) · Results: https://github.com/boinisaitej/auditguard-adapt/blob/main/results/final/benchmark.md |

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
  labels contradicting the rulebook (rejected). 2,193 clean rows were kept.
- *AutoScientist:* LoRA SFT of Qwen3.5-4B, 3 iterations, loss on the answer only.
- *Visualize:* Asked Visualize how often each rule appears in the 2,193 training completions. Security rules dominate (SEC-02 767, SEC-01 543, SEC-03 371 rows) while every DPDP/SLA rule has 145 or fewer, and **SLA-03 has the fewest (72)**. That is exactly the one rule that regressed after fine-tuning, so the next data iteration targets SLA-03.

**Results** (250-document holdout, never trained on, phrasing templates disjoint from training, temperature 0):

<!-- RESULTS:START -->
| Model | JSON valid | Violation F1 | PII recall* | Evidence grounding |
|---|---:|---:|---:|---:|
| Regex redactor | 100.0% | 0.0% | 87.5% | n/a |
| Qwen3.5-4B base (Q4_K_M) | 97.2% | 69.4% | 55.1% | 83.0% |
| **AuditGuard-Adapt-4B (Q4_K_M)** | 100.0% | 91.0% | 99.1% | 100.0% |
<!-- RESULTS:END -->

**Fine-tuning vs base:** violation F1 +21.6 pp, PII recall +43.9 pp, JSON validity +2.8 pp.

\*PII leakage is measured over everything the model emits, including evidence quotes, not only the redacted text.

**Reproducible:** `generate_seeds.py` (fixed seed) → `adaption_pipeline.py` → `eval_benchmark.py` →
`export_and_publish.py`. All 39 tests pass.
