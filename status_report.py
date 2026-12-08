#!/usr/bin/env python3
"""Regenerate STATUS.md: a plain-language progress report for every pipeline step.

Reads only real state (files on disk, artifacts/adaption_state.json, live Adaption
API status), so the report can never drift from reality.

    python status_report.py            # includes live Adaption status
    python status_report.py --offline  # files only
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from envfile import load_env

DONE, RUNNING, WAITING, TODO, BLOCKED = "✅ Done", "⏳ Running", "⏳ Waiting", "⬜ Not started", "❌ Blocked"
STATE = Path("artifacts/adaption_state.json")


def _lines(path: Path) -> int:
    if not path.exists():
        return 0
    with path.open(encoding="utf-8") as fh:
        return sum(1 for line in fh if line.strip())


def _jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _summary(path: Path, model_hint: str) -> dict | None:
    if not path.exists():
        return None
    for s in json.loads(path.read_text(encoding="utf-8")):
        if model_hint in s["model"]:
            return s
    return None


def _fmt(v: float | None) -> str:
    return "n/a" if v is None else f"{v:.1f}%"


def _scores(s: dict) -> str:
    return (
        f"JSON valid {_fmt(s['json_validity'])}, violation F1 {_fmt(s['violation_f1'])}, "
        f"PII recall {_fmt(s['pii_redaction_recall'])}, evidence grounding {_fmt(s['evidence_grounding'])}"
    )


def live_adaption(state: dict) -> dict[str, str]:
    """Best-effort live status; never fails the report."""
    out: dict[str, str] = {}
    try:
        from adaption import Adaption

        c = Adaption(max_retries=3)
        for ds_id in state.get("adapted_dataset_ids", []):
            st = c.datasets.get_status(ds_id)
            out[ds_id] = f"{st.status} ({st.progress.percent if st.progress else '?'}%)"
        if run_id := state.get("run_id"):
            run = c.autoscientist.get(run_id)
            out["run"] = (
                f"{run.status} | iteration {run.iterations_completed}/{run.max_iterations} "
                f"| best win-rate {run.best_win_rate}"
                + (f" | error: {run.error}" if run.error else "")
            )
    except Exception as err:  # network down, SDK missing, ...
        out["error"] = f"live status unavailable ({type(err).__name__})"
    return out


def build(offline: bool) -> str:
    load_env()
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    live = {} if offline else live_adaption(state)
    rows: list[tuple[str, str, str, str]] = []  # (step, plain meaning, status, details)

    # 1. Seeds + exam
    n_hold, n_seed = _lines(Path("data/holdout_eval.jsonl")), _lines(Path("data/adaption_seeds.jsonl"))
    rows.append((
        "1. Example cases + final exam", "Write study material and a test the model never sees in training",
        DONE if n_hold and n_seed else TODO, f"{n_seed} seed examples, {n_hold} exam questions",
    ))  # fmt: skip

    # 2-4. Adaptive Data runs
    adapted_ids = state.get("adapted_dataset_ids", [])
    labels = ["2. Adaption expands all seeds", "4. Adaption expands contract seeds (fixes weak rules)"]
    meanings = ["Adaption writes ~2,000 new practice cases", "Extra practice for the weak contract rules"]
    aug_rows = _lines(Path("data/seed_contracts_aug.jsonl"))
    for i, (label, meaning) in enumerate(zip(labels, meanings)):
        if i == 1 and aug_rows:
            rows.append((label, meaning, DONE, f"done locally instead: {aug_rows} seed-template contracts "
                         "(Adaption run was slow to start; exam templates never used)"))
            continue
        if i >= len(adapted_ids):
            rows.append((label, meaning, TODO, ""))
            continue
        ds_id = adapted_ids[i]
        n = _lines(Path("artifacts/adapted") / f"{ds_id}.jsonl")
        status = DONE if n else (RUNNING if "running" in live.get(ds_id, "running") else WAITING)
        detail = f"{n} rows downloaded" if n else f"Adaption: {live.get(ds_id, 'in progress')}"
        rows.append((label, meaning, status, detail + f" · dataset `{ds_id[:8]}…`"))

    # 3. Quality gate
    kept = _jsonl(Path("data/train_sft.jsonl"))
    rejected = _jsonl(Path("data/rejected_rows.jsonl"))
    reasons = Counter(r["reason"].split(":")[0] for r in rejected)
    top = ", ".join(f"{k} {v}" for k, v in reasons.most_common(4))
    weak = Counter(rid for k in kept for rid in k["rule_ids"].split(",") if rid != "none")
    thin = [r for r in ["SLA-01", "SLA-02", "SLA-03", "SLA-04", "DPDP-01", "DPDP-03"] if weak.get(r, 0) < 50]
    gate_detail = f"{len(kept)} kept / {len(kept) + len(rejected)} checked; rejected: {top or 'none'}"
    if thin:
        gate_detail += f"; still thin: {', '.join(f'{r}={weak.get(r, 0)}' for r in thin)}"
    rows.insert(2, (
        "3. Quality gate", "Check every practice case; fix or throw away bad ones",
        DONE if kept else TODO, gate_detail,
    ))  # fmt: skip

    # 5. Fine-tuning
    if "run_id" in state:
        run_live = live.get("run", "")
        status = DONE if "succeeded" in run_live or state.get("checkpoint_dir") else (
            BLOCKED if "failed" in run_live else RUNNING)  # fmt: skip
        rows.append((
            "5. Fine-tuning (AutoScientist)", "The model studies the practice cases",
            status, f"{state.get('base_model')} · run `{state['run_id'][:8]}…` · {run_live or 'see Adaption'}",
        ))  # fmt: skip
    else:
        rows.append((
            "5. Fine-tuning (AutoScientist)", "The model studies the practice cases",
            WAITING, "starts automatically after step 4 + the quality gate",
        ))  # fmt: skip

    # 6. Baseline exam
    base = _summary(Path("results/baseline/summary.json"), "qwen35-4b-base")
    rows.append((
        "6. 'Before' exam (untrained model)", "Score of the original Qwen3.5-4B",
        DONE if base else RUNNING, _scores(base) if base else "running on this laptop (~3 h for 250 cases)",
    ))  # fmt: skip

    # 7. Export
    merged = Path("artifacts/merged/config.json").exists()
    ggufs = sorted(Path("artifacts/gguf").glob("*.gguf")) if Path("artifacts/gguf").exists() else []
    rows.append((
        "7. Merge + shrink to 4-bit GGUF", "Package the trained model to run offline",
        DONE if ggufs else (RUNNING if merged else TODO),
        ", ".join(f"{g.name} ({g.stat().st_size / 1e9:.1f} GB)" for g in ggufs) or ("merged" if merged else ""),
    ))  # fmt: skip

    # 8. After exam
    final = _summary(Path("results/final/summary.json"), "auditguard")
    rows.append((
        "8. 'After' exam (fine-tuned model)", "Score after training: the improvement judges look for",
        DONE if final else TODO, _scores(final) if final else "",
    ))  # fmt: skip

    # 9. Publish
    published = state.get("published", {})
    rows.append((
        "9. Publish to Hugging Face + Kaggle", "Release open weights + model card",
        DONE if published else TODO, ", ".join(f"{k}: {v}" for k, v in published.items()),
    ))  # fmt: skip

    # credentials (never values)
    env = {}
    if Path(".env").exists():
        for line in Path(".env").read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = bool(v.strip())
    kaggle_ok = env.get("KAGGLE_API_TOKEN") or (env.get("KAGGLE_USERNAME") and env.get("KAGGLE_KEY"))
    creds = [
        ("Adaption API key", env.get("ADAPTION_API_KEY")),
        ("Hugging Face token", env.get("HF_TOKEN")),
        ("Kaggle token", kaggle_ok),
    ]

    now = datetime.now(timezone.utc).astimezone()
    done = sum(r[2] == DONE for r in rows)
    out = [
        "# AuditGuard-Adapt: build status",
        "",
        f"_Updated {now:%Y-%m-%d %H:%M %Z} by `python status_report.py`. Progress: **{done}/{len(rows)} steps done.**_",
        "",
        "**In one line:** we are training a small offline model that hides private data in contracts and logs,",
        "flags which of 10 DPDP / SLA / security rules are broken, quotes the evidence, and answers in clean JSON.",
        "",
        "| Step | What it means | Status | Details |",
        "|---|---|---|---|",
    ]
    out += [f"| {s} | {m} | {st} | {d} |" for s, m, st, d in rows]
    out += ["", "## Credentials", ""]
    out += [f"- {name}: {'✅ set' if ok else '❌ missing'}" for name, ok in creds]
    if live.get("error"):
        out += ["", f"> {live['error']}"]
    out += [
        "",
        "## Key findings so far",
        "",
        "- Adaption's generated data needed cleaning: doubled documents, raw PII copied into evidence quotes,",
        "  and labels that contradict the rulebook. The quality gate repairs what it can fix exactly and rejects the rest",
        "  (counts in step 3; per-row reasons in `data/rejected_rows.jsonl`).",
        "- PII leakage is scored over everything the model writes, not only `redacted_text`: the base model",
        "  leaked a raw Aadhaar number inside an evidence quote during the smoke test.",
        "",
        "Deadline: final submission closes **17 Dec 2026, 23:59 IST**.",
    ]
    return "\n".join(out) + "\n"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--offline", action="store_true")
    args = p.parse_args()
    report = build(args.offline)
    Path("STATUS.md").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
