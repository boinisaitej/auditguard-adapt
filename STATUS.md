# AuditGuard-Adapt: build status

_Updated 2026-12-09 15:41 India Standard Time by `python status_report.py`. Progress: **9/9 steps done.**_

**In one line:** we are training a small offline model that hides private data in contracts and logs,
flags which of 10 DPDP / SLA / security rules are broken, quotes the evidence, and answers in clean JSON.

| Step | What it means | Status | Details |
|---|---|---|---|
| 1. Example cases + final exam | Write study material and a test the model never sees in training | ✅ Done | 100 seed examples, 250 exam questions |
| 2. Adaption expands all seeds | Adaption writes ~2,000 new practice cases | ✅ Done | 2100 rows downloaded · dataset `67173c13…` |
| 3. Quality gate | Check every practice case; fix or throw away bad ones | ✅ Done | 2193 kept / 2700 checked; rejected: label_inconsistent 146, duplicate 100, schema 88, pii_leak 87 |
| 4. Adaption expands contract seeds (fixes weak rules) | Extra practice for the weak contract rules | ✅ Done | done locally instead: 500 seed-template contracts (Adaption run was slow to start; exam templates never used) |
| 5. Fine-tuning (AutoScientist) | The model studies the practice cases | ✅ Done | Qwen/Qwen3.5-4B · run `ab2baed3…` · succeeded | iteration 3.0/3.0 | best win-rate 0.725 |
| 6. 'Before' exam (untrained model) | Score of the original Qwen3.5-4B | ✅ Done | JSON valid 97.2%, violation F1 69.4%, PII recall 55.1%, evidence grounding 83.0% |
| 7. Merge + shrink to 4-bit GGUF | Package the trained model to run offline | ✅ Done | auditguard-adapt-4b-Q4_K_M.gguf (2.7 GB) |
| 8. 'After' exam (fine-tuned model) | Score after training: the improvement judges look for | ✅ Done | JSON valid 100.0%, violation F1 91.0%, PII recall 99.1%, evidence grounding 100.0% |
| 9. Publish to Hugging Face + Kaggle | Release open weights + model card | ✅ Done | huggingface: https://huggingface.co/boinisaitej/auditguard-adapt-4b |

## Credentials

- Adaption API key: ✅ set
- Hugging Face token: ✅ set
- Kaggle token: ✅ set

## Key findings so far

- Adaption's generated data needed cleaning: doubled documents, raw PII copied into evidence quotes,
  and labels that contradict the rulebook. The quality gate repairs what it can fix exactly and rejects the rest
  (counts in step 3; per-row reasons in `data/rejected_rows.jsonl`).
- PII leakage is scored over everything the model writes, not only `redacted_text`: the base model
  leaked a raw Aadhaar number inside an evidence quote during the smoke test.

Deadline: final submission closes **17 Dec 2026, 23:59 IST**.
