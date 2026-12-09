#!/usr/bin/env python3
"""Merge -> GGUF Q4_K_M -> local verification -> publish to Hugging Face and Kaggle.

Steps (run all, or pick with --steps):
  merge    LoRA adapter from AutoScientist + base model -> artifacts/merged (safetensors)
  gguf     llama.cpp convert_hf_to_gguf.py (f16) + llama-quantize -> artifacts/gguf/*-Q4_K_M.gguf
  verify   offline llama-cpp-python inference on the holdout set, scored like eval_benchmark.py
  publish  upload merged weights, GGUF, MODEL_CARD.md and benchmark results to HF + Kaggle

Publishing is a DRY RUN unless --yes is given (uploads are public and outward-facing).

Auth: HF_TOKEN (or `hf auth login`); KAGGLE_USERNAME + KAGGLE_KEY (or ~/.kaggle/kaggle.json).

Example:
  python export_and_publish.py --base-model Qwen/Qwen3.5-4B --checkpoint artifacts/checkpoint \
      --llama-cpp ../llama.cpp --hf-repo <user>/auditguard-adapt-4b \
      --kaggle-handle <user>/auditguard-adapt --yes
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ART = Path("artifacts")
MERGED = ART / "merged"
GGUF_DIR = ART / "gguf"


def run(cmd: list[str]) -> None:
    print("$", " ".join(cmd))
    subprocess.run(cmd, check=True)


# --------------------------------------------------------------------------- #
# merge
# --------------------------------------------------------------------------- #


def step_merge(args: argparse.Namespace) -> None:
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    ckpt = Path(args.checkpoint)
    adapter_cfg = next(ckpt.rglob("adapter_config.json"), None)
    if adapter_cfg is None:
        print(f"{ckpt} has no adapter_config.json: treating it as full weights")
        src = next(ckpt.rglob("config.json")).parent
        shutil.copytree(src, MERGED, dirs_exist_ok=True)
        return

    from peft import PeftModel

    adapter_dir = adapter_cfg.parent
    # Load the base with the class the adapter was trained on: Qwen3.5 is a vision-language
    # model (Qwen3_5ForConditionalGeneration) whose LoRA keys live under model.language_model.*.
    arch = json.loads((adapter_dir / "config.json").read_text()).get("architectures", [""])[0] \
        if (adapter_dir / "config.json").exists() else ""
    if arch.endswith("ForConditionalGeneration"):
        from transformers import AutoModelForImageTextToText as AutoBase
    else:
        AutoBase = AutoModelForCausalLM

    print(f"merging LoRA {adapter_dir} into {args.base_model} ({arch or 'causal LM'})")
    base = AutoBase.from_pretrained(args.base_model, dtype=torch.bfloat16, device_map="cpu", low_cpu_mem_usage=True)
    model = PeftModel.from_pretrained(base, adapter_dir).merge_and_unload()
    MERGED.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(MERGED, safe_serialization=True, max_shard_size="4GB")
    if (adapter_dir / "tokenizer.json").exists():
        # Ship the exact tokenizer / chat template / processor files AutoScientist trained with.
        for name in ("tokenizer.json", "tokenizer_config.json", "special_tokens_map.json", "chat_template.jinja",
                     "preprocessor_config.json", "processor_config.json"):  # fmt: skip
            if (adapter_dir / name).exists():
                shutil.copy(adapter_dir / name, MERGED / name)
    else:
        AutoTokenizer.from_pretrained(args.base_model).save_pretrained(MERGED)
    print(f"merged model -> {MERGED}")


# --------------------------------------------------------------------------- #
# gguf
# --------------------------------------------------------------------------- #


def _quantize_bin(llama_cpp: Path) -> Path:
    names = ["llama-quantize.exe", "llama-quantize"]
    for d in [llama_cpp / "build" / "bin" / "Release", llama_cpp / "build" / "bin", llama_cpp]:
        for n in names:
            if (d / n).exists():
                return d / n
    if found := shutil.which("llama-quantize"):
        return Path(found)
    sys.exit(f"llama-quantize not found under {llama_cpp}; build llama.cpp or put a release binary on PATH")


OLLAMA_EXE = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"


def _ollama() -> str:
    return str(OLLAMA_EXE) if OLLAMA_EXE.exists() else (shutil.which("ollama") or "ollama")


def _ollama_blob(model: str) -> Path:
    """Path of the quantized weights blob behind an Ollama model."""
    out = subprocess.run([_ollama(), "show", "--modelfile", model], capture_output=True, text=True, check=True).stdout
    for line in out.splitlines():
        if line.startswith("FROM ") and "sha256" in line:
            return Path(line[5:].strip())
    sys.exit(f"could not locate the weights blob for {model}")


def step_gguf(args: argparse.Namespace) -> None:
    """HF safetensors -> F16 GGUF (llama.cpp converter) -> Q4_K_M.

    Quantizer: 'ollama' (default; `ollama create --quantize`, no native build needed) or
    'llama-quantize' (llama.cpp binary). Both produce a standard llama.cpp GGUF.
    """
    llama_cpp = Path(args.llama_cpp)
    converter = llama_cpp / "convert_hf_to_gguf.py"
    if not converter.exists():
        sys.exit(f"{converter} not found: git clone https://github.com/ggml-org/llama.cpp {llama_cpp}")
    GGUF_DIR.mkdir(parents=True, exist_ok=True)
    f16 = GGUF_DIR / f"{args.name}-F16.gguf"
    q4 = GGUF_DIR / f"{args.name}-{args.quant}.gguf"
    run([sys.executable, str(converter), str(MERGED), "--outfile", str(f16), "--outtype", "f16"])

    if args.quantizer == "llama-quantize":
        run([str(_quantize_bin(llama_cpp)), str(f16), str(q4), args.quant])
    else:
        staging = GGUF_DIR / "Modelfile.f16"
        staging.write_text(f"FROM ./{f16.name}\nPARAMETER temperature 0\nPARAMETER num_ctx 8192\n", encoding="utf-8")
        run([_ollama(), "create", args.ollama_name, "--quantize", args.quant.lower(), "-f", str(staging)])
        shutil.copyfile(_ollama_blob(args.ollama_name), q4)
        staging.unlink()
    if not args.keep_f16:
        f16.unlink()
    (GGUF_DIR / "Modelfile").write_text(
        f"FROM ./{q4.name}\nPARAMETER temperature 0\nPARAMETER num_ctx 8192\n", encoding="utf-8"
    )
    print(f"GGUF -> {q4} ({q4.stat().st_size / 1e9:.2f} GB); Ollama model: {args.ollama_name}")


# --------------------------------------------------------------------------- #
# verify
# --------------------------------------------------------------------------- #


def step_verify(args: argparse.Namespace) -> None:
    """Offline smoke test of the quantized model through Ollama, scored exactly like eval_benchmark."""
    import eval_benchmark as eb

    records = eb.load_records(Path(args.data), args.verify_limit)
    backend = eb.OllamaBackend(
        args.ollama_name, "http://127.0.0.1:11434", json_mode=False, no_think=args.no_think,
        workers=1, timeout=600, max_new_tokens=1536,
    )  # fmt: skip
    start = time.perf_counter()
    outputs = backend.generate(records)
    elapsed = time.perf_counter() - start

    pred_path = Path("results/predictions") / f"gguf-{args.quant}.jsonl"
    pred_path.parent.mkdir(parents=True, exist_ok=True)
    pred_path.write_text(
        "".join(json.dumps({"id": r.id, "output": o}, ensure_ascii=False) + "\n" for r, o in zip(records, outputs)),
        encoding="utf-8",
    )
    rows = [eb.score_row(r, o) for r, o in zip(records, outputs, strict=True)]
    summary = eb.summarize(f"gguf:{args.ollama_name}", rows, elapsed)
    print(eb.render_markdown([summary], Path(args.data)))
    print(f"predictions -> {pred_path} (rescore with: eval_benchmark.py --model file:{pred_path})")
    if (summary.json_validity or 0) < args.min_validity:
        sys.exit(f"GGUF JSON validity {summary.json_validity:.1f}% < {args.min_validity}%: not publishing a broken quant")


# --------------------------------------------------------------------------- #
# publish
# --------------------------------------------------------------------------- #


def _release_dir(args: argparse.Namespace) -> Path:
    """Stage what goes into the release: model card as README + reproducibility files."""
    if not (MERGED / "config.json").exists():
        sys.exit(f"{MERGED} has no model yet; run the merge step after `adaption_pipeline.py download`")
    stage = ART / "release"
    if stage.exists():
        shutil.rmtree(stage)
    shutil.copytree(MERGED, stage)
    shutil.copy("MODEL_CARD.md", stage / "README.md")
    for extra in ["results/benchmark.md", "results/summary.json", "schema.py", "prompts.py", "eval_benchmark.py"]:
        if Path(extra).exists():
            shutil.copy(extra, stage / Path(extra).name)
    return stage


def _record_published(**links: str) -> None:
    """Remember release URLs in artifacts/adaption_state.json (read by status_report.py)."""
    state_path = ART / "adaption_state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    state["published"] = state.get("published", {}) | links
    state_path.write_text(json.dumps(state, indent=2))


def step_publish(args: argparse.Namespace) -> None:
    stage = _release_dir(args)
    gguf_files = sorted(GGUF_DIR.glob("*.gguf"))
    files = sorted(p.relative_to(stage).as_posix() for p in stage.rglob("*") if p.is_file())
    print(f"release payload ({stage}): {files}")
    print(f"GGUF: {[g.name for g in gguf_files]}")

    if not args.yes:
        print("DRY RUN: nothing uploaded. Re-run with --yes to publish publicly.")
        return

    if args.hf_repo:
        from huggingface_hub import HfApi

        api = HfApi()
        api.create_repo(args.hf_repo, repo_type="model", exist_ok=True, private=args.private)
        api.upload_folder(folder_path=str(stage), repo_id=args.hf_repo, commit_message="AuditGuard-Adapt release")
        if gguf_files:
            gguf_repo = f"{args.hf_repo}-GGUF"
            api.create_repo(gguf_repo, repo_type="model", exist_ok=True, private=args.private)
            for g in gguf_files + [GGUF_DIR / "Modelfile"]:
                api.upload_file(path_or_fileobj=str(g), path_in_repo=g.name, repo_id=gguf_repo)
            api.upload_file(path_or_fileobj="MODEL_CARD.md", path_in_repo="README.md", repo_id=gguf_repo)
        print(f"Hugging Face: https://huggingface.co/{args.hf_repo}")
        _record_published(huggingface=f"https://huggingface.co/{args.hf_repo}")

    if args.kaggle_handle:
        import kagglehub

        if not (os.environ.get("KAGGLE_USERNAME") or Path.home().joinpath(".kaggle", "kaggle.json").exists()):
            kagglehub.login()
        kagglehub.model_upload(
            f"{args.kaggle_handle}/transformers/default", str(stage),
            license_name=args.license, version_notes=args.version_notes,
        )  # fmt: skip
        if gguf_files:
            gguf_stage = ART / "release-gguf"
            gguf_stage.mkdir(exist_ok=True)
            for g in gguf_files + [GGUF_DIR / "Modelfile", Path("MODEL_CARD.md")]:
                shutil.copy(g, gguf_stage / g.name)
            kagglehub.model_upload(
                f"{args.kaggle_handle}/gguf/{args.quant.lower()}", str(gguf_stage),
                license_name=args.license, version_notes=args.version_notes,
            )  # fmt: skip
        print(f"Kaggle: https://www.kaggle.com/models/{args.kaggle_handle}")
        _record_published(kaggle=f"https://www.kaggle.com/models/{args.kaggle_handle}")


# --------------------------------------------------------------------------- #

STEPS = {"merge": step_merge, "gguf": step_gguf, "verify": step_verify, "publish": step_publish}


def main(argv: list[str] | None = None) -> None:
    from envfile import load_env

    load_env()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--steps", nargs="+", choices=list(STEPS), default=list(STEPS))
    p.add_argument("--base-model", default="Qwen/Qwen3.5-4B")
    p.add_argument("--checkpoint", default=str(ART / "checkpoint"))
    p.add_argument("--name", default="auditguard-adapt-4b")
    p.add_argument("--llama-cpp", default="../llama.cpp")
    p.add_argument("--quant", default="Q4_K_M")
    p.add_argument("--keep-f16", action="store_true")
    p.add_argument("--quantizer", choices=["ollama", "llama-quantize"], default="ollama")
    p.add_argument("--ollama-name", default="auditguard-adapt")
    p.add_argument("--no-think", action="store_true", help="send think=false to Ollama during verify")
    p.add_argument("--data", default="data/holdout_eval.jsonl")
    p.add_argument("--verify-limit", type=int, default=50)
    p.add_argument("--min-validity", type=float, default=95.0)
    p.add_argument("--hf-repo", help="e.g. your-user/auditguard-adapt-4b")
    p.add_argument("--kaggle-handle", help="e.g. your-user/auditguard-adapt")
    p.add_argument("--license", default="Apache 2.0")
    p.add_argument("--version-notes", default="AuditGuard-Adapt: Adaption AutoScientist fine-tune")
    p.add_argument("--private", action="store_true", help="create HF repos as private")
    p.add_argument("--yes", action="store_true", help="actually upload (default is a dry run)")
    args = p.parse_args(argv)
    for step in args.steps:
        print(f"\n=== {step} ===")
        STEPS[step](args)


if __name__ == "__main__":
    main()
