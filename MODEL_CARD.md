---
license: apache-2.0
base_model: Qwen/Qwen3.5-4B
language:
- en
pipeline_tag: text-generation
library_name: transformers
tags:
- compliance
- dpdp-act
- pii-redaction
- structured-output
- json
- gguf
- adaption
- autoscientist
---

# AuditGuard-Adapt-4B

**A compact compliance auditor that takes a raw vendor contract clause or a production incident log and
returns one strictly valid JSON report: the text with all PII and credentials redacted, the exact policy
rules it breaks, a verbatim evidence quote for each, and a compliant redline.** Runs offline as a 4-bit GGUF.

Built end to end on [Adaption](https://adaptionlabs.ai) for the Adaptive Intelligence Challenge:
Adaptive Data (Improve + Blueprint + Expand) → AutoScientist → Visualize → open release.

> **Not legal advice.** The model enforces a fixed internal rulebook *derived from* India's DPDP Act, 2023,
> the DPDP Rules, 2025 and common enterprise SLA practice. Treat its output as a first-pass triage for a human reviewer.

## 1. Problem statement

Indian enterprises review thousands of vendor contracts and incident logs under the DPDP Act. Two things go
wrong: risky clauses (offshore transfers, deemed consent, slow breach notification) slip through, and the
review process itself leaks personal data. Pasting a log with Aadhaar numbers or live API keys into a hosted
LLM is a breach in its own right.

AuditGuard-Adapt does both jobs **locally**, in one pass, with machine-checkable output:

| Field | Guarantee |
|---|---|
| `doc_type` | `contract_clause` or `incident_log` |
| `redacted_text` | Aadhaar, PAN, UPI, email, phone, IP, API keys and passwords → `[KIND_REDACTED]`, including obfuscated forms |
| `violations[].rule_id` | One of 10 rules (`DPDP-01..03`, `SLA-01..04`, `SEC-01..03`) |
| `violations[].evidence_quote` | Exact substring of `redacted_text`, so every flag can be audited |
| `violations[].suggested_redline` | Compliant replacement text |
| `is_compliant` | `true` if and only if `violations` is empty |

The rulebook is in [`schema.py`](schema.py) (`POLICY_RULEBOOK`).

## 2. Dataset curation

| Stage | What we did | Rows |
|---|---|---|
| Seed authoring | `generate_seeds.py`: 100 template-built seeds with gold labels built **by construction** (every PII value recorded at insertion, including obfuscated values regexes miss); every label self-checked | 100 |
| Adaption **Adaptive Data (Improve)** | Structured seeds uploaded as prompt (`document`) / completion (gold JSON); prompt rephrasing **disabled** to keep evidence quotes exact | 100 |
| Adaption **Blueprint** | The full rulebook + output contract (`prompts.system_prompt()`) set as the Blueprint for every generated completion | — |
| Adaption **Expand** | `similar_rows` expansion to new contract and log variations (~21 credits) | 2,000 |
| Quality gate | `adaption_pipeline.py clean`: strict schema, zero residual PII, **verbatim-faithful redaction**, evidence grounding, rulebook consistency (SEC-01/SEC-02 vs redaction tags), dedup, and **8-gram Jaccard decontamination against the holdout**. Expand output problems it found: 1,747/2,000 documents duplicated (de-doubled), 763 evidence quotes leaking raw PII (re-redacted exactly), 179 duplicate rule entries (collapsed), 146 rulebook-inconsistent labels, 87 PII leaks, 88 schema errors (rejected) | 1,693 kept of 2,100 |
| Rebalancing | Expand produced mostly security logs (SLA-02 had 4 examples). 500 seed-template contracts (`generate_seeds.py --aug-contracts 500`, never holdout templates) bring every rule to at least 72 examples | 500 |
| v1 SFT set | 1,593 Expand rows + 100 seeds + 500 template contracts | 2,193 |
| Adaption **Visualize** | Asked Visualize how often each rule appears in the 2,193 v1 training completions. Security rules dominate (SEC-02 767, SEC-01 543, SEC-03 371 rows) while every DPDP/SLA rule has 145 or fewer, and **SLA-03 has the fewest (72)**, with zero "sole remedy without exception" violations. That is exactly the one rule that regressed in v1. [Open the Visualize chart](https://adaptionlabs.ai/app/chat/visualize/a6009544-1b35-43a8-859c-73f16a090085). | 2,193 |
| v2 targeted data | 300 SLA-03 rows (including the missing "sole remedy" violation and its compliant trap) + 300 SLA-01 / DPDP-01 contrastive rows from held-out-disjoint templates, plus a second Adaption Expand run on targeted seeds. The gate rejected 777 of those Expand rows for unfaithful redaction, so most new SLA-03 rows come from the templates (SLA-03: 72 → 254 rows; SLA-01: 91 → 202; DPDP-01: 90 → 249) | 735 added |
| **Final SFT set (v2)** | Published at [boinisaitej/auditguard-adapt-data](https://huggingface.co/datasets/boinisaitej/auditguard-adapt-data) as `train_sft.jsonl`, with every rejected row and its reason (v1 set kept as `train_sft_v1.jsonl`) | **2,928** |

**Contamination control.** Each template family is split by index parity: seeds and holdout never share a
phrasing template, so the benchmark measures generalisation to unseen wording.

**Fresh probe** (`data/probe_v2.jsonl`, 60 rows): written after v1 was evaluated, from new templates, and excluded from training by the same decontamination check. It tests whether the v2 fix generalises rather than memorising the holdout.

**Holdout** (`data/holdout_eval.jsonl`, 250 rows, never uploaded for training): 125 contracts and 125 logs;
79 clean, 99 with subtle traps (anonymised data, 12-month liability caps, `sslmode=require`, masked keys,
IP-only logs), 35 multi-PII, 16 with obfuscated PII, and 60 with several violations.

## 3. Training (AutoScientist)

| Setting | Value |
|---|---|
| Base model | `Qwen/Qwen3.5-4B` |
| Method | `instruction` (SFT), LoRA r=32 / alpha=64 on all attention + MLP projections of the language model (vision tower untouched), `train_on_inputs=false` |
| Schedule | 4 epochs, 136 optimizer steps on 2,928 rows (v2) |
| Loss | train 0.281 → **0.011**; held-out eval loss **0.054** (`trainer_state.json`) |
| Iterations / target win-rate | 5 of 5 (run `4bbcf3c3`; v1 was run `ab2baed3`, 3 of 3) / 0.8 |
| Best win-rate | 0.710 (v1: 0.725; AutoScientist's own judge metric, the holdout below is the real test) |
| Best hyperparameters | `{"batch_size": "max", "learning_rate": 0.0002, "lora_alpha": 64, "lora_dropout": 0.05, "lora_r": 32, "lora_trainable_modules": "k_proj,up_proj,o_proj,q_proj,down_proj,v_proj,gate_proj", "lr_scheduler_type": "cosine", "max_grad_norm": 1, "min_lr_ratio": 0.1, "n_epochs": 4, "scheduler_num_cycles": 0.5, "train_on_inputs": false, "training_type": "lora", "warmup_ratio": 0.03, "weight_decay": 0}` |
| Prompt | `prompts.training_prompt()`: a single user turn, identical in training and evaluation |

## 4. Before vs after

Holdout: 250 documents, greedy decoding (temperature 0), same prompt for every model. Reproduce with:

```bash
python eval_benchmark.py --model regex --model ollama:qwen35-4b-base --model ollama:auditguard-adapt --no-think
python eval_benchmark.py --data data/probe_v2.jsonl --model ollama:qwen35-4b-base --model ollama:auditguard-adapt --no-think
```

| Model | JSON Schema Validity | Violation F1 | PII Redaction Recall | Evidence Grounding | Zero-Leak Rows | Exact Rule Set | Verdict Acc. |
|---|---:|---:|---:|---:|---:|---:|---:|
| Regex redactor (no reasoning) | 100.0% | 0.0% | 87.5% | n/a | 93.6% | 31.6% | 31.6% |
| Qwen3.5-4B base (Q4_K_M) | 97.2% | 69.4% | 55.1% | 83.0% | 71.6% | 51.6% | 82.4% |
| AuditGuard-Adapt v1 (Q4_K_M) | **100.0%** | 91.0% | **99.1%** | 100.0% | **99.2%** | 84.8% | 93.2% |
| **AuditGuard-Adapt v2 (Q4_K_M, released)** | 99.2% | **95.5%** | 98.4% | **100.0%** | 98.4% | **92.4%** | **97.2%** |

**v2 vs base:** violation F1 +26.0 pp, PII recall +43.3 pp, exact rule-set match +40.8 pp, evidence grounding +17.0 pp.
**v2 vs v1:** violation F1 +4.5 pp and exact rule-set match +7.6 pp, but JSON validity −0.8 pp (2 of 250 outputs
unparseable) and PII recall −0.7 pp. We release v2 because it is better on the task overall and fixes v1's one
regressed rule; the two small losses are reported here rather than hidden.

**Fresh probe (60 documents, written after v1, never trained on):**

| Model | JSON Validity | Violation F1 | PII Recall | Exact Rule Set |
|---|---:|---:|---:|---:|
| Qwen3.5-4B base | 100.0% | 55.4% | 88.9% | 33.3% |
| AuditGuard-Adapt v1 | 100.0% | 88.3% | 100.0% | 88.3% |
| **AuditGuard-Adapt v2** | 100.0% | **99.1%** | 100.0% | **98.3%** |

All models are evaluated as the same Q4_K_M quantization through Ollama, so the differences are the fine-tunes alone.

### Per-rule violation F1 on the holdout (base → v1 → v2)

| Rule | Base | v1 | v2 |
|---|---:|---:|---:|
| DPDP-01 Cross-border transfer | 61.9% | 88.0% | **100.0%** |
| DPDP-02 Purpose-specific consent | 52.8% | **100.0%** | 96.3% |
| DPDP-03 Retention and erasure | 76.2% | 94.1% | **100.0%** |
| SLA-01 Liability cap | 63.4% | 78.6% | **100.0%** |
| SLA-02 Auto-renewal notice | 60.7% | **90.9%** | 90.3% |
| SLA-03 Uptime and service credits | 70.8% | 58.3% | **91.4%** |
| SLA-04 Breach notification | 73.9% | 90.3% | **92.0%** |
| SEC-01 Credentials in logs | 83.9% | **100.0%** | 96.2% |
| SEC-02 Unmasked identifiers | 66.7% | 90.0% | **95.1%** |
| SEC-03 Insecure transport / auth bypass | 73.3% | 96.0% | **97.1%** |

**The iteration story.** v1 improved nine of ten rules but **SLA-03 regressed** below the base model (10 missed
uptime/service-credit violations, all "sole remedy without exception" clauses). Visualize showed why: SLA-03 had the
fewest training rows (72) and none of that violation. v2 added targeted data and fixed it (58.3% → 91.4%), and SLA-01
and DPDP-01 reached 100%. v2's remaining errors are mostly missed SLA-04 notification-window violations (×7) and 2
invalid JSON outputs. The base model's main failures were leaking raw PII in quotes (API keys ×23, PAN ×18),
ungrounded evidence (×47) and spurious rules; fine-tuning almost eliminates these.

Metric definitions are in the [README](README.md#metrics). An unparseable output counts as **every** PII value
leaked and every violation missed. Per-rule F1 and failure clusters are in `benchmark.md`.

## 5. Offline edge usage

**Try it with no install:** [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/boinisaitej/auditguard-adapt/blob/main/notebooks/auditguard_adapt_colab.ipynb) (free T4 GPU) or the [Kaggle notebook](https://www.kaggle.com/code/saitejboini/auditguard-adapt-demo).
**Any device, no API key:** `ollama run hf.co/boinisaitej/auditguard-adapt-4b-GGUF`.
**Long documents, PDFs and code repos:** `audit_bulk.py` in the repo splits them into model-sized pieces and merges the findings.

**Ollama**

```bash
ollama create auditguard-adapt -f Modelfile      # Modelfile ships in the -GGUF repo
python -c "from prompts import training_prompt; print(training_prompt(open('clause.txt').read()))" \
  | ollama run auditguard-adapt
```

**llama-cpp-python** (CPU-only works; about 2.5 GB RAM)

```python
from llama_cpp import Llama
from prompts import build_messages
from schema import AuditReport

llm = Llama(model_path="auditguard-adapt-4b-Q4_K_M.gguf", n_ctx=8192, verbose=False)
out = llm.create_chat_completion(messages=build_messages(document), temperature=0.0, max_tokens=1536)
report = AuditReport.model_validate_json(out["choices"][0]["message"]["content"])  # raises if invalid
```

**transformers**

```python
from transformers import AutoModelForImageTextToText, AutoTokenizer  # Qwen3.5 checkpoints load with this class
tok = AutoTokenizer.from_pretrained("boinisaitej/auditguard-adapt-4b")
model = AutoModelForImageTextToText.from_pretrained("boinisaitej/auditguard-adapt-4b", dtype="auto", device_map="auto").eval()
ids = tok.apply_chat_template(build_messages(document), add_generation_prompt=True, return_tensors="pt").to(model.device)
print(tok.decode(model.generate(ids, max_new_tokens=1536, do_sample=False)[0, ids.shape[1]:], skip_special_tokens=True))
```

Always validate the output with `AuditReport.model_validate_json` before acting on it.

## 6. Limitations and responsible use

- English only. Hindi and other Indic-language contracts are untested (Adaption Translate is a planned next step).
- Ten fixed rules: clauses outside the rulebook are not flagged, so `is_compliant: true` means "compliant with
  these 10 rules", not "legally safe".
- SLA-04 (breach-notification windows) is now the most-missed rule (7 misses on the holdout). Review notification clauses manually.
- About 1 in 125 outputs may be invalid JSON (2 of 250 on the holdout): always validate, and retry on failure.
- Synthetic training and evaluation data: real contracts are longer and messier. Validate on your own documents.
- Redaction is high-recall but not guaranteed. Keep the regex redactor (`schema.redact`) as a second layer.

## 7. Reproducibility

Everything is in the repository: `generate_seeds.py` (fixed seed `20261208`), `adaption_pipeline.py`
(Adaption run ids in `artifacts/adaption_state.json`), `eval_benchmark.py` and `export_and_publish.py`.
Code: https://github.com/boinisaitej/auditguard-adapt · Data: https://huggingface.co/datasets/boinisaitej/auditguard-adapt-data · Kaggle: https://www.kaggle.com/models/saitejboini/auditguard-adapt · GGUF: https://huggingface.co/boinisaitej/auditguard-adapt-4b-GGUF
