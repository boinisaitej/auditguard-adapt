import pytest
from pydantic import ValidationError

from prompts import build_messages, system_prompt
from schema import POLICY_RULEBOOK, AuditReport, redact

# Fake credentials are assembled at runtime so secret scanners never see a key-shaped literal.
FAKE_STRIPE = "sk_" + "live_" + "51HxQ2abcdEFGHijklMNOP"
FAKE_AWS = "AKIA" + "IOSFODNN7EXAMPLE"


@pytest.mark.parametrize(
    ("raw", "tag"),
    [
        ("Aadhaar 2345 6789 0123 on file", "[AADHAAR_REDACTED]"),
        ("aadhaar=234567890123", "[AADHAAR_REDACTED]"),
        ("PAN ABCPK1234F submitted", "[PAN_REDACTED]"),
        ("paid to ravi.k@okhdfcbank today", "[UPI_REDACTED]"),
        ("mail priya.sharma@acme.co.in now", "[EMAIL_REDACTED]"),
        ("call +91 98765 43210", "[PHONE_REDACTED]"),
        ("call 9876543210", "[PHONE_REDACTED]"),
        ("from 10.24.3.117 port 443", "[IP_REDACTED]"),
        (f"key {FAKE_STRIPE} used", "[API_KEY_REDACTED]"),
        (f"{FAKE_AWS} leaked", "[API_KEY_REDACTED]"),
        ("Authorization: Bearer abc123def456ghi789", "[API_KEY_REDACTED]"),
        ("api_key=Zx9Qw8Er7Ty6", "[API_KEY_REDACTED]"),
        ("password: hunter2!!", "[PASSWORD_REDACTED]"),
        ("postgres://svc:S3cr3tPw@db.internal:5432/app", "[PASSWORD_REDACTED]"),
    ],
)
def test_redact_each_kind(raw: str, tag: str) -> None:
    text, matches = redact(raw)
    assert tag in text
    assert matches


@pytest.mark.parametrize(
    "clean",
    [
        "2026-03-14T10:22:31.512Z INFO request completed in 182ms",
        "Uptime commitment of 99.9% measured monthly; fees of INR 5,00,000 per annum.",
        "epoch=1718000000000 order=INV-2026-000123 retries=3",
        "Vendor shall notify Customer within 24 hours of discovery.",
    ],
)
def test_redact_leaves_clean_text_alone(clean: str) -> None:
    text, matches = redact(clean)
    assert text == clean
    assert matches == []


def test_redact_does_not_double_tag() -> None:
    once, _ = redact(f"api_key={FAKE_STRIPE} email a.b@c.com")
    twice, matches = redact(once)
    assert once == twice
    assert matches == []


def test_rulebook_has_ten_rules_with_valid_severities() -> None:
    assert len(POLICY_RULEBOOK) == 10
    assert {r.category for r in POLICY_RULEBOOK.values()} == {"DPDP", "SLA", "SECURITY"}


def _report(**overrides) -> dict:
    base = {
        "doc_type": "incident_log",
        "redacted_text": "api_key=[API_KEY_REDACTED]",
        "is_compliant": False,
        "violations": [{
            "rule_id": "SEC-01", "severity": "CRITICAL",
            "evidence_quote": "api_key=[API_KEY_REDACTED]", "suggested_redline": "mask secrets",
        }],
    }  # fmt: skip
    return base | overrides


def test_audit_report_accepts_valid() -> None:
    assert AuditReport.model_validate(_report()).rule_ids == {"SEC-01"}


@pytest.mark.parametrize(
    "bad",
    [
        {"is_compliant": True},  # verdict contradicts violations
        {"doc_type": "email"},
        {"is_compliant": "false"},  # strict: no string -> bool coercion
        {"extra_field": 1},
        {"violations": [{"rule_id": "GDPR-01", "severity": "HIGH", "evidence_quote": "x", "suggested_redline": "y"}]},
    ],
)
def test_audit_report_rejects_invalid(bad: dict) -> None:
    with pytest.raises(ValidationError):
        AuditReport.model_validate(_report(**bad))


def test_prompt_mentions_every_rule() -> None:
    prompt = system_prompt()
    assert all(rule_id in prompt for rule_id in POLICY_RULEBOOK)
    (message,) = build_messages("doc")
    assert message["role"] == "user"
    assert message["content"].startswith(prompt) and message["content"].endswith("</document>")
