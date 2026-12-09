#!/usr/bin/env python3
"""Build (and optionally publish) the one-click Kaggle demo notebook for AuditGuard-Adapt.

    python kaggle_notebook.py                       # writes notebooks/auditguard_adapt_demo.ipynb
    python kaggle_notebook.py --push --kaggle-handle saitejboini/auditguard-adapt --yes

The notebook runs on Kaggle's free T4 GPU: it attaches the published model, audits sample
documents, validates every answer against the strict schema, and scores a slice of the holdout.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

REPO = "https://github.com/boinisaitej/auditguard-adapt"
DATA = "boinisaitej/auditguard-adapt-data"
OUT = Path("notebooks/auditguard_adapt_demo.ipynb")
OUT_COLAB = Path("notebooks/auditguard_adapt_colab.ipynb")
HF_MODEL = "boinisaitej/auditguard-adapt-4b"


def md(text: str) -> dict:
    return {"cell_type": "markdown", "metadata": {}, "source": text.strip("\n").splitlines(keepends=True)}


def code(text: str) -> dict:
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
            "source": text.strip("\n").splitlines(keepends=True)}  # fmt: skip


def cells(handle: str, platform: str = "kaggle") -> list[dict]:
    colab = platform == "colab"
    work = "/content" if colab else "/kaggle/working"
    where = "Google Colab's free T4 GPU (Runtime > Change runtime type > T4 GPU)" if colab else "Kaggle's free GPU"
    if colab:
        load = f'from huggingface_hub import snapshot_download\nmodel_dir = snapshot_download("{HF_MODEL}")  # public: no token needed'
    else:
        load = f'import kagglehub\nmodel_dir = kagglehub.model_download("{handle}/transformers/default")'
    return [
        md(f"""
# AuditGuard-Adapt-4B: offline privacy and security auditor

A **Qwen3.5-4B** fine-tuned with [Adaption](https://adaptionlabs.ai) (Adaptive Data + AutoScientist) to read a contract
clause or an incident log, **redact personal data and credentials**, and **flag violations** of a 10-rule
DPDP / SLA / security rulebook, answering in **strict JSON**.

This notebook runs on {where}: **Run All** takes about 5 minutes.

* Code: {REPO}
* Data: https://huggingface.co/datasets/{DATA}
* Every document below is synthetic; all personal data in it is fake.
"""),
        code(f"""
# Recent transformers is needed for the Qwen3.5 architecture.
!pip -q install -U "transformers>=4.57" accelerate pydantic
!git clone -q --depth 1 {REPO} {work}/auditguard-adapt
import sys; sys.path.insert(0, "{work}/auditguard-adapt")
"""),
        code(f"""
import torch
from transformers import AutoModelForImageTextToText, AutoTokenizer

{load}
tok = AutoTokenizer.from_pretrained(model_dir)
model = AutoModelForImageTextToText.from_pretrained(model_dir, dtype=torch.float16, device_map="cuda").eval()
print("loaded", model_dir)
"""),
        md("## Audit a document\n`audit()` builds the exact training prompt (rulebook + JSON contract), decodes greedily, and validates the answer with the project's Pydantic schema."),
        code("""
import json
from prompts import build_messages
from schema import AuditReport

def audit(document: str, max_new_tokens: int = 1024) -> AuditReport:
    prompt = tok.apply_chat_template(build_messages(document), tokenize=False,
                                     add_generation_prompt=True, enable_thinking=False)
    inputs = tok(prompt, return_tensors="pt").to(model.device)
    with torch.no_grad():
        out = model.generate(**inputs, max_new_tokens=max_new_tokens, do_sample=False)
    text = tok.decode(out[0, inputs["input_ids"].shape[1]:], skip_special_tokens=True)
    return AuditReport.model_validate_json(text)   # raises if the JSON breaks the schema

def show(report: AuditReport) -> None:
    print(json.dumps(report.model_dump(), indent=2, ensure_ascii=False))
"""),
        md("### 1. An incident log that leaks a password and an Aadhaar number"),
        code("""
log = '''2026-03-02T10:14:07Z INFO  [auth-gateway] login ok user_id=usr_81kq
2026-03-02T10:14:09Z DEBUG [auth-gateway] retry with password=Winter@2026! for user ravi.kumar@example.in
2026-03-02T10:14:11Z WARN  [kyc-service] verification failed aadhaar=4821 7730 5196 phone=+91 98450 12345'''
show(audit(log))
"""),
        md("### 2. A contract clause that moves personal data abroad without safeguards"),
        code("""
clause = ('12.3 The Processor may transfer Customer personal data to any of its affiliates or sub-processors '
          'outside India at its discretion, without notice to the Customer and without any contractual '
          'safeguards. Contact for data matters: priya.sharma@example.in.')
show(audit(clause))
"""),
        md("### 3. A compliant clause (a 'trap': it mentions transfers, but with safeguards)"),
        code("""
ok = ('12.3 Personal data shall be processed only within India. Any transfer outside India requires the '
      "Customer's prior written approval and is limited to countries not restricted by the Central Government.")
show(audit(ok))
"""),
        md("## Score it on held-out documents\nThe same benchmark used for the model card, on a 25-document slice of the 250-document holdout (never seen in training). The full run is in `results/final/benchmark.md` in the repo."),
        code(f"""
# free the demo copy of the model: the benchmark below loads its own
import gc
del model; gc.collect(); torch.cuda.empty_cache()
from huggingface_hub import hf_hub_download
holdout = hf_hub_download("{DATA}", "holdout_eval.jsonl", repo_type="dataset")
%cd {work}/auditguard-adapt
!python eval_benchmark.py --model regex --model hf:{{model_dir}} --data {{holdout}} --limit 25 --no-think --out-dir {work}/results
"""),
    ]


def build(handle: str) -> Path:
    for platform, out in (("kaggle", OUT), ("colab", OUT_COLAB)):
        meta = {"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"},
                "language_info": {"name": "python"}}  # fmt: skip
        if platform == "colab":
            meta.update(accelerator="GPU", colab={"gpuType": "T4", "provenance": []})
        nb = {"cells": cells(handle, platform), "metadata": meta, "nbformat": 4, "nbformat_minor": 5}
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(nb, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return OUT


def push(handle: str, private: bool) -> str:
    from kagglehub.clients import build_kaggle_client
    from kagglehub.exceptions import handle_mutate_call
    from kagglesdk.kernels.types.kernels_api_service import ApiSaveKernelRequest

    owner = handle.split("/")[0]
    slug = f"{owner}/auditguard-adapt-demo"
    req = ApiSaveKernelRequest()
    req.slug = slug
    req.new_title = "AuditGuard-Adapt demo"
    req.text = OUT.read_text(encoding="utf-8")
    req.language, req.kernel_type = "python", "notebook"
    req.is_private = private
    req.enable_gpu, req.enable_internet = True, True
    req.model_data_sources = [f"{handle}/transformers/default"]
    req.category_ids = []
    with build_kaggle_client() as api:
        res = handle_mutate_call(lambda: api.kernels.kernels_api_client.save_kernel(req))
    err = getattr(res, "error", None)
    if err:
        raise SystemExit(f"Kaggle rejected the notebook: {err}")
    url = getattr(res, "url", None) or f"https://www.kaggle.com/code/{slug}"
    print(f"notebook -> {url}")
    return url


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kaggle-handle", default="saitejboini/auditguard-adapt")
    ap.add_argument("--push", action="store_true", help="upload the notebook to Kaggle (needs --yes)")
    ap.add_argument("--private", action="store_true")
    ap.add_argument("--yes", action="store_true")
    args = ap.parse_args()
    build(args.kaggle_handle)
    print(f"wrote {OUT} and {OUT_COLAB}")
    if args.push:
        if not args.yes:
            raise SystemExit("dry run: add --yes to upload the notebook to Kaggle")
        from envfile import load_env

        load_env()
        push(args.kaggle_handle, args.private)


if __name__ == "__main__":
    main()
