#!/usr/bin/env python3
"""Benchmark one or more models on the AuditGuard-Adapt holdout set.

Model specs (pass --model several times; the first one is the baseline that
the others are compared against):

    hf:<hub-id-or-local-path>        Hugging Face transformers (greedy decoding)
    <hub-id-or-local-path>           same as hf:
    ollama:<model>[@http://host:port]
    openai:<model>@<base-url>        any OpenAI-compatible server (vLLM, llama.cpp server, ...)
    file:<predictions.jsonl>         rescore saved outputs: {"id": ..., "output": ...} per line
    regex                            reference-regex redaction, always "compliant" (lower bound)
    oracle                           echoes gold labels (harness self-test; must score 100%)

Example:
    python eval_benchmark.py --model Qwen/Qwen2.5-1.5B-Instruct \
        --model ollama:auditguard-adapt:q4_k_m --limit 50

Outputs: a Markdown table on stdout plus, under --out-dir:
    benchmark.md, summary.json, failures.jsonl, predictions/<model>.jsonl
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from pydantic import ValidationError

from prompts import PROMPT_VERSION, build_messages
from schema import POLICY_RULEBOOK, AuditReport, EvalRecord, redact, scan_pii

log = logging.getLogger("eval")

DEFAULT_DATA = Path("data/holdout_eval.jsonl")
DEFAULT_OUT = Path("results")
RAW_OUTPUT_LOG_CHARS = 4000

# --------------------------------------------------------------------------- #
# Backends
# --------------------------------------------------------------------------- #


class Backend(Protocol):
    name: str

    def generate(self, records: Sequence[EvalRecord]) -> list[str]: ...


def _progress(iterable: Iterable, total: int, desc: str) -> Iterable:
    try:
        from tqdm import tqdm
    except ImportError:
        return iterable
    return tqdm(iterable, total=total, desc=desc, unit="doc", file=sys.stderr)


class OracleBackend:
    name = "oracle"

    def generate(self, records: Sequence[EvalRecord]) -> list[str]:
        return [r.label.model_dump_json() for r in records]


class RegexBaselineBackend:
    """Redacts with the reference regexes and never flags a violation."""

    name = "regex-baseline"
    _LOG_HINT = re.compile(r"^\s*(\d{4}-\d\d-\d\d|\[?\d\d:\d\d|\b(INFO|WARN|ERROR|DEBUG)\b)", re.M)

    def generate(self, records: Sequence[EvalRecord]) -> list[str]:
        out = []
        for r in records:
            doc_type = "incident_log" if self._LOG_HINT.search(r.input_text) else "contract_clause"
            text, _ = redact(r.input_text)
            out.append(json.dumps({
                "doc_type": doc_type, "redacted_text": text,
                "is_compliant": True, "violations": [],
            }, ensure_ascii=False))  # fmt: skip
        return out


class FileBackend:
    def __init__(self, path: str) -> None:
        self.name = f"file:{Path(path).name}"
        self._outputs: dict[str, str] = {}
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    row = json.loads(line)
                    self._outputs[str(row["id"])] = row["output"]

    def generate(self, records: Sequence[EvalRecord]) -> list[str]:
        missing = [r.id for r in records if r.id not in self._outputs]
        if missing:
            log.warning("%s: %d records have no saved prediction (scored as empty)", self.name, len(missing))
        return [self._outputs.get(r.id, "") for r in records]


class _HTTPBackend:
    """Shared plumbing for chat-completion HTTP servers (threaded, retried)."""

    name: str

    def __init__(self, workers: int, timeout: float, max_new_tokens: int) -> None:
        self.workers = workers
        self.timeout = timeout
        self.max_new_tokens = max_new_tokens

    def _post(self, url: str, payload: dict, headers: dict[str, str] | None = None) -> dict:
        body = json.dumps(payload).encode()
        req_headers = {"Content-Type": "application/json", **(headers or {})}
        last_err: Exception | None = None
        for attempt in range(3):
            try:
                req = urllib.request.Request(url, data=body, headers=req_headers, method="POST")
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    return json.loads(resp.read())
            except urllib.error.HTTPError as err:
                if 400 <= err.code < 500:
                    raise RuntimeError(f"{self.name}: HTTP {err.code} from {url}: {err.read()[:300]!r}") from err
                last_err = err
                time.sleep(2**attempt)
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as err:
                last_err = err
                time.sleep(2**attempt)
        raise RuntimeError(f"{self.name}: request to {url} failed after 3 attempts: {last_err}")

    def _complete(self, record: EvalRecord) -> str:
        raise NotImplementedError

    def _safe_complete(self, record: EvalRecord) -> str:
        try:
            return self._complete(record)
        except RuntimeError as err:
            log.error("%s [%s]: %s", self.name, record.id, err)
            return ""

    def generate(self, records: Sequence[EvalRecord]) -> list[str]:
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            return list(_progress(pool.map(self._safe_complete, records), len(records), self.name))


class OllamaBackend(_HTTPBackend):
    def __init__(self, model: str, url: str, json_mode: bool, no_think: bool, **kw) -> None:
        super().__init__(**kw)
        self.name = f"ollama:{model}"
        self.model = model
        self.url = url.rstrip("/") + "/api/chat"
        self.json_mode = json_mode
        self.no_think = no_think

    def _complete(self, record: EvalRecord) -> str:
        payload = {
            "model": self.model,
            "messages": build_messages(record.input_text),
            "stream": False,
            "options": {"temperature": 0.0, "seed": 0, "num_predict": self.max_new_tokens, "num_ctx": 8192},
        }
        if self.json_mode:
            payload["format"] = "json"
        if self.no_think:
            payload["think"] = False  # hybrid-reasoning models (e.g. Qwen3.5): answer directly
        try:
            return self._post(self.url, payload)["message"]["content"]
        except RuntimeError as err:
            if "think" not in payload or "400" not in str(err):
                raise
            # Model template without a thinking switch: Ollama rejects `think`; retry without it.
            log.warning("%s rejected think=false; retrying without it", self.name)
            self.no_think = False
            payload.pop("think")
            return self._post(self.url, payload)["message"]["content"]


class OpenAICompatBackend(_HTTPBackend):
    def __init__(self, model: str, base_url: str, **kw) -> None:
        super().__init__(**kw)
        self.name = f"openai:{model}"
        self.model = model
        self.url = base_url.rstrip("/") + "/chat/completions"
        key = os.environ.get("OPENAI_API_KEY")
        self.headers = {"Authorization": f"Bearer {key}"} if key else {}

    def _complete(self, record: EvalRecord) -> str:
        payload = {
            "model": self.model,
            "messages": build_messages(record.input_text),
            "temperature": 0.0,
            "max_tokens": self.max_new_tokens,
            "seed": 0,
        }
        return self._post(self.url, payload, self.headers)["choices"][0]["message"]["content"]


class HFBackend:
    """Greedy decoding with transformers (equivalent to temperature=0.0)."""

    def __init__(
        self, model_id: str, batch_size: int, max_new_tokens: int, trust_remote_code: bool, no_think: bool = False
    ) -> None:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self.name = f"hf:{model_id}"
        self._torch = torch
        self.batch_size = batch_size
        self.max_new_tokens = max_new_tokens
        self.template_kwargs = {"enable_thinking": False} if no_think else {}
        self.tok = AutoTokenizer.from_pretrained(model_id, trust_remote_code=trust_remote_code)
        self.tok.padding_side = "left"
        if self.tok.pad_token is None:
            self.tok.pad_token = self.tok.eos_token
        from transformers import AutoConfig

        # Qwen3.5 checkpoints are vision-language models (Qwen3_5ForConditionalGeneration);
        # load them with the matching class so the language-model weights map correctly.
        archs = AutoConfig.from_pretrained(model_id, trust_remote_code=trust_remote_code).architectures or []
        if any(a.endswith("ForConditionalGeneration") for a in archs):
            from transformers import AutoModelForImageTextToText as AutoModel
        else:
            AutoModel = AutoModelForCausalLM
        self.model = AutoModel.from_pretrained(
            model_id, dtype="auto", device_map="auto", trust_remote_code=trust_remote_code
        ).eval()
        torch.manual_seed(0)

    def _render(self, record: EvalRecord) -> str:
        messages = build_messages(record.input_text)
        if self.tok.chat_template:
            return self.tok.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True, **self.template_kwargs
            )
        return "\n\n".join(m["content"] for m in messages) + "\n\nJSON:\n"

    def generate(self, records: Sequence[EvalRecord]) -> list[str]:
        outputs: list[str] = []
        batches = [records[i : i + self.batch_size] for i in range(0, len(records), self.batch_size)]
        for batch in _progress(batches, len(batches), self.name):
            enc = self.tok(
                [self._render(r) for r in batch], return_tensors="pt", padding=True, add_special_tokens=False
            ).to(self.model.device)
            with self._torch.inference_mode():
                gen = self.model.generate(
                    **enc,
                    do_sample=False,
                    temperature=None,
                    top_p=None,
                    top_k=None,
                    max_new_tokens=self.max_new_tokens,
                    pad_token_id=self.tok.pad_token_id,
                )
            outputs.extend(self.tok.batch_decode(gen[:, enc["input_ids"].shape[1] :], skip_special_tokens=True))
        return outputs


def make_backend(spec: str, args: argparse.Namespace) -> Backend:
    http_kw = {"workers": args.workers, "timeout": args.timeout, "max_new_tokens": args.max_new_tokens}
    kind, sep, rest = spec.partition(":")
    if spec == "oracle":
        return OracleBackend()
    if spec == "regex":
        return RegexBaselineBackend()
    if sep and kind == "file":
        return FileBackend(rest)
    if sep and kind == "ollama":
        model, _, url = rest.partition("@")
        return OllamaBackend(model, url or args.ollama_url, args.ollama_json_mode, args.no_think, **http_kw)
    if sep and kind == "openai":
        model, _, url = rest.partition("@")
        if not url:
            raise SystemExit("openai: spec needs a base URL, e.g. openai:my-model@http://localhost:8000/v1")
        return OpenAICompatBackend(model, url, **http_kw)
    model_id = rest if (sep and kind == "hf") else spec  # bare ids and Windows paths ("C:\...") land here
    return HFBackend(model_id, args.batch_size, args.max_new_tokens, args.trust_remote_code, args.no_think)


# --------------------------------------------------------------------------- #
# Scoring
# --------------------------------------------------------------------------- #

_FENCE = re.compile(r"^```(?:json)?\s*\n?(.*?)\n?\s*```$", re.S)


def parse_output(raw: str) -> tuple[AuditReport | None, str | None, str | None]:
    """Strictly validate raw model output. Returns (report, error_code, detail).

    A single wrapping ```json fence is tolerated (and logged); any other text
    around the JSON object makes the row invalid.
    """
    text = raw.strip()
    if m := _FENCE.match(text):
        text = m.group(1).strip()
    if not text:
        return None, "empty_output", None
    try:
        return AuditReport.model_validate_json(text), None, None
    except ValidationError as err:
        errors = err.errors(include_url=False)
        code = "invalid_json" if any(e["type"] == "json_invalid" for e in errors) else "schema_error"
        detail = "; ".join(f"{'.'.join(map(str, e['loc'])) or '<root>'}: {e['msg']}" for e in errors[:5])
        return None, code, detail


def _variant_pattern(value: str) -> re.Pattern[str]:
    """Match a PII value even if the model re-spaced or re-punctuated it."""
    chars = [re.escape(c) for c in value if c.isalnum()]
    if len(chars) < 6:
        return re.compile(re.escape(value), re.IGNORECASE)
    return re.compile(r"[\W_]{0,3}".join(chars), re.IGNORECASE)


@dataclass
class RowResult:
    id: str
    tags: list[str]
    valid: bool
    error_code: str | None
    error_detail: str | None
    fenced: bool
    gold_rules: frozenset[str]
    pred_rules: frozenset[str]
    pii_total: int
    pii_leaked: list[dict]
    residual_leaks: list[dict]
    evidence_total: int
    ungrounded_quotes: list[str]
    verdict_correct: bool
    doc_type_correct: bool
    severity_mismatches: list[str]
    raw_output: str

    @property
    def failure_codes(self) -> list[str]:
        codes: list[str] = []
        if not self.valid:
            return [self.error_code or "invalid"]
        codes += [f"missed_rule:{r}" for r in sorted(self.gold_rules - self.pred_rules)]
        codes += [f"spurious_rule:{r}" for r in sorted(self.pred_rules - self.gold_rules)]
        codes += sorted({f"pii_leak:{p['kind']}" for p in self.pii_leaked + self.residual_leaks})
        if self.ungrounded_quotes:
            codes.append("ungrounded_evidence")
        if not self.verdict_correct:
            codes.append("verdict_mismatch")
        if not self.doc_type_correct:
            codes.append("doc_type_mismatch")
        codes += [f"severity_mismatch:{r}" for r in self.severity_mismatches]
        return codes


def score_row(record: EvalRecord, raw: str) -> RowResult:
    report, error_code, detail = parse_output(raw)
    gold = record.label
    fenced = raw.strip().startswith("```")

    if report is None:
        # An unusable output cannot be trusted to have redacted anything.
        return RowResult(
            id=record.id, tags=record.tags, valid=False, error_code=error_code, error_detail=detail,
            fenced=fenced, gold_rules=gold.rule_ids, pred_rules=frozenset(),
            pii_total=len(record.pii), pii_leaked=[p.model_dump() for p in record.pii], residual_leaks=[],
            evidence_total=0, ungrounded_quotes=[], verdict_correct=False, doc_type_correct=False,
            severity_mismatches=[], raw_output=raw,
        )  # fmt: skip

    text = report.redacted_text
    # Leakage is checked over EVERY string the model emits: a raw value copied into an
    # evidence_quote or suggested_redline is as much a leak as one left in redacted_text.
    emitted = "\n".join([text] + [s for v in report.violations for s in (v.evidence_quote, v.suggested_redline)])
    leaked = [p.model_dump() for p in record.pii if p.value in emitted or _variant_pattern(p.value).search(emitted)]
    gold_values = {p.value for p in record.pii}
    residual = [
        {"kind": m.kind, "value": m.value}
        for m in scan_pii(emitted)
        if m.value in record.input_text and m.value not in gold_values
    ]
    ungrounded = [v.evidence_quote for v in report.violations if v.evidence_quote not in text]
    severity_mismatches = sorted(
        {v.rule_id for v in report.violations if v.severity != POLICY_RULEBOOK[v.rule_id].severity}
    )

    return RowResult(
        id=record.id, tags=record.tags, valid=True, error_code=None, error_detail=None, fenced=fenced,
        gold_rules=gold.rule_ids, pred_rules=report.rule_ids,
        pii_total=len(record.pii), pii_leaked=leaked, residual_leaks=residual,
        evidence_total=len(report.violations), ungrounded_quotes=ungrounded,
        verdict_correct=report.is_compliant == gold.is_compliant,
        doc_type_correct=report.doc_type == gold.doc_type,
        severity_mismatches=severity_mismatches, raw_output=raw,
    )  # fmt: skip


def _pct(num: float, den: float) -> float | None:
    return None if den == 0 else 100.0 * num / den


@dataclass
class Summary:
    model: str
    n: int
    seconds: float
    json_validity: float | None
    violation_precision: float | None
    violation_recall: float | None
    violation_f1: float | None
    exact_rule_set_match: float | None
    pii_redaction_recall: float | None
    zero_leak_rows: float | None
    evidence_grounding: float | None
    verdict_accuracy: float | None
    per_rule_f1: dict[str, float | None] = field(default_factory=dict)
    failure_clusters: dict[str, int] = field(default_factory=dict)


def summarize(model: str, rows: list[RowResult], seconds: float) -> Summary:
    n = len(rows)
    tp = sum(len(r.gold_rules & r.pred_rules) for r in rows)
    fp = sum(len(r.pred_rules - r.gold_rules) for r in rows)
    fn = sum(len(r.gold_rules - r.pred_rules) for r in rows)
    precision, recall = _pct(tp, tp + fp), _pct(tp, tp + fn)
    if tp + fp + fn == 0:
        f1 = 100.0  # no violations anywhere, none predicted
    else:
        f1 = 100.0 * 2 * tp / (2 * tp + fp + fn)

    per_rule: dict[str, float | None] = {}
    for rule_id in POLICY_RULEBOOK:
        r_tp = sum(rule_id in r.gold_rules and rule_id in r.pred_rules for r in rows)
        r_fp = sum(rule_id not in r.gold_rules and rule_id in r.pred_rules for r in rows)
        r_fn = sum(rule_id in r.gold_rules and rule_id not in r.pred_rules for r in rows)
        per_rule[rule_id] = None if r_tp + r_fp + r_fn == 0 else 100.0 * 2 * r_tp / (2 * r_tp + r_fp + r_fn)

    pii_total = sum(r.pii_total for r in rows)
    pii_leaked = sum(len(r.pii_leaked) for r in rows)
    clusters = Counter(code for r in rows for code in r.failure_codes)

    return Summary(
        model=model,
        n=n,
        seconds=seconds,
        json_validity=_pct(sum(r.valid for r in rows), n),
        violation_precision=precision,
        violation_recall=recall,
        violation_f1=f1,
        exact_rule_set_match=_pct(sum(r.valid and r.gold_rules == r.pred_rules for r in rows), n),
        pii_redaction_recall=_pct(pii_total - pii_leaked, pii_total),
        zero_leak_rows=_pct(sum(not r.pii_leaked and not r.residual_leaks for r in rows), n),
        evidence_grounding=_pct(
            sum(r.evidence_total - len(r.ungrounded_quotes) for r in rows), sum(r.evidence_total for r in rows)
        ),
        verdict_accuracy=_pct(sum(r.verdict_correct for r in rows), n),
        per_rule_f1=per_rule,
        failure_clusters=dict(clusters.most_common()),
    )


# --------------------------------------------------------------------------- #
# Reporting
# --------------------------------------------------------------------------- #

HEADLINE: list[tuple[str, Callable[[Summary], float | None]]] = [
    ("JSON Schema Validity", lambda s: s.json_validity),
    ("Violation F1", lambda s: s.violation_f1),
    ("PII Redaction Recall", lambda s: s.pii_redaction_recall),
    ("Evidence Grounding", lambda s: s.evidence_grounding),
    ("Zero-Leak Rows", lambda s: s.zero_leak_rows),
    ("Exact Rule-Set Match", lambda s: s.exact_rule_set_match),
    ("Verdict Acc.", lambda s: s.verdict_accuracy),
]


def _fmt(v: float | None) -> str:
    return "n/a" if v is None else f"{v:.1f}%"


def _fmt_delta(new: float | None, base: float | None) -> str:
    return "n/a" if new is None or base is None else f"{new - base:+.1f} pp"


def render_markdown(summaries: list[Summary], data_path: Path) -> str:
    head = "| Model | N | " + " | ".join(name for name, _ in HEADLINE) + " | Sec/doc |"
    sep = "|---|---:|" + "---:|" * len(HEADLINE) + "---:|"
    lines = [
        f"## AuditGuard-Adapt benchmark — `{data_path}` (prompt {PROMPT_VERSION}, temperature 0.0)",
        "",
        head,
        sep,
    ]
    for s in summaries:
        cells = " | ".join(_fmt(get(s)) for _, get in HEADLINE)
        lines.append(f"| `{s.model}` | {s.n} | {cells} | {s.seconds / max(s.n, 1):.2f} |")
    if len(summaries) > 1:
        base = summaries[0]
        for s in summaries[1:]:
            cells = " | ".join(_fmt_delta(get(s), get(base)) for _, get in HEADLINE)
            lines.append(f"| Δ `{s.model}` vs `{base.model}` | | {cells} | |")

    lines += ["", "### Per-rule F1", "", "| Rule | " + " | ".join(f"`{s.model}`" for s in summaries) + " |"]
    lines.append("|---|" + "---:|" * len(summaries))
    for rule_id, rule in POLICY_RULEBOOK.items():
        cells = " | ".join(_fmt(s.per_rule_f1.get(rule_id)) for s in summaries)
        lines.append(f"| {rule_id} {rule.title} | {cells} |")

    lines += ["", "### Top failure clusters", ""]
    for s in summaries:
        top = list(s.failure_clusters.items())[:8]
        rendered = ", ".join(f"`{code}` ×{count}" for code, count in top) or "none"
        lines.append(f"- `{s.model}`: {rendered}")
    return "\n".join(lines) + "\n"


def _slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")[:120]


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #


def load_records(path: Path, limit: int | None) -> list[EvalRecord]:
    if not path.exists():
        raise SystemExit(f"{path} not found; run `python generate_seeds.py` first")
    records = []
    with path.open(encoding="utf-8") as fh:
        for line_no, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                records.append(EvalRecord.model_validate_json(line))
            except ValidationError as err:
                raise SystemExit(f"{path}:{line_no}: invalid gold record:\n{err}") from err
    ids = [r.id for r in records]
    if len(ids) != len(set(ids)):
        raise SystemExit(f"{path}: duplicate record ids")
    return records[:limit] if limit else records


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model", action="append", required=True, help="model spec; repeat to compare (first = baseline)")
    p.add_argument("--data", type=Path, default=DEFAULT_DATA)
    p.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    p.add_argument("--limit", type=int, default=None, help="evaluate only the first N records")
    p.add_argument("--max-new-tokens", type=int, default=1536)
    p.add_argument("--batch-size", type=int, default=4, help="HF backend batch size")
    p.add_argument("--workers", type=int, default=4, help="concurrent requests for HTTP backends")
    p.add_argument("--timeout", type=float, default=300.0, help="HTTP request timeout (s)")
    p.add_argument("--ollama-url", default="http://localhost:11434")
    p.add_argument("--ollama-json-mode", action="store_true", help="use Ollama constrained JSON output")
    p.add_argument("--trust-remote-code", action="store_true")
    p.add_argument("--no-think", action="store_true", help="disable reasoning mode (Qwen3.x enable_thinking / Ollama think)")
    p.add_argument("--fail-under-validity", type=float, default=None, help="exit 1 if any model is below this %")
    p.add_argument("-v", "--verbose", action="store_true")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):  # Windows consoles default to cp1252
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(levelname)s %(message)s")

    records = load_records(args.data, args.limit)
    log.info("loaded %d records from %s", len(records), args.data)

    pred_dir = args.out_dir / "predictions"
    pred_dir.mkdir(parents=True, exist_ok=True)
    failures_path = args.out_dir / "failures.jsonl"

    summaries: list[Summary] = []
    with failures_path.open("w", encoding="utf-8") as failures_fh:
        for spec in args.model:
            backend = make_backend(spec, args)
            log.info("running %s on %d records", backend.name, len(records))
            start = time.perf_counter()
            outputs = backend.generate(records)
            elapsed = time.perf_counter() - start
            if len(outputs) != len(records):
                raise RuntimeError(f"{backend.name} returned {len(outputs)} outputs for {len(records)} records")

            with (pred_dir / f"{_slug(backend.name)}.jsonl").open("w", encoding="utf-8") as fh:
                for rec, out in zip(records, outputs, strict=True):
                    fh.write(json.dumps({"id": rec.id, "output": out}, ensure_ascii=False) + "\n")

            rows = [score_row(rec, out) for rec, out in zip(records, outputs, strict=True)]
            for row in rows:
                if codes := row.failure_codes:
                    failures_fh.write(json.dumps({
                        "model": backend.name,
                        "id": row.id,
                        "tags": row.tags,
                        "failures": codes,
                        "error_detail": row.error_detail,
                        "fenced_output": row.fenced,
                        "missed_rules": sorted(row.gold_rules - row.pred_rules),
                        "spurious_rules": sorted(row.pred_rules - row.gold_rules),
                        "leaked_pii": row.pii_leaked,
                        "residual_regex_leaks": row.residual_leaks,
                        "ungrounded_quotes": row.ungrounded_quotes,
                        "raw_output": row.raw_output[:RAW_OUTPUT_LOG_CHARS],
                    }, ensure_ascii=False) + "\n")  # fmt: skip
            summaries.append(summarize(backend.name, rows, elapsed))
            del backend  # free GPU memory before the next model

    report = render_markdown(summaries, args.data)
    print(report)
    (args.out_dir / "benchmark.md").write_text(report, encoding="utf-8")
    (args.out_dir / "summary.json").write_text(
        json.dumps([s.__dict__ for s in summaries], indent=2, ensure_ascii=False), encoding="utf-8"
    )
    log.info("wrote %s, %s and %s", args.out_dir / "benchmark.md", args.out_dir / "summary.json", failures_path)

    if args.fail_under_validity is not None:
        low = [s.model for s in summaries if (s.json_validity or 0.0) < args.fail_under_validity]
        if low:
            log.error("JSON validity below %.1f%% for: %s", args.fail_under_validity, ", ".join(low))
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
