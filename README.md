# AuditGuard-Adapt

A compact fine-tuned LLM that reads a vendor contract clause (DPDP Act 2023 / enterprise SLA) or a
production incident log and returns **one strict JSON object**: the text with all PII and credentials
redacted, the exact rules it breaks from a fixed 10-rule rulebook, grounded evidence quotes and a
compliant redline for each.

Built for the Adaption Adaptive Intelligence Challenge (Adaptive Data: Improve + Blueprint + Expand → AutoScientist → Visualize → release).
Visualize chart of the training data's rule coverage: https://adaptionlabs.ai/app/chat/visualize/a6009544-1b35-43a8-859c-73f16a090085

**Results** (250-document holdout, never trained on): violation F1 69.4% (base Qwen3.5-4B) → 91.0% (v1) → **95.5% (v2, released)**,
PII redaction recall 55.1% → 98.4%. On a fresh 60-document probe v2 reaches 99.1% F1. Full tables: [MODEL_CARD.md](MODEL_CARD.md),
`results/final_v2/benchmark.md`, `results/probe_v2_v2/benchmark.md`.

**Data:** [boinisaitej/auditguard-adapt-data](https://huggingface.co/datasets/boinisaitej/auditguard-adapt-data) (synthetic; regenerate holdout + seeds with `python generate_seeds.py`).

## Layout

| File | Purpose |
|---|---|
| `schema.py` | `AuditReport` / `ViolationItem` contract, `POLICY_RULEBOOK` (10 rules), reference PII redactor, `EvalRecord` |
| `prompts.py` | Canonical prompt shared by training seeds and evaluation |
| `eval_benchmark.py` | Multi-model benchmark harness (HF, Ollama, OpenAI-compatible, saved predictions) |
| `generate_seeds.py` | `data/holdout_eval.jsonl` (250) + `data/adaption_seeds.jsonl` (100), template-disjoint, self-checked |
| `adaption_pipeline.py` | Adaption SDK: upload seeds → Adaptive Data (Blueprint + Expand) → quality gate → AutoScientist → checkpoint |
| `export_and_publish.py` | LoRA merge, GGUF Q4_K_M, offline verification, HF + Kaggle upload (dry run unless `--yes`) |
| `export_sheets.py` | CSVs in `results/sheets/` for Google Sheets review |
| `MODEL_CARD.md` | Release model card (published as the HF README) |

## Try it

* **Video walkthrough (5:43):** https://youtu.be/uGi1ToxW7Vk
* **One click, free GPU:** [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/boinisaitej/auditguard-adapt/blob/main/notebooks/auditguard_adapt_colab.ipynb) (Google Colab, model downloaded from Hugging Face, no account or key needed)
  or the Kaggle notebook https://www.kaggle.com/code/saitejboini/auditguard-adapt-demo (both built by `kaggle_notebook.py`).
* **Any device, no API key:** install [Ollama](https://ollama.com), then `ollama run hf.co/boinisaitej/auditguard-adapt-4b-GGUF`.
* **Offline:** `ollama create auditguard-adapt -f Modelfile` with the GGUF from https://huggingface.co/boinisaitej/auditguard-adapt-4b-GGUF, then `python audit.py --demo` or `python audit.py my_log.txt`.
* **Web app (local, offline):** `python app.py`, then open http://localhost:7860: paste a clause or log and click Audit.
* **Long documents, PDFs, folders and code repos:** in the web app, click *Choose files* / *Choose folder* (or drag and drop),
  or from the terminal: `python audit_bulk.py contract.pdf path/to/repo --out report`. Either way the input
  is split into clause/log-sized pieces (the size the model was trained on), each piece is audited, and you get one
  report (`report.json` + `report.csv` with file, page and line for every finding; evidence stays redacted).
  On the samples in `examples/` (a 10-clause contract PDF and a small repo) it finds all 10 planted violations,
  with no false alarms, in 91 s on a 4 GB laptop GPU.
  Reads PDF (text layer), Word `.docx`, text, logs, code and config (text files up to 20 MB each; web upload up to
  25 MB / 500 files). Identical pieces (repeated log blocks) are audited once; a broken or unsupported file is
  listed as skipped with the reason instead of stopping the run; a long web-app audit can be stopped and still
  reports what it finished. Scanned PDFs need OCR first (e.g. `ocrmypdf`).
* **Hackathon video:** `python video/make_hackathon_video.py`, then `npx remotion render Hackathon` in `video/remotion` (older walkthrough: `python video/make_video.py`).

## Quickstart

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pytest -q                                            # harness self-tests, no GPU needed

python generate_seeds.py
python eval_benchmark.py --model regex --model oracle                       # sanity: oracle must be 100%
python eval_benchmark.py --model Qwen/Qwen2.5-1.5B-Instruct \
                         --model ollama:auditguard-adapt:q4_k_m             # baseline vs fine-tuned
```

## Metrics

All computed with greedy decoding (temperature 0.0). Unparseable outputs count as zero violations
predicted and **every** PII value leaked, so a model cannot gain by failing to answer.

| Metric | Definition |
|---|---|
| JSON Schema Validity | Output (one optional wrapping code fence tolerated) passes strict `AuditReport` validation |
| Violation F1 | Micro-F1 over per-document `rule_id` sets (exact id match) |
| PII Redaction Recall | Share of ground-truth PII values absent from **everything the model emits** (`redacted_text`, evidence quotes, redlines), also catching re-spaced/re-punctuated variants |
| Evidence Grounding | Share of predicted `evidence_quote`s that are exact substrings of the model's own `redacted_text` |
| Zero-Leak Rows | Documents with no ground-truth leak **and** no residual regex-detectable PII copied from the input |
| Exact Rule-Set Match / Verdict Acc. | Document-level rule-set equality / `is_compliant` accuracy |

Per-row failures (`missed_rule:SLA-02`, `pii_leak:AADHAAR`, `ungrounded_evidence`, ...) go to
`results/failures.jsonl` for failure-cluster analysis (and upload to Adaption Visualize).

## How this was built

Designed, run and evaluated by Boini Sai Teja for the Adaption Adaptive Intelligence Challenge.
Data expansion and fine-tuning ran on [Adaption](https://adaptionlabs.ai) (Adaptive Data + AutoScientist).
The code was written with Claude Code as an AI pair-programmer; every number in this repo comes from the scripts here
and can be reproduced. Base model: Qwen/Qwen3.5-4B (Apache-2.0). Code and weights: Apache-2.0 (see `LICENSE`).
