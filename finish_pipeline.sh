#!/usr/bin/env bash
# Everything after AutoScientist is launched: download -> merge -> GGUF -> "after" exam -> reports.
# Publishing stays a dry run here; run the publish step with --yes yourself (or ask Claude) to release.
set -euo pipefail
cd "$(dirname "$0")"
PY=.venv/Scripts/python.exe; [ -x "$PY" ] || PY=.venv/bin/python
export PYTHONIOENCODING=utf-8

$PY adaption_pipeline.py download                                   # waits for training, fetches best checkpoint
$PY status_report.py > /dev/null
$PY export_and_publish.py --steps merge gguf --llama-cpp ../llama.cpp --ollama-name auditguard-adapt
$PY status_report.py > /dev/null

BASE=results/baseline/predictions/ollama_qwen35-4b-base.jsonl
until [ -s "$BASE" ]; do echo "waiting for baseline predictions..."; sleep 120; done

$PY eval_benchmark.py --model regex --model "file:$BASE" --model ollama:auditguard-adapt \
    --no-think --workers 1 --out-dir results/final
$PY status_report.py > /dev/null
$PY export_sheets.py
$PY finalize_docs.py || true          # fills numbers; lists anything still TODO (e.g. Visualize link)
$PY export_and_publish.py --steps publish \
    --hf-repo boinisaitej/auditguard-adapt-4b --kaggle-handle saitejboini/auditguard-adapt   # dry run
echo "PIPELINE COMPLETE (publish pending --yes)"
