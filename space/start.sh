#!/usr/bin/env bash
set -e
ollama serve > /tmp/ollama.log 2>&1 &
for i in $(seq 1 60); do ollama list >/dev/null 2>&1 && break; sleep 1; done
# warm the model so the first visitor does not also pay the load time
curl -s http://127.0.0.1:11434/api/generate -d "{\"model\": \"$MODEL\", \"prompt\": \"ok\", \"stream\": false, \"options\": {\"num_predict\": 1}}" >/dev/null || true
exec python3 app.py --host 0.0.0.0 --port 7860 --public --model "$MODEL"
