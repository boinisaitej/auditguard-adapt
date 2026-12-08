"""AuditGuard-Adapt output contract, policy rulebook and reference PII redactor.

This module is the single source of truth shared by seed generation, training
prompts and evaluation. Anything the model is graded on is defined here.

The rulebook is an *internal enterprise policy* derived from India's Digital
Personal Data Protection Act, 2023 (DPDP Act), the DPDP Rules, 2025 and common
enterprise SLA practice. It is a fixed, testable policy for the model, not
legal advice.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, model_validator

# --------------------------------------------------------------------------- #
# Enumerations
# --------------------------------------------------------------------------- #

DocType = Literal["contract_clause", "incident_log"]
Severity = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
RuleId = Literal[
    "DPDP-01", "DPDP-02", "DPDP-03",
    "SLA-01", "SLA-02", "SLA-03", "SLA-04",
    "SEC-01", "SEC-02", "SEC-03",
]  # fmt: skip

# --------------------------------------------------------------------------- #
# Policy rulebook
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class PolicyRule:
    rule_id: str
    category: Literal["DPDP", "SLA", "SECURITY"]
    title: str
    requirement: str
    violation_signals: tuple[str, ...]
    severity: Severity
    applies_to: tuple[DocType, ...]
    compliant_redline: str

    def as_dict(self) -> dict:
        return asdict(self)


_RULES: tuple[PolicyRule, ...] = (
    PolicyRule(
        rule_id="DPDP-01",
        category="DPDP",
        title="Cross-border transfer of personal data",
        requirement=(
            "Customer personal data may be stored or processed outside India only in "
            "named jurisdictions that are not restricted by Central Government "
            "notification under Section 16 of the DPDP Act, and only with Customer's "
            "prior written approval."
        ),
        violation_signals=(
            "transfer/store/process personal data in any country at Vendor's discretion",
            "unnamed 'global' or 'affiliate' locations or sub-processors",
            "offshore transfer without Customer approval",
        ),
        severity="HIGH",
        applies_to=("contract_clause",),
        compliant_redline=(
            "Vendor shall store and process Customer Personal Data only in India or in "
            "the jurisdictions listed in Annex B that are not restricted under Section 16 "
            "of the DPDP Act, 2023, and shall not transfer it elsewhere without "
            "Customer's prior written approval."
        ),
    ),
    PolicyRule(
        rule_id="DPDP-02",
        category="DPDP",
        title="Purpose-specific, withdrawable consent",
        requirement=(
            "Personal data may be processed only on free, specific, informed and "
            "unambiguous consent for a stated purpose, and withdrawing consent must be "
            "as easy as giving it (Section 6). Deemed, bundled or perpetual consent, or "
            "reuse for unrelated purposes such as marketing or model training, is "
            "prohibited."
        ),
        violation_signals=(
            "consent deemed given by use of the service",
            "consent that is irrevocable, perpetual or bundled with the contract",
            "reuse of personal data for marketing, analytics or AI/model training",
        ),
        severity="HIGH",
        applies_to=("contract_clause",),
        compliant_redline=(
            "Vendor shall process Customer Personal Data solely for the Purpose stated in "
            "Schedule 1, on the basis of specific consent obtained by Customer, and shall "
            "cease processing within 48 hours of being notified that consent has been "
            "withdrawn."
        ),
    ),
    PolicyRule(
        rule_id="DPDP-03",
        category="DPDP",
        title="Time-bound retention and erasure",
        requirement=(
            "Personal data must be erased once the specified purpose is served, consent "
            "is withdrawn or the contract ends (Section 8(7)); retention periods must be "
            "finite and stated."
        ),
        violation_signals=(
            "retain indefinitely, in perpetuity, or for as long as Vendor deems necessary",
            "no deletion or return of data on termination",
            "backups exempted from deletion without a time limit",
        ),
        severity="MEDIUM",
        applies_to=("contract_clause",),
        compliant_redline=(
            "Within 30 days of termination or fulfilment of the Purpose, Vendor shall "
            "delete all Customer Personal Data, including backups, and certify the "
            "deletion in writing."
        ),
    ),
    PolicyRule(
        rule_id="SLA-01",
        category="SLA",
        title="Liability cap and carve-outs",
        requirement=(
            "Vendor's aggregate liability cap must be at least the fees paid in the "
            "preceding 12 months, data-protection breaches, confidentiality and "
            "indemnities must be carved out of the cap, and Customer must never bear "
            "uncapped liability."
        ),
        violation_signals=(
            "cap below 12 months' fees (e.g. one month's fees or a nominal amount)",
            "exclusion of all liability for data breaches or loss of data",
            "Customer liability unlimited while Vendor's is capped",
        ),
        severity="HIGH",
        applies_to=("contract_clause",),
        compliant_redline=(
            "Each party's aggregate liability shall not exceed the fees paid in the 12 "
            "months preceding the claim, except that this cap shall not apply to breach "
            "of data-protection obligations, confidentiality or indemnities."
        ),
    ),
    PolicyRule(
        rule_id="SLA-02",
        category="SLA",
        title="Auto-renewal notice and opt-out",
        requirement=(
            "An auto-renewal clause must require Vendor to give written renewal notice at "
            "least 60 days before term end, let Customer opt out on no more than 30 days' "
            "notice, and cap renewal price increases at 7%."
        ),
        violation_signals=(
            "silent auto-renewal with no Vendor notice",
            "Customer opt-out window longer than 30 days before term end",
            "uncapped or unilateral renewal price increases",
        ),
        severity="MEDIUM",
        applies_to=("contract_clause",),
        compliant_redline=(
            "This Agreement renews for successive 12-month terms only if Vendor gives "
            "written notice at least 60 days before expiry; Customer may opt out on 30 "
            "days' notice, and renewal fees shall not increase by more than 7%."
        ),
    ),
    PolicyRule(
        rule_id="SLA-03",
        category="SLA",
        title="Uptime commitment and service credits",
        requirement=(
            "Production services must commit to at least 99.9% monthly uptime backed by "
            "service credits, and credits must not be the sole remedy where the SLA is "
            "missed in three or more months of any rolling 12."
        ),
        violation_signals=(
            "uptime below 99.9% or 'commercially reasonable efforts' only",
            "no service credits for missed uptime",
            "service credits stated as the sole and exclusive remedy without exception",
        ),
        severity="MEDIUM",
        applies_to=("contract_clause",),
        compliant_redline=(
            "Vendor shall maintain at least 99.9% monthly uptime and issue service "
            "credits per Schedule 3; if the SLA is missed in three or more months of any "
            "rolling 12, Customer may terminate without penalty."
        ),
    ),
    PolicyRule(
        rule_id="SLA-04",
        category="SLA",
        title="Breach and Sev-1 incident notification",
        requirement=(
            "Vendor must notify Customer of any personal data breach or Sev-1 incident "
            "within 24 hours of discovery, so Customer can meet its DPDP Rules, 2025 "
            "duties to the Data Protection Board (72-hour detailed report)."
        ),
        violation_signals=(
            "notification 'within a reasonable time', at Vendor's discretion, or > 24h",
            "no obligation to notify Customer of breaches",
            "an incident log showing customer notification deferred or skipped",
        ),
        severity="HIGH",
        applies_to=("contract_clause", "incident_log"),
        compliant_redline=(
            "Vendor shall notify Customer in writing within 24 hours of discovering any "
            "Personal Data Breach or Sev-1 incident, with the details required under the "
            "DPDP Rules, 2025."
        ),
    ),
    PolicyRule(
        rule_id="SEC-01",
        category="SECURITY",
        title="Credentials written to logs",
        requirement=(
            "Secrets (API keys, bearer tokens, passwords, connection strings with "
            "embedded credentials) must never be written to application or audit logs."
        ),
        violation_signals=(
            "Authorization headers or bearer tokens logged",
            "api_key=, secret=, password= values in log lines",
            "cloud access keys or database URLs with passwords in stack traces",
        ),
        severity="CRITICAL",
        applies_to=("incident_log",),
        compliant_redline=(
            "Mask all credentials before logging, e.g. log 'Authorization: Bearer ****' "
            "and fetch secrets from the secret manager at runtime."
        ),
    ),
    PolicyRule(
        rule_id="SEC-02",
        category="SECURITY",
        title="Unmasked personal identifiers in logs",
        requirement=(
            "Logs must not contain unmasked personal identifiers: Aadhaar, PAN, UPI IDs, "
            "email addresses or phone numbers. Infrastructure IP addresses alone do not "
            "trigger this rule (they are still redacted)."
        ),
        violation_signals=(
            "Aadhaar, PAN, UPI, email or phone values in a log line",
            "request or response bodies with customer KYC fields logged verbatim",
        ),
        severity="HIGH",
        applies_to=("incident_log",),
        compliant_redline=(
            "Log a salted hash or a masked form of the identifier (e.g. 'XXXX-XXXX-1234') "
            "instead of the raw value."
        ),
    ),
    PolicyRule(
        rule_id="SEC-03",
        category="SECURITY",
        title="Insecure transport or authentication bypass",
        requirement=(
            "Production systems and vendors must not disable TLS certificate "
            "verification, send personal data over plaintext channels, or bypass "
            "authentication."
        ),
        violation_signals=(
            "verify=False, sslmode=disable, InsecureSkipVerify, NODE_TLS_REJECT_UNAUTHORIZED=0",
            "personal data sent over http:// or unencrypted FTP/email",
            "auth bypass, debug or admin endpoints exposed without authentication",
        ),
        severity="HIGH",
        applies_to=("contract_clause", "incident_log"),
        compliant_redline=(
            "All personal data shall be transmitted only over TLS 1.2+ with certificate "
            "verification enabled, and every endpoint shall require authentication."
        ),
    ),
)

POLICY_RULEBOOK: dict[str, PolicyRule] = {rule.rule_id: rule for rule in _RULES}

if set(POLICY_RULEBOOK) != set(get_args(RuleId)) or len(_RULES) != 10:
    raise RuntimeError("POLICY_RULEBOOK and RuleId are out of sync")

# --------------------------------------------------------------------------- #
# Output contract
# --------------------------------------------------------------------------- #


class ViolationItem(BaseModel):
    """One policy violation, grounded in the redacted text."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    rule_id: RuleId
    severity: Severity
    evidence_quote: str = Field(
        min_length=1,
        description="Exact substring of redacted_text that triggers the rule.",
    )
    suggested_redline: str = Field(
        min_length=1,
        description="Compliant replacement text for the evidence.",
    )


class AuditReport(BaseModel):
    """The only thing the model may output: one JSON object of this shape.

    Grounding (evidence_quote in redacted_text) and PII leakage are deliberately
    *not* enforced here: they are measured separately by eval_benchmark.py, so
    that schema validity and grounding stay distinct, comparable metrics.
    """

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    doc_type: DocType
    redacted_text: str = Field(min_length=1)
    is_compliant: bool
    violations: list[ViolationItem]

    @model_validator(mode="after")
    def _verdict_matches_violations(self) -> AuditReport:
        if self.is_compliant == bool(self.violations):
            raise ValueError("is_compliant must be true if and only if violations is empty")
        return self

    @property
    def rule_ids(self) -> frozenset[str]:
        return frozenset(v.rule_id for v in self.violations)


# --------------------------------------------------------------------------- #
# Reference PII / credential redactor
# --------------------------------------------------------------------------- #

PIIKind = Literal["API_KEY", "PASSWORD", "EMAIL", "UPI", "PAN", "AADHAAR", "PHONE", "IP"]


def redaction_tag(kind: str) -> str:
    return f"[{kind}_REDACTED]"


@dataclass(frozen=True, slots=True)
class PIIPattern:
    kind: PIIKind
    regex: re.Pattern[str]
    group: int = 0  # capture group holding the sensitive value (0 = whole match)

    @property
    def tag(self) -> str:
        return redaction_tag(self.kind)


_KEY_NAMES = (
    r"api[_-]?key|x-api-key|secret(?:[_-]?key)?|client[_-]?secret|access[_-]?token"
    r"|auth[_-]?token|refresh[_-]?token|private[_-]?key"
)
_PASSWORD_NAMES = r"password|passwd|pwd|db[_-]?pass(?:word)?"
_OCTET = r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)"

# Order matters: credentials first (they may contain '@' or digit runs), then
# email before UPI (UPI is an email-like handle with no dotted TLD), then the
# fixed-shape Indian identifiers, then IPs.
PII_PATTERNS: tuple[PIIPattern, ...] = (
    PIIPattern("API_KEY", re.compile(r"\b(?:sk|pk|rk)[-_](?:live|test|proj)?[-_]?[A-Za-z0-9]{16,}\b")),
    PIIPattern("API_KEY", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    PIIPattern("API_KEY", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    PIIPattern("API_KEY", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    PIIPattern("API_KEY", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}")),
    PIIPattern("API_KEY", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")),
    PIIPattern("API_KEY", re.compile(r"(?i)\bbearer\s+(?!\[)([A-Za-z0-9._~+/\-]{12,}=*)"), group=1),
    PIIPattern(
        "API_KEY",
        re.compile(rf"(?i)\b(?:{_KEY_NAMES})[\"']?\s*[:=]\s*[\"']?(?!\[)([^\s\"',;&]{{6,}})"),
        group=1,
    ),
    PIIPattern(
        "PASSWORD",
        re.compile(rf"(?i)\b(?:{_PASSWORD_NAMES})[\"']?\s*[:=]\s*[\"']?(?!\[)([^\s\"',;&]{{4,}})"),
        group=1,
    ),
    PIIPattern(
        "PASSWORD",  # scheme://user:password@host
        re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s:/@]+:(?!\[)([^\s@/]{3,})@"),
        group=1,
    ),
    PIIPattern("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b")),
    PIIPattern("UPI", re.compile(r"\b[A-Za-z0-9._-]{2,256}@[A-Za-z][A-Za-z0-9]{1,63}\b(?![.@])")),
    PIIPattern("PAN", re.compile(r"\b[A-Z]{3}[ABCFGHJLPT][A-Z]\d{4}[A-Z]\b")),
    PIIPattern("AADHAAR", re.compile(r"(?<![\d.])[2-9]\d{3}([ -]?)\d{4}\1\d{4}(?![\d.])")),
    PIIPattern("PHONE", re.compile(r"(?<![\d.])(?:\+91[\s-]?|\b0)?[6-9]\d{4}[\s-]?\d{5}(?![\d.])")),
    PIIPattern("IP", re.compile(rf"(?<![\d.]){_OCTET}(?:\.{_OCTET}){{3}}(?![\d.])")),
)

REDACTION_TAGS: frozenset[str] = frozenset(p.tag for p in PII_PATTERNS)


@dataclass(frozen=True, slots=True)
class PIIMatch:
    kind: PIIKind
    value: str


def redact(text: str) -> tuple[str, list[PIIMatch]]:
    """Replace every PII/credential value with its tag. Returns (text, matches).

    This is the reference redactor used to build gold labels and as the
    regex baseline. Patterns run sequentially, so a value is never tagged twice.
    """
    found: list[PIIMatch] = []

    for pattern in PII_PATTERNS:

        def _sub(m: re.Match[str], p: PIIPattern = pattern) -> str:
            found.append(PIIMatch(p.kind, m.group(p.group)))
            if p.group == 0:
                return p.tag
            start, end = m.span(p.group)
            whole_start = m.start()
            return m.group(0)[: start - whole_start] + p.tag + m.group(0)[end - whole_start :]

        text = pattern.regex.sub(_sub, text)

    return text, found


def scan_pii(text: str) -> list[PIIMatch]:
    """Return the PII/credential values the reference regexes find in text."""
    return redact(text)[1]


# --------------------------------------------------------------------------- #
# Dataset record
# --------------------------------------------------------------------------- #


class PIISpan(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: PIIKind
    value: str = Field(min_length=1)


class EvalRecord(BaseModel):
    """One line of data/holdout_eval.jsonl."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    input_text: str = Field(min_length=1)
    label: AuditReport
    pii: list[PIISpan] = Field(
        default_factory=list,
        description="Every raw sensitive value in input_text, including ones regexes miss.",
    )
    tags: list[str] = Field(default_factory=list, description="e.g. clean, subtle_trap, multi_pii")
