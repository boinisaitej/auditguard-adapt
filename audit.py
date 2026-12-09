#!/usr/bin/env python3
"""Audit one document with AuditGuard-Adapt running locally in Ollama (fully offline).

    python audit.py path/to/log_or_clause.txt
    echo "2026-03-02 DEBUG login password=hunter2" | python audit.py -
    python audit.py --demo                 # built-in synthetic examples

Prints the validated JSON report. Needs `ollama serve` and the model created from the GGUF:
    ollama create auditguard-adapt -f Modelfile
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request

from prompts import build_messages
from schema import AuditReport

DEMOS = {
    "incident log (leaks a password and an Aadhaar number)": (
        "2026-03-02T10:14:07Z INFO  [auth-gateway] login ok user_id=usr_81kq\n"
        "2026-03-02T10:14:09Z DEBUG [auth-gateway] retry with password=Winter@2026! for user ravi.kumar@example.in\n"
        "2026-03-02T10:14:11Z WARN  [kyc-service] verification failed aadhaar=4821 7730 5196 phone=+91 98450 12345"
    ),
    "contract clause (unrestricted cross-border transfer)": (
        "12.3 The Processor may transfer Customer personal data to any of its affiliates or sub-processors outside "
        "India at its discretion, without notice to the Customer and without any contractual safeguards. "
        "Contact for data matters: priya.sharma@example.in."
    ),
}


def audit(document: str, model: str, url: str, retries: int = 1) -> tuple[AuditReport, float]:
    """One document -> validated AuditReport. Retries once on a network hiccup or an invalid answer."""
    body = {"model": model, "messages": build_messages(document), "stream": False, "think": False,
            "keep_alive": "30m",  # keep the model loaded between audits (default unloads after 5 min)
            "options": {"temperature": 0, "num_ctx": 8192}}  # fmt: skip
    req = urllib.request.Request(f"{url}/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    t0 = time.time()
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                text = json.loads(r.read())["message"]["content"]
            return AuditReport.model_validate_json(text), time.time() - t0
        except (OSError, ValueError):  # URLError/timeout are OSError; JSON/schema errors are ValueError
            if attempt == retries:
                raise
    raise AssertionError("unreachable")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", nargs="?", help="text file to audit, or - for stdin")
    ap.add_argument("--demo", action="store_true", help="audit the built-in synthetic examples")
    ap.add_argument("--model", default="auditguard-adapt")
    ap.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    args = ap.parse_args()
    if args.demo:
        docs = DEMOS
    elif args.file:
        docs = {args.file: sys.stdin.read() if args.file == "-" else open(args.file, encoding="utf-8").read()}
    else:
        ap.error("give a file, - for stdin, or --demo")
    for name, doc in docs.items():
        report, secs = audit(doc, args.model, args.ollama_url)
        print(f"\n=== {name}  ({secs:.1f}s, schema-valid) ===")
        print(json.dumps(report.model_dump(), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
