#!/usr/bin/env python3
"""Export datasets and benchmark results as CSVs for Google Sheets review.

In Google Sheets: File > Import > Upload, one tab per CSV ("Insert new sheet").
Writes to results/sheets/:

    holdout_eval.csv       one row per holdout doc: text, gold verdict, rules, tags, PII kinds
    seeds.csv              the 100 Adaption seeds
    train_sft.csv          quality-gated training rows (if data/train_sft.jsonl exists)
    rejected_rows.csv      rows dropped by the quality gate, with reasons
    benchmark_summary.csv  headline metrics per model (if results/summary.json exists)
    failures.csv           per-row failures for failure-cluster review
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from schema import EvalRecord

OUT = Path("results/sheets")
CELL_LIMIT = 49_000  # Google Sheets max is 50,000 characters per cell


def _cell(value) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= CELL_LIMIT else text[:CELL_LIMIT] + " …[truncated]"


def _jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def write_csv(name: str, rows: list[dict]) -> None:
    if not rows:
        print(f"skip {name} (no data)")
        return
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / name
    fields = list(dict.fromkeys(k for r in rows for k in r))
    # utf-8-sig so Excel also opens Indic text correctly; Sheets ignores the BOM.
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows({k: _cell(r.get(k, "")) for k in fields} for r in rows)
    print(f"wrote {path} ({len(rows)} rows)")


def main() -> None:
    holdout = [EvalRecord.model_validate(r) for r in _jsonl(Path("data/holdout_eval.jsonl"))]
    write_csv("holdout_eval.csv", [
        {
            "id": r.id,
            "doc_type": r.label.doc_type,
            "is_compliant": r.label.is_compliant,
            "rule_ids": ", ".join(sorted(r.label.rule_ids)),
            "tags": ", ".join(r.tags),
            "pii_kinds": ", ".join(sorted({p.kind for p in r.pii})),
            "n_pii": len(r.pii),
            "input_text": r.input_text,
            "redacted_text": r.label.redacted_text,
            "label_json": r.label.model_dump_json(),
        }
        for r in holdout
    ])  # fmt: skip
    write_csv("seeds.csv", _jsonl(Path("data/adaption_seeds.jsonl")))
    write_csv("train_sft.csv", [
        {k: v for k, v in r.items() if k != "prompt"} for r in _jsonl(Path("data/train_sft.jsonl"))
    ])  # fmt: skip
    write_csv("rejected_rows.csv", _jsonl(Path("data/rejected_rows.jsonl")))

    summary_path = Path("results/summary.json")
    if summary_path.exists():
        summaries = json.loads(summary_path.read_text(encoding="utf-8"))
        write_csv("benchmark_summary.csv", [
            {k: v for k, v in s.items() if k not in ("per_rule_f1", "failure_clusters")}
            | {f"f1_{rule}": f1 for rule, f1 in s["per_rule_f1"].items()}
            for s in summaries
        ])  # fmt: skip
    write_csv("failures.csv", [
        r | {"failures": ", ".join(r["failures"])} for r in _jsonl(Path("results/failures.jsonl"))
    ])  # fmt: skip


if __name__ == "__main__":
    main()
