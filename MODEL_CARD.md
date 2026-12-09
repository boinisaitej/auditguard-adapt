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
Adaptive Data (Forge + Blueprint + Expand) → AutoScientist → Visualize → open release.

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
| Adaption **Forge** | Seeds uploaded as prompt (`document`) / completion (gold JSON); prompt rephrasing **disabled** to keep evidence quotes exact | 100 |
| Adaption **Blueprint** | The full rulebook + output contract (`prompts.system_prompt()`) set as the Blueprint for every generated completion | — |
| Adaption **Expand** | `similar_rows` expansion to new contract and log variations (~21 credits) | 2,000 |
| Quality gate | `adaption_pipeline.py clean`: strict schema, zero residual PII, **verbatim-faithful redaction**, evidence grounding, rulebook consistency (SEC-01/SEC-02 vs redaction tags), dedup, and **8-gram Jaccard decontamination against the holdout**. Expand output problems it found: 1,747/2,000 documents duplicated (de-doubled), 763 evidence quotes leaking raw PII (re-redacted exactly), 179 duplicate rule entries (collapsed), 146 rulebook-inconsistent labels, 87 PII leaks, 88 schema errors (rejected) | 1,693 kept of 2,100 |
| Rebalancing | Expand produced mostly security logs (SLA-02 had 4 examples). 500 seed-template contracts (`generate_seeds.py --aug-contracts 500`, never holdout templates) bring every rule to at least 72 examples | 500 |
| **Final SFT set** | Published at [boinisaitej/auditguard-adapt-data](https://huggingface.co/datasets/boinisaitej/auditguard-adapt-data), with every rejected row and its reason | **2,193** |
| Adaption **Visualize** | Explored `train_sft` and `rejected_rows` by rule, doc type and rejection reason: _TODO: insights + Collection link_ | — |

**Contamination control.** Each template family is split by index parity: seeds and holdout never share a
phrasing template, so the benchmark measures generalisation to unseen wording.

**Holdout** (`data/holdout_eval.jsonl`, 250 rows, never uploaded for training): 125 contracts and 125 logs;
79 clean, 99 with subtle traps (anonymised data, 12-month liability caps, `sslmode=require`, masked keys,
IP-only logs), 35 multi-PII, 16 with obfuscated PII, and 60 with several violations.

## 3. Training (AutoScientist)

| Setting | Value |
|---|---|
| Base model | `Qwen/Qwen3.5-4B` |
| Method | `instruction` (SFT), LoRA r=32 / alpha=64 on all attention + MLP projections of the language model (vision tower untouched), `train_on_inputs=false` |
| Schedule | 4 epochs, 96 optimizer steps on 2,193 rows |
| Loss | train 0.275 → **0.018**; held-out eval loss **0.059** (`trainer_state.json`) |
| Iterations / target win-rate | <!-- RUN:iters -->_TODO_<!-- /RUN --> / 0.8 |
| Best win-rate | <!-- RUN:winrate -->_TODO_<!-- /RUN --> |
| Best hyperparameters | <!-- RUN:hparams -->_TODO_<!-- /RUN --> |
| Prompt | `prompts.training_prompt()`: a single user turn, identical in training and evaluation |

## 4. Before vs after

Holdout: 250 documents, greedy decoding (temperature 0), same prompt for every model. Reproduce with:

```bash
python eval_benchmark.py --model regex --model ollama:qwen35-4b-base --model ollama:auditguard-adapt --no-think
```

<!-- RESULTS:START -->
| Model | JSON Schema Validity | Violation F1 | PII Redaction Recall | Evidence Grounding | Zero-Leak Rows | Verdict Acc. |
|---|---:|---:|---:|---:|---:|---:|
| Regex redactor (no reasoning) | _TODO_ | _TODO_ | _TODO_ | _TODO_ | _TODO_ | _TODO_ |
| Qwen3.5-4B base (Q4_K_M) | _TODO_ | _TODO_ | _TODO_ | _TODO_ | _TODO_ | _TODO_ |
| **AuditGuard-Adapt-4B (Q4_K_M)** | _TODO_ | _TODO_ | _TODO_ | _TODO_ | _TODO_ | _TODO_ |
<!-- RESULTS:END -->

Both models are evaluated as the same Q4_K_M quantization through Ollama, so the difference is the fine-tune alone.

Metric definitions are in the [README](README.md#metrics). An unparseable output counts as **every** PII value
leaked and every violation missed. Per-rule F1 and failure clusters are in `benchmark.md`.

## 5. Offline edge usage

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
from transformers import AutoModelForCausalLM, AutoTokenizer
tok = AutoTokenizer.from_pretrained("<user>/auditguard-adapt-4b")
model = AutoModelForCausalLM.from_pretrained("<user>/auditguard-adapt-4b", torch_dtype="auto", device_map="auto")
ids = tok.apply_chat_template(build_messages(document), add_generation_prompt=True, return_tensors="pt").to(model.device)
print(tok.decode(model.generate(ids, max_new_tokens=1536, do_sample=False)[0, ids.shape[1]:], skip_special_tokens=True))
```

Always validate the output with `AuditReport.model_validate_json` before acting on it.

## 6. Limitations and responsible use

- English only. Hindi and other Indic-language contracts are untested (Adaption Translate is a planned next step).
- Ten fixed rules: clauses outside the rulebook are not flagged, so `is_compliant: true` means "compliant with
  these 10 rules", not "legally safe".
- Synthetic training and evaluation data: real contracts are longer and messier. Validate on your own documents.
- Redaction is high-recall but not guaranteed. Keep the regex redactor (`schema.redact`) as a second layer.

## 7. Reproducibility

Everything is in the repository: `generate_seeds.py` (fixed seed `20261208`), `adaption_pipeline.py`
(Adaption run ids in `artifacts/adaption_state.json`), `eval_benchmark.py` and `export_and_publish.py`.
Code: https://github.com/boinisaitej/auditguard-adapt · Data: https://huggingface.co/datasets/boinisaitej/auditguard-adapt-data · Kaggle: https://www.kaggle.com/models/saitejboini/auditguard-adapt · GGUF: https://huggingface.co/boinisaitej/auditguard-adapt-4b-GGUF
