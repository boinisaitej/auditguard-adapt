#!/usr/bin/env python3
"""Fill MODEL_CARD.md and SUBMISSION.md with the real final numbers.

Sources: results/final/summary.json (eval_benchmark.py output) and the AutoScientist run
recorded in artifacts/adaption_state.json. Rewrites only the content between
<!-- RESULTS:START/END --> and <!-- RUN:key -->...<!-- /RUN --> markers, so it is safe to re-run.
Exits non-zero (and lists what is missing) if any placeholder remains.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from envfile import load_env

SUMMARY = Path("results/final/summary.json")
STATE = Path("artifacts/adaption_state.json")
ROWS = [  # (label in docs, substring of eval model name)
    ("Regex redactor (no reasoning)", "regex-baseline"),
    ("Qwen3.5-4B base (Q4_K_M)", "qwen35-4b-base"),
    ("**AuditGuard-Adapt-4B (Q4_K_M)**", "auditguard-adapt"),
]


def pct(v: float | None) -> str:
    return "n/a" if v is None else f"{v:.1f}%"


def find(summaries: list[dict], hint: str) -> dict:
    for s in summaries:
        if hint in s["model"]:
            return s
    sys.exit(f"no model matching {hint!r} in {SUMMARY}")


def _plain(obj: object) -> object:
    """SDK response models (pydantic) -> plain dict, dropping unset fields."""
    if hasattr(obj, "model_dump"):
        return {k: v for k, v in obj.model_dump().items() if v is not None}
    return obj


def replace_block(text: str, block: str) -> str:
    return re.sub(r"<!-- RESULTS:START -->.*?<!-- RESULTS:END -->", block, text, flags=re.S)


def main() -> None:
    summaries = json.loads(SUMMARY.read_text(encoding="utf-8"))
    by_row = [(label, find(summaries, hint)) for label, hint in ROWS]

    card = ["<!-- RESULTS:START -->",
            "| Model | JSON Schema Validity | Violation F1 | PII Redaction Recall | Evidence Grounding | Zero-Leak Rows | Verdict Acc. |",
            "|---|---:|---:|---:|---:|---:|---:|"]  # fmt: skip
    sub = ["<!-- RESULTS:START -->",
           "| Model | JSON valid | Violation F1 | PII recall* | Evidence grounding |",
           "|---|---:|---:|---:|---:|"]  # fmt: skip
    for label, s in by_row:
        card.append(
            f"| {label} | {pct(s['json_validity'])} | {pct(s['violation_f1'])} | {pct(s['pii_redaction_recall'])} "
            f"| {pct(s['evidence_grounding'])} | {pct(s['zero_leak_rows'])} | {pct(s['verdict_accuracy'])} |"
        )
        sub.append(
            f"| {label.replace(' (no reasoning)', '')} | {pct(s['json_validity'])} | {pct(s['violation_f1'])} "
            f"| {pct(s['pii_redaction_recall'])} | {pct(s['evidence_grounding'])} |"
        )
    base, tuned = by_row[1][1], by_row[2][1]
    delta = (
        f"\n\n**Fine-tuning vs base:** violation F1 {tuned['violation_f1'] - base['violation_f1']:+.1f} pp, "
        f"PII recall {tuned['pii_redaction_recall'] - base['pii_redaction_recall']:+.1f} pp, "
        f"JSON validity {tuned['json_validity'] - base['json_validity']:+.1f} pp."
    )
    card_block = "\n".join(card) + "\n<!-- RESULTS:END -->"
    sub_block = "\n".join(sub) + "\n<!-- RESULTS:END -->"

    # AutoScientist run facts
    load_env()
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    run_facts: dict[str, str] = {}
    if run_id := state.get("run_id"):
        from adaption import Adaption

        run = Adaption(max_retries=3).autoscientist.get(run_id)
        run_facts = {
            "iters": f"{int(run.iterations_completed or 0)} of {int(run.max_iterations or 0)}",
            "winrate": "n/a" if run.best_win_rate is None else f"{run.best_win_rate:.3f}",
            "hparams": f"`{json.dumps(_plain(run.best_hyperparams), sort_keys=True)}`" if run.best_hyperparams else "platform default",
        }

    for path, block in ((Path("MODEL_CARD.md"), card_block + delta), (Path("SUBMISSION.md"), sub_block + delta)):
        text = path.read_text(encoding="utf-8")
        text = re.sub(r"\n\n\*\*Fine-tuning vs base:\*\*[^\n]*", "", text)  # idempotent re-runs
        text = replace_block(text, block)
        for key, value in run_facts.items():
            text = re.sub(rf"<!-- RUN:{key} -->.*?<!-- /RUN -->", f"<!-- RUN:{key} -->{value}<!-- /RUN -->", text)
        path.write_text(text, encoding="utf-8")

    left = [f"{p}:{i}: {line.strip()[:90]}" for p in ("MODEL_CARD.md", "SUBMISSION.md")
            for i, line in enumerate(Path(p).read_text(encoding="utf-8").splitlines(), 1) if "TODO" in line]  # fmt: skip
    print(delta.strip())
    if left:
        print("Still to fill in by hand:\n  " + "\n  ".join(left))
        sys.exit(1)
    print("All placeholders filled.")


if __name__ == "__main__":
    main()
