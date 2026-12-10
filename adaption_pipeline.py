#!/usr/bin/env python3
"""Drive Adaption end to end: seeds -> Adaptive Data -> quality gate -> AutoScientist -> checkpoint.

Requires `pip install "adaption>=0.9.0"` and ADAPTION_API_KEY in the environment
(create one at https://adaptionlabs.ai/app/settings?tab=api_keys). State
(dataset / run ids) is kept in artifacts/adaption_state.json so every step can
be re-run or resumed.

    python adaption_pipeline.py upload-seeds
    python adaption_pipeline.py adapt --estimate          # credits estimate only
    python adaption_pipeline.py adapt --similar-rows 1500
    python adaption_pipeline.py pull                      # wait + download adapted rows
    python adaption_pipeline.py clean                     # quality gate -> data/train_sft.jsonl
    python adaption_pipeline.py train --model Qwen/Qwen3.5-4B
    python adaption_pipeline.py download                  # wait + fetch best checkpoint
    python adaption_pipeline.py status
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import tarfile
import time
from collections import Counter
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from prompts import PROMPT_VERSION, system_prompt, training_prompt
from schema import POLICY_RULEBOOK, REDACTION_TAGS, AuditReport, EvalRecord, scan_pii

ART = Path("artifacts")
STATE = ART / "adaption_state.json"
SEEDS = Path("data/adaption_seeds.jsonl")
HOLDOUT = Path("data/holdout_eval.jsonl")
ADAPTED_DIR = ART / "adapted"
TRAIN = Path("data/train_sft.jsonl")
REJECTED = Path("data/rejected_rows.jsonl")
AUG = Path("data/seed_contracts_aug.jsonl")
SLA03 = Path("data/seed_sla03_targeted.jsonl")  # v2: targeted SLA-03 contrastive rows
PROBE = Path("data/probe_sla03.jsonl")  # v2: fresh SLA-03 test set, must never leak into training
TARGETED_V2 = Path("data/seed_targeted_v2.jsonl")  # v2: SLA-01 / DPDP-01 contrastive rows
PROBE_V2 = Path("data/probe_v2.jsonl")  # v2: fresh SLA-01 / DPDP-01 test set
MIN_SFT_ROWS = 1000  # AutoScientist minimum for SFT

# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #


def client():
    if not os.environ.get("ADAPTION_API_KEY"):
        sys.exit("ADAPTION_API_KEY is not set. Create a key in Adaption Settings > API keys and export it.")
    try:
        from adaption import Adaption
    except ImportError:
        sys.exit('Adaption SDK missing: pip install "adaption>=0.9.0"')
    return Adaption(max_retries=6)  # survive flaky home networks / DNS blips


def load_state() -> dict[str, Any]:
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save_state(**updates: Any) -> dict[str, Any]:
    ART.mkdir(exist_ok=True)
    state = load_state() | updates
    STATE.write_text(json.dumps(state, indent=2))
    return state


def need(state: dict, key: str, hint: str) -> str:
    if key not in state:
        sys.exit(f"{key} not found in {STATE}; run `{hint}` first")
    return state[key]


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        fh.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)


# --------------------------------------------------------------------------- #
# Adaptive Data
# --------------------------------------------------------------------------- #


def cmd_upload_seeds(args: argparse.Namespace) -> None:
    c = client()
    ds = c.datasets.upload_file(str(args.file))
    c.datasets.wait_for_completion(ds.dataset_id)
    save_state(seed_dataset_id=ds.dataset_id, seed_dataset_ids=load_state().get("seed_dataset_ids", []) + [ds.dataset_id])
    print(f"seed dataset uploaded from {args.file}: {ds.dataset_id}")


def adapt_kwargs(args: argparse.Namespace) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "column_mapping": {"prompt": "document", "completion": "completion"},
        # Keep source documents verbatim: rephrasing would break exact-substring evidence quotes.
        "recipe_specification": {"recipes": {"prompt_rephrase": False, "deduplication": True, "reasoning_traces": False}},
        # Blueprint = the policy rulebook + output contract, injected as the system prompt for every completion.
        "brand_controls": {"blueprint": system_prompt(), "length": "detailed"},
        "expand": {"similar_rows": args.similar_rows, "domain_rows": args.domain_rows, "general_rows": 0},
        "job_specification": {
            "idempotency_key": f"auditguard-adapt-{PROMPT_VERSION}-{args.similar_rows}-{args.domain_rows}"
            + ("" if args.seeds_tag == "adaption_seeds" else f"-{args.seeds_tag}"),  # v1 key unchanged
        },
    }
    if args.translate:
        kwargs["translate"] = {"languages": args.translate, "sample_rate": args.translate_rate}
    return kwargs


def cmd_adapt(args: argparse.Namespace) -> None:
    c = client()
    dataset_id = need(load_state(), "seed_dataset_id", "upload-seeds")
    if args.estimate:
        est = c.datasets.adapt(dataset_id, **adapt_kwargs(args), estimate=True)
        print(f"estimated credits: {est.estimated_credits_consumed}  (~{est.estimated_minutes} min)")
        return
    resp = c.datasets.adapt(dataset_id, **adapt_kwargs(args))
    ids = load_state().get("adapted_dataset_ids", [])
    save_state(adapt_run_id=resp.run_id, adapted_dataset_id=resp.dataset_id, adapted_dataset_ids=ids + [resp.dataset_id])
    print(f"adapt run started: {resp.run_id} (dataset {resp.dataset_id}, ~{resp.estimated_minutes} min)")


def _extract_rows(blob: bytes, dest: Path, dataset_id: str) -> Path:
    """Downloads may be plain JSONL or a gzipped tar of shards; normalise to one JSONL."""
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / f"{dataset_id}.jsonl"
    if blob[:2] == b"\x1f\x8b":
        with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
            lines: list[bytes] = []
            for member in tar.getmembers():
                if member.isfile() and member.name.endswith((".jsonl", ".json")):
                    lines.extend(tar.extractfile(member).read().splitlines())  # type: ignore[union-attr]
        out.write_bytes(b"\n".join(line for line in lines if line.strip()) + b"\n")
    else:
        out.write_bytes(blob)
    return out


def cmd_pull(args: argparse.Namespace) -> None:
    c = client()
    dataset_id = need(load_state(), "adapted_dataset_id", "adapt")
    from adaption import APIConnectionError

    for attempt in range(20):  # waits can span long network outages
        try:
            status = c.datasets.wait_for_completion(dataset_id, timeout=args.timeout)
            break
        except APIConnectionError:
            print(f"connection lost while waiting (attempt {attempt + 1}); retrying in 30s")
            time.sleep(30)
    else:
        sys.exit("gave up waiting: network unavailable")
    print(f"adapt status: {getattr(status, 'status', status)}")
    resp = c.datasets.download(dataset_id, file_format="jsonl")
    blob = resp.read() if hasattr(resp, "read") else bytes(resp)
    path = _extract_rows(blob, ADAPTED_DIR, dataset_id)
    print(f"downloaded {sum(1 for _ in path.open(encoding='utf-8'))} rows -> {path}")
    links = c.datasets.get_export_links(dataset_id)
    print(f"export links: {links}")


# --------------------------------------------------------------------------- #
# Quality gate
# --------------------------------------------------------------------------- #

# Adaption writes adapted text to enhanced_* columns and leaves the originals as the string "null".
_PROMPT_KEYS = ("enhanced_prompt", "document", "prompt", "input", "instruction")
_COMPLETION_KEYS = ("enhanced_completion", "completion", "response", "output", "answer")
_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.S)
_TAG = re.compile(r"\[(?:" + "|".join(sorted({t[1:-1].removesuffix("_REDACTED") for t in REDACTION_TAGS})) + r")_REDACTED\]")


def _pick(row: dict, keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = row.get(key)
        if isinstance(value, str) and value.strip() and value.strip().lower() not in ("null", "none", "nan"):
            return value
    return None


_CREDENTIAL_TAGS = ("[API_KEY_REDACTED]", "[PASSWORD_REDACTED]")
_PERSONAL_TAGS = ("[AADHAAR_REDACTED]", "[PAN_REDACTED]", "[UPI_REDACTED]", "[EMAIL_REDACTED]", "[PHONE_REDACTED]")


def undouble(text: str) -> str:
    """Expand sometimes emits a document twice (X + sep + X); keep one copy."""
    for sep in ("\n\n", "\n", " "):
        parts = text.split(sep)
        if len(parts) >= 2 and len(parts) % 2 == 0:
            half = len(parts) // 2
            if parts[:half] == parts[half:]:
                return sep.join(parts[:half])
    return text


def tag_alignment(document: str, redacted: str) -> list[tuple[str, str]] | None:
    """Align redacted_text with its document. Returns [(tag, raw value it replaced), ...], or
    None if redacted_text is not the document copied verbatim with only tagged spans changed."""
    pieces = _TAG.split(redacted)
    if len(pieces) > 60:
        return None
    match = re.fullmatch("(.+?)".join(re.escape(piece) for piece in pieces), document, re.S)
    return None if match is None else list(zip(_TAG.findall(redacted), match.groups()))


def is_faithful(document: str, redacted: str) -> bool:
    return tag_alignment(document, redacted) is not None


def _ngrams(text: str, n: int = 8) -> set[tuple[str, ...]]:
    toks = re.findall(r"\w+", text.lower())
    return {tuple(toks[i : i + n]) for i in range(max(len(toks) - n + 1, 1))}


def gate_row(document: str, completion: str) -> tuple[AuditReport | None, str | None, list[str]]:
    """Validate one adapted row against the benchmark's own rules.

    Only deterministic repairs are applied, and each is reported:
      - severity      : fully determined by the rulebook
      - evidence_pii  : a quote copied from the raw document is re-redacted with the exact
                        tag/value alignment between document and redacted_text
      - dedupe_rules  : repeated entries for one rule collapse to the first (one entry per rule)
    Everything else that is wrong rejects the row.
    """
    repairs: list[str] = []
    text = completion.strip()
    if m := _FENCE.match(text):
        text = m.group(1)
    try:
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("not an object")
        if isinstance(data.get("redacted_text"), str):
            data["redacted_text"] = undouble(data["redacted_text"])
        for v in data.get("violations") or []:
            if isinstance(v, dict) and v.get("rule_id") in POLICY_RULEBOOK:
                if v.get("severity") != POLICY_RULEBOOK[v["rule_id"]].severity:
                    v["severity"] = POLICY_RULEBOOK[v["rule_id"]].severity
                    repairs.append("severity")
        report = AuditReport.model_validate_json(json.dumps(data))
    except (json.JSONDecodeError, ValidationError, ValueError) as err:
        return None, f"schema: {str(err).splitlines()[0][:160]}", repairs

    alignment = tag_alignment(document, report.redacted_text)
    if alignment is None:
        return None, "unfaithful_redaction: redacted_text is not a verbatim copy of the document", repairs
    if leaks := [m.value for m in scan_pii(report.redacted_text)]:
        return None, f"pii_leak: {len(leaks)} values", repairs
    if missed := [m.value for m in scan_pii(document) if m.value in report.redacted_text]:
        return None, f"pii_unredacted: {len(missed)} values", repairs

    violations, seen_rules = [], set()
    for v in report.violations:
        if v.rule_id in seen_rules:
            repairs.append("dedupe_rules")
            continue
        seen_rules.add(v.rule_id)
        quote = v.evidence_quote
        if quote not in report.redacted_text:
            for tag, raw in sorted(alignment, key=lambda tv: -len(tv[1])):
                quote = quote.replace(raw, tag)
            if quote not in report.redacted_text:
                return None, "ungrounded_evidence: quote is not in redacted_text", repairs
            repairs.append("evidence_pii")
        violations.append(v.model_copy(update={"evidence_quote": quote}))
    report = report.model_copy(update={"violations": violations})

    wrong_scope = [v.rule_id for v in violations if report.doc_type not in POLICY_RULEBOOK[v.rule_id].applies_to]
    if wrong_scope:
        return None, f"rule_not_applicable: {wrong_scope}", repairs
    if report.doc_type == "incident_log":
        # The rulebook makes these two rules decidable from the redaction itself.
        rules = {v.rule_id for v in violations}
        for rule_id, tags in (("SEC-01", _CREDENTIAL_TAGS), ("SEC-02", _PERSONAL_TAGS)):
            if any(tag in report.redacted_text for tag in tags) != (rule_id in rules):
                return None, f"label_inconsistent: {rule_id} vs redaction tags", repairs
    # Final re-validation of the repaired object, exactly as the benchmark will parse it.
    return AuditReport.model_validate_json(report.model_dump_json()), None, repairs


def cmd_clean(args: argparse.Namespace) -> None:
    rows = [row for path in sorted(ADAPTED_DIR.glob("*.jsonl")) for row in read_jsonl(path)]
    seeds = read_jsonl(SEEDS)
    holdout_grams = [_ngrams(EvalRecord.model_validate_json(json.dumps(r)).input_text) for r in read_jsonl(HOLDOUT)]
    for probe in (PROBE, PROBE_V2):  # the fresh probes are test sets too
        if probe.exists():
            holdout_grams += [_ngrams(EvalRecord.model_validate_json(json.dumps(r)).input_text) for r in read_jsonl(probe)]
    if rows:
        print(f"adapted columns: {sorted(rows[0])}")

    kept: list[dict] = []
    rejected: list[dict] = []
    seen: set[str] = set()
    reasons: Counter[str] = Counter()
    repairs: Counter[str] = Counter()

    candidates = [(f"seed:{s['id']}", s["document"], s["completion"]) for s in seeds]
    # Local seed-template contract augmentation (fills rules Adaption Expand under-produced).
    candidates += [(f"local_aug:{s['id']}", s["document"], s["completion"]) for s in read_jsonl(AUG) if AUG.exists()] if AUG.exists() else []
    candidates += [(f"local_sla03:{s['id']}", s["document"], s["completion"]) for s in read_jsonl(SLA03)] if SLA03.exists() else []
    candidates += [(f"local_v2:{s['id']}", s["document"], s["completion"]) for s in read_jsonl(TARGETED_V2)] if TARGETED_V2.exists() else []
    for i, r in enumerate(rows):
        doc = _pick(r, _PROMPT_KEYS)
        candidates.append((f"adapted:{r.get('expand_row_source') or 'seed'}:{i}", doc and undouble(doc), _pick(r, _COMPLETION_KEYS)))

    for source, document, completion in candidates:
        reason = None
        report = None
        if not document or not completion:
            reason = "missing_columns"
        elif document in seen:
            reason = "duplicate"
        else:
            report, reason, row_repairs = gate_row(document, completion)
            if reason is None:
                repairs.update(set(row_repairs))
        if reason is None:
            grams = _ngrams(document)
            overlap = max((len(grams & h) / max(len(grams | h), 1) for h in holdout_grams), default=0.0)
            if overlap >= args.max_holdout_overlap:
                reason = f"holdout_contamination: jaccard={overlap:.2f}"
        if reason:
            reasons[reason.split(":")[0]] += 1
            rejected.append({"source": source, "reason": reason, "document": document, "completion": completion})
            continue
        assert report is not None and document is not None
        seen.add(document)
        kept.append({
            "source": source,
            "doc_type": report.doc_type,
            "rule_ids": ",".join(sorted(report.rule_ids)) or "none",
            "prompt": training_prompt(document),
            "completion": report.model_dump_json(),
        })  # fmt: skip

    write_jsonl(TRAIN, kept)
    write_jsonl(REJECTED, rejected)
    rules = Counter(rid for k in kept for rid in k["rule_ids"].split(","))
    print(f"kept {len(kept)} / {len(candidates)} rows -> {TRAIN}  (rejected -> {REJECTED})")
    print(f"rejection reasons: {dict(reasons)}")
    print(f"rows repaired (deterministic, kept): {dict(repairs)}")
    print(f"rule coverage: {dict(sorted(rules.items()))}")
    if len(kept) < MIN_SFT_ROWS:
        print(f"WARNING: AutoScientist needs >= {MIN_SFT_ROWS} SFT rows; re-run adapt with more --similar-rows")


# --------------------------------------------------------------------------- #
# AutoScientist
# --------------------------------------------------------------------------- #


def cmd_train(args: argparse.Namespace) -> None:
    n_rows = sum(1 for _ in TRAIN.open(encoding="utf-8")) if TRAIN.exists() else 0
    if n_rows < MIN_SFT_ROWS and not args.force:
        sys.exit(f"{TRAIN} has {n_rows} rows; AutoScientist needs >= {MIN_SFT_ROWS} (run clean, or pass --force)")
    c = client()
    if args.list_models:
        print(c.autoscientist.list_models())
        return
    if args.dataset_id:
        dataset_id = args.dataset_id
    else:
        ds = c.datasets.upload_file(
            str(TRAIN), processing_mode="raw", column_mapping={"prompt": "prompt", "completion": "completion"}
        )
        c.datasets.wait_for_completion(ds.dataset_id)
        dataset_id = ds.dataset_id
    save_state(train_dataset_id=dataset_id)
    run = c.autoscientist.create(
        dataset_id=dataset_id,
        model=args.model,
        training_method="instruction",
        data_format="instruction",
        # Raw uploads are stored as original_*/enhanced_* columns; enhanced_* holds our exact rows.
        # column_mapping omitted: raw uploads carry their mapping from upload_file (per Adaption docs).
        # Loss on the JSON answer only: the long rulebook prompt is identical across rows.
        hyperparams={"train_on_inputs": False},
        max_iterations=args.max_iterations,
        target_win_rate=args.target_win_rate,
        idempotency_key=f"auditguard-adapt-train-{dataset_id}-{args.model}",
    )
    save_state(run_id=run.id, base_model=args.model)
    print(f"AutoScientist run {run.id} started on {args.model} ({n_rows} rows)")


def cmd_status(args: argparse.Namespace) -> None:
    state = load_state()
    print(json.dumps(state, indent=2))
    if "run_id" in state:
        run = client().autoscientist.get(state["run_id"])
        print(
            f"run {run.id}: {run.status} | iterations {run.iterations_completed}/{run.max_iterations} "
            f"| best_win_rate {run.best_win_rate} | download_available {run.download_available}"
        )
        if run.status == "failed":
            print(f"error: {run.error}")


def extract_checkpoint(archive: Path, out: Path) -> None:
    """Extract the AutoScientist archive. Despite the .tgz name it may be zstd-compressed,
    so sniff the magic bytes instead of trusting the extension."""
    with archive.open("rb") as fh:
        magic = fh.read(4)
    if magic == bytes.fromhex("28b52ffd"):  # zstandard frame magic
        import zstandard

        with archive.open("rb") as fh, zstandard.ZstdDecompressor().stream_reader(fh) as reader:
            with tarfile.open(fileobj=reader, mode="r|") as tar:
                tar.extractall(out, filter="data")
    else:
        with tarfile.open(archive, "r:*") as tar:
            tar.extractall(out, filter="data")


def cmd_download(args: argparse.Namespace) -> None:
    c = client()
    run_id = need(load_state(), "run_id", "train")
    import adaption

    for attempt in range(48):  # up to ~2 days of 4-hour waits; survives network drops
        try:
            run = c.autoscientist.wait_for_completion(run_id)
            break
        except (adaption.APIConnectionError, getattr(adaption, "TrainingTimeout", TimeoutError)) as err:
            print(f"still waiting on run {run_id} ({type(err).__name__}, attempt {attempt + 1})")
            time.sleep(30)
    else:
        sys.exit(f"run {run_id} did not finish")
    if run.status != "succeeded":
        sys.exit(f"run {run_id} ended with status {run.status}: {run.error}")
    tgz = ART / f"checkpoint-{run_id}.tgz"
    with c.autoscientist.with_streaming_response.download(run_id) as resp:
        resp.stream_to_file(tgz)
    out = ART / "checkpoint"
    extract_checkpoint(tgz, out)
    save_state(checkpoint_dir=str(out), best_win_rate=run.best_win_rate)
    print(f"checkpoint extracted to {out} (best_win_rate={run.best_win_rate})")
    print(f"files: {sorted(p.name for p in out.rglob('*') if p.is_file())}")


# --------------------------------------------------------------------------- #


def main(argv: list[str] | None = None) -> None:
    from envfile import load_env

    load_env()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    up = sub.add_parser("upload-seeds")
    up.add_argument("--file", type=Path, default=SEEDS)
    up.set_defaults(fn=cmd_upload_seeds)

    a = sub.add_parser("adapt")
    a.add_argument("--estimate", action="store_true")
    a.add_argument("--similar-rows", type=int, default=1500)
    a.add_argument("--domain-rows", type=int, default=0)
    a.add_argument("--seeds-tag", default="adaption_seeds", help="part of the idempotency key: which seed set this run expands")
    a.add_argument("--translate", nargs="*", default=None, help="language codes, e.g. hi ta")
    a.add_argument("--translate-rate", type=float, default=0.1)
    a.set_defaults(fn=cmd_adapt)

    pl = sub.add_parser("pull")
    pl.add_argument("--timeout", type=int, default=3600)
    pl.set_defaults(fn=cmd_pull)

    cl = sub.add_parser("clean")
    cl.add_argument("--max-holdout-overlap", type=float, default=0.6)
    cl.set_defaults(fn=cmd_clean)

    t = sub.add_parser("train")
    t.add_argument("--model", default="Qwen/Qwen3.5-4B")
    t.add_argument("--max-iterations", type=int, default=3, choices=range(1, 6))
    t.add_argument("--target-win-rate", type=float, default=0.8)
    t.add_argument("--list-models", action="store_true")
    t.add_argument("--force", action="store_true")
    t.add_argument("--dataset-id", help="reuse an already-uploaded raw training dataset")
    t.set_defaults(fn=cmd_train)

    sub.add_parser("status").set_defaults(fn=cmd_status)
    sub.add_parser("download").set_defaults(fn=cmd_download)

    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
