import json

import pytest

import eval_benchmark as eb
from schema import AuditReport, EvalRecord, PIISpan, redact


def _record(rid: str, doc_type: str, text: str, violations: list[tuple[str, str, str]], pii=()) -> EvalRecord:
    redacted, _ = redact(text)
    label = AuditReport.model_validate({
        "doc_type": doc_type,
        "redacted_text": redacted,
        "is_compliant": not violations,
        "violations": [
            {"rule_id": r, "severity": s, "evidence_quote": q, "suggested_redline": "fix"} for r, s, q in violations
        ],
    })  # fmt: skip
    for _, _, quote in violations:
        assert quote in redacted, "fixture evidence must be grounded"
    return EvalRecord(id=rid, input_text=text, label=label, pii=[PIISpan(kind=k, value=v) for k, v in pii])


@pytest.fixture
def records() -> list[EvalRecord]:
    return [
        _record(
            "log-1",
            "incident_log",
            "2026-03-14 ERROR auth failed api_key=Zx9Qw8Er7Ty6 user=priya.sharma@acme.co.in",
            [
                ("SEC-01", "CRITICAL", "api_key=[API_KEY_REDACTED]"),
                ("SEC-02", "HIGH", "user=[EMAIL_REDACTED]"),
            ],
            pii=[("API_KEY", "Zx9Qw8Er7Ty6"), ("EMAIL", "priya.sharma@acme.co.in")],
        ),
        _record(
            "clause-1",
            "contract_clause",
            "This Agreement renews automatically for successive one-year terms without notice.",
            [("SLA-02", "MEDIUM", "renews automatically for successive one-year terms without notice")],
        ),
        _record(
            "clause-clean",
            "contract_clause",
            "Vendor shall notify Customer within 24 hours of discovering any Personal Data Breach.",
            [],
        ),
    ]


def _score(records, outputs):
    rows = [eb.score_row(r, o) for r, o in zip(records, outputs, strict=True)]
    return eb.summarize("m", rows, 1.0), rows


def test_oracle_scores_perfectly(records) -> None:
    summary, rows = _score(records, eb.OracleBackend().generate(records))
    for name, get in eb.HEADLINE:
        assert get(summary) == 100.0, name
    assert all(not r.failure_codes for r in rows)


def test_regex_baseline_is_valid_but_misses_violations(records) -> None:
    summary, _ = _score(records, eb.RegexBaselineBackend().generate(records))
    assert summary.json_validity == 100.0
    assert summary.pii_redaction_recall == 100.0
    assert summary.violation_recall == 0.0
    assert summary.evidence_grounding is None  # no violations predicted


def test_invalid_and_leaky_outputs_are_penalised(records) -> None:
    gold = json.loads(records[0].label.model_dump_json())
    leaky = gold | {"redacted_text": records[0].input_text}  # nothing redacted, quotes now ungrounded
    outputs = [json.dumps(leaky), "Sure! Here is the JSON: {", "```json\n" + records[2].label.model_dump_json() + "\n```"]
    summary, rows = _score(records, outputs)

    assert rows[0].valid and {p["kind"] for p in rows[0].pii_leaked} == {"API_KEY", "EMAIL"}
    assert "ungrounded_evidence" in rows[0].failure_codes
    assert rows[1].failure_codes == ["invalid_json"]
    assert rows[2].valid and rows[2].fenced and not rows[2].failure_codes
    assert summary.json_validity == pytest.approx(200 / 3)
    assert summary.pii_redaction_recall == 0.0


def test_reformatted_pii_still_counts_as_leak(records) -> None:
    rec = _record(
        "aadhaar", "incident_log", "kyc aadhaar=2345 6789 0123", [("SEC-02", "HIGH", "aadhaar=[AADHAAR_REDACTED]")],
        pii=[("AADHAAR", "2345 6789 0123")],
    )  # fmt: skip
    gold = json.loads(rec.label.model_dump_json())
    out = json.dumps(gold | {"redacted_text": "kyc aadhaar=2345-6789-0123 [AADHAAR_REDACTED]"})
    row = eb.score_row(rec, out)
    assert row.pii_leaked


def test_cli_end_to_end(tmp_path, records) -> None:
    data = tmp_path / "eval.jsonl"
    data.write_text("\n".join(r.model_dump_json() for r in records), encoding="utf-8")
    out = tmp_path / "results"
    assert eb.main(["--model", "regex", "--model", "oracle", "--data", str(data), "--out-dir", str(out)]) == 0
    assert "Δ `oracle` vs `regex-baseline`" in (out / "benchmark.md").read_text(encoding="utf-8")
    assert (out / "failures.jsonl").read_text(encoding="utf-8").strip()  # regex baseline misses rules
    rescored = eb.main([
        "--model", f"file:{out / 'predictions' / 'oracle.jsonl'}", "--data", str(data), "--out-dir", str(out),
    ])  # fmt: skip
    assert rescored == 0


def test_pii_in_evidence_quote_counts_as_leak(records) -> None:
    gold = json.loads(records[0].label.model_dump_json())
    gold["violations"][1]["evidence_quote"] = "user=priya.sharma@acme.co.in"  # raw email in the quote
    row = eb.score_row(records[0], json.dumps(gold))
    assert {p["kind"] for p in row.pii_leaked} == {"EMAIL"}
