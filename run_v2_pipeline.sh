#!/usr/bin/env bash
# v2: back up v1 artifacts -> download v2 checkpoint -> merge -> GGUF (Ollama auditguard-adapt-v2) -> holdout + probe exams.
set -euo pipefail
cd "$(dirname "$0")"
PY=.venv/Scripts/python.exe; [ -x "$PY" ] || PY=.venv/bin/python
export PYTHONIOENCODING=utf-8
for d in checkpoint merged gguf; do
  [ -d "artifacts/${d}_v1" ] || cp -r "artifacts/$d" "artifacts/${d}_v1"
done
echo "[v2] v1 artifacts backed up"
$PY adaption_pipeline.py download
echo "[v2] checkpoint downloaded"
$PY export_and_publish.py --steps merge gguf --llama-cpp ../llama.cpp --ollama-name auditguard-adapt-v2
echo "[v2] merged + GGUF registered as auditguard-adapt-v2"
URL=http://127.0.0.1:11434
$PY eval_benchmark.py --model "file:results/final/predictions/file_ollama_qwen35-4b-base.jsonl.jsonl" \
    --model "file:results/final/predictions/ollama_auditguard-adapt.jsonl" --model ollama:auditguard-adapt-v2 \
    --no-think --workers 1 --ollama-url $URL --out-dir results/final_v2
echo "[v2] holdout exam done"
$PY eval_benchmark.py --data data/probe_v2.jsonl \
    --model "file:results/probe_v2_v1/predictions/ollama_qwen35-4b-base.jsonl" \
    --model "file:results/probe_v2_v1/predictions/ollama_auditguard-adapt.jsonl" --model ollama:auditguard-adapt-v2 \
    --no-think --workers 1 --ollama-url $URL --out-dir results/probe_v2_v2
echo "V2 PIPELINE COMPLETE"
