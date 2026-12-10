#!/usr/bin/env python3
"""Start the model-size comparison runs (same v2 training data) one by one, respecting Adaption's
AutoScientist rate limit (about one new run per hour). Records run ids in artifacts/v2_runs.json.

    python queue_size_runs.py Qwen/Qwen3.5-9B Qwen/Qwen3.5-2B
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

from envfile import load_env

RUNS = Path("artifacts/v2_runs.json")


def main(models: list[str]) -> None:
    load_env()
    from adaption import Adaption, RateLimitError

    c = Adaption()
    info = json.loads(RUNS.read_text(encoding="utf-8"))
    for model in models:
        if info["runs"].get(model, {}).get("run_id"):
            print(f"{model}: already started ({info['runs'][model]['run_id']})", flush=True)
            continue
        while True:
            try:
                run = c.autoscientist.create(
                    dataset_id=info["train_dataset_id"], model=model, training_method="instruction",
                    data_format="instruction", hyperparams={"train_on_inputs": False}, max_iterations=3,
                    target_win_rate=0.8, idempotency_key=f"auditguard-adapt-train-{info['train_dataset_id']}-{model}",
                )  # fmt: skip
                break
            except RateLimitError as e:
                m = re.search(r"Retry after (\d+)", str(e))
                wait = int(m.group(1)) + 60 if m else 900
                print(f"{time.strftime('%H:%M')} {model}: rate limited, retrying in {wait // 60} min", flush=True)
                time.sleep(wait)
        info["runs"][model] = {"run_id": run.id, "max_iterations": 3, "role": "size comparison"}
        RUNS.write_text(json.dumps(info, indent=2), encoding="utf-8")
        print(f"{time.strftime('%H:%M')} {model}: started run {run.id}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
