"""Canonical prompt for AuditGuard-Adapt.

Training seeds (generate_seeds.py), Adaption Adaptive Data uploads and evaluation
(eval_benchmark.py) all build messages through this module, so the model is
always evaluated on exactly the prompt format it was trained on.
"""

from __future__ import annotations

from functools import lru_cache

from schema import POLICY_RULEBOOK, REDACTION_TAGS

PROMPT_VERSION = "v1"


def _render_rulebook() -> str:
    lines = []
    for rule in POLICY_RULEBOOK.values():
        applies = ", ".join(rule.applies_to)
        signals = "; ".join(rule.violation_signals)
        lines.append(
            f"- {rule.rule_id} | severity={rule.severity} | applies_to={applies}\n"
            f"  {rule.title}: {rule.requirement}\n"
            f"  Violation signals: {signals}"
        )
    return "\n".join(lines)


@lru_cache(maxsize=1)
def system_prompt() -> str:
    tags = ", ".join(sorted(REDACTION_TAGS))
    return f"""You are AuditGuard-Adapt, a compliance auditor for Indian enterprises.
You receive ONE document: either a vendor contract clause or a production incident log.

Do the following:
1. doc_type: "contract_clause" or "incident_log".
2. redacted_text: copy the document verbatim, replacing every sensitive value with its tag.
   Tags: {tags}.
   Redact Aadhaar, PAN, UPI IDs, emails, phone numbers, IP addresses, API keys, tokens and passwords,
   including obfuscated forms (e.g. "name at domain dot com"). Change nothing else.
3. violations: one entry per rule breached, using ONLY the rulebook below.
   - severity: exactly the severity listed for the rule.
   - evidence_quote: the shortest span that proves the breach, copied character-for-character from redacted_text.
   - suggested_redline: compliant replacement text.
4. is_compliant: true if and only if violations is empty.

Output exactly one JSON object and nothing else (no markdown, no commentary):
{{"doc_type": "...", "redacted_text": "...", "is_compliant": true|false, "violations": [{{"rule_id": "...", "severity": "...", "evidence_quote": "...", "suggested_redline": "..."}}]}}

RULEBOOK
{_render_rulebook()}"""


def user_prompt(document: str) -> str:
    return f"<document>\n{document}\n</document>"


def training_prompt(document: str) -> str:
    """Full single-turn prompt. Adaption raw SFT data has only prompt/completion
    columns (no system role), so instructions and document share one user turn
    in training *and* evaluation."""
    return f"{system_prompt()}\n\n{user_prompt(document)}"


def build_messages(document: str) -> list[dict[str, str]]:
    return [{"role": "user", "content": training_prompt(document)}]
