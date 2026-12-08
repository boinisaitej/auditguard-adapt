import json

from adaption_pipeline import _pick, gate_row, tag_alignment, undouble


def _completion(redacted: str, violations: list[dict], doc_type: str = "incident_log") -> str:
    return json.dumps({
        "doc_type": doc_type, "redacted_text": redacted,
        "is_compliant": not violations, "violations": violations,
    })  # fmt: skip


def _v(rule: str, sev: str, quote: str) -> dict:
    return {"rule_id": rule, "severity": sev, "evidence_quote": quote, "suggested_redline": "fix"}


DOC = "ERROR login failed api_key=Zx9Qw8Er7Ty6 for user"
RED = "ERROR login failed api_key=[API_KEY_REDACTED] for user"


def test_pick_skips_null_strings() -> None:
    assert _pick({"completion": "null", "enhanced_completion": "{}"}, ("completion", "enhanced_completion")) == "{}"


def test_undouble() -> None:
    assert undouble("a b\n\na b") == "a b"
    assert undouble("line1\nline2") == "line1\nline2"


def test_tag_alignment_maps_values_and_rejects_rewrites() -> None:
    assert tag_alignment(DOC, RED) == [("[API_KEY_REDACTED]", "Zx9Qw8Er7Ty6")]
    assert tag_alignment(DOC, RED.replace("failed", "FAILED")) is None


def test_gate_repairs_raw_pii_in_evidence_and_severity() -> None:
    report, reason, repairs = gate_row(DOC, _completion(RED, [_v("SEC-01", "LOW", "api_key=Zx9Qw8Er7Ty6")]))
    assert reason is None
    assert report.violations[0].evidence_quote == "api_key=[API_KEY_REDACTED]"
    assert report.violations[0].severity == "CRITICAL"
    assert set(repairs) == {"evidence_pii", "severity"}


def test_gate_rejects_inconsistent_and_paraphrased_labels() -> None:
    # credential tag present but SEC-01 missing
    assert gate_row(DOC, _completion(RED, []))[1].startswith("label_inconsistent")
    # paraphrased evidence
    bad = _v("SEC-01", "CRITICAL", "the key was logged")
    assert gate_row(DOC, _completion(RED, [bad]))[1].startswith("ungrounded_evidence")
    # leaked PII in redacted_text
    assert gate_row(DOC, _completion(DOC, []))[1].startswith("pii_leak")


def test_gate_dedupes_rule_entries() -> None:
    v = _v("SEC-01", "CRITICAL", "api_key=[API_KEY_REDACTED]")
    report, reason, repairs = gate_row(DOC, _completion(RED, [v, v]))
    assert reason is None and len(report.violations) == 1 and "dedupe_rules" in repairs
