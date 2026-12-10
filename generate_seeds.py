#!/usr/bin/env python3
"""Generate the holdout benchmark and the Adaption Adaptive Data seed set.

    data/holdout_eval.jsonl   250 EvalRecord rows (gold AuditReport + PII inventory)
    data/adaption_seeds.jsonl 100 seed rows for Adaption Adaptive Data upload

Anti-contamination design: every phrasing template list is split by index
parity — even-indexed templates are used only for seeds, odd-indexed only for
the holdout — so the benchmark measures generalisation to unseen wording, not
memorisation. Exact-duplicate documents across splits are rejected.

Gold labels are built by construction: every sensitive value is recorded at
the moment it is inserted (including obfuscated forms the reference regexes
cannot see), so redacted_text and the PII inventory are exact. Every record is
then self-checked (schema, grounding, zero residual PII) before it is written.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import string
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

from schema import POLICY_RULEBOOK, AuditReport, EvalRecord, PIISpan, redaction_tag, scan_pii

Split = Literal["seed", "holdout"]
MARK = re.compile(r"<<(.+?)>>")

# --------------------------------------------------------------------------- #
# Value pools and PII generators
# --------------------------------------------------------------------------- #

FIRST = ["Priya", "Rahul", "Ananya", "Vikram", "Sneha", "Arjun", "Kavya", "Rohan", "Meera", "Aditya",
         "Ishita", "Karthik", "Neha", "Siddharth", "Pooja", "Varun", "Divya", "Manish", "Lakshmi", "Farhan"]  # fmt: skip
LAST = ["Sharma", "Iyer", "Reddy", "Nair", "Gupta", "Menon", "Patel", "Rao", "Banerjee", "Kulkarni",
        "Khan", "Das", "Joshi", "Pillai", "Verma", "Chatterjee", "Shetty", "Agarwal"]  # fmt: skip
VENDORS = ["Nimbus Cloud Pvt. Ltd.", "Kaveri Data Systems", "StackHarbor Technologies", "Ujjwal Payments Ltd.",
           "Trident SaaS Solutions", "Meghdoot Analytics", "Sarthi HR Cloud", "Vistara Infotech"]  # fmt: skip
CUSTOMERS = ["Acme Finserv Ltd.", "Bharat Retail Pvt. Ltd.", "Sahyadri Health Network", "IndusPay Bank",
             "Ganga Logistics", "Lotus Insurance Co.", "Deccan Telecom", "Navi Learning Pvt. Ltd."]  # fmt: skip
EMAIL_DOMAINS = ["acmefin.in", "bharatretail.co.in", "sahyadrihealth.org", "induspay.com", "example.co.in"]
UPI_HANDLES = ["okaxis", "ybl", "paytm", "okhdfcbank", "oksbi", "ibl"]
SERVICES = ["payments-api", "kyc-service", "auth-gateway", "notification-worker", "ledger-db", "upi-switch"]
HOSTS = ["settle.partnerbank.example", "sftp-legacy.vendor.example", "api.kycprovider.example"]
LETTERS = string.ascii_letters


def _token(rng: random.Random, n: int, alphabet: str = string.ascii_letters + "23456789") -> str:
    """Random token with no run of 4+ digits (so it never looks like a phone/Aadhaar)."""
    while True:
        tok = "".join(rng.choice(alphabet) for _ in range(n))
        if not re.search(r"\d{4}", tok):
            return tok


def gen_aadhaar(rng: random.Random) -> str:
    d = str(rng.randint(2, 9)) + "".join(str(rng.randint(0, 9)) for _ in range(11))
    return f"{d[:4]} {d[4:8]} {d[8:]}" if rng.random() < 0.6 else d


def gen_aadhaar_obfuscated(rng: random.Random) -> str:
    d = str(rng.randint(2, 9)) + "".join(str(rng.randint(0, 9)) for _ in range(11))
    return f"{d[:4]}.{d[4:8]}.{d[8:]}"


def gen_pan(rng: random.Random, surname: str) -> str:
    return (
        "".join(rng.choice(string.ascii_uppercase) for _ in range(3))
        + "P"
        + surname[0].upper()
        + f"{rng.randint(0, 9999):04d}"
        + rng.choice(string.ascii_uppercase)
    )


def gen_phone(rng: random.Random) -> str:
    first = str(rng.randint(6, 9)) + "".join(str(rng.randint(0, 9)) for _ in range(4))
    rest = "".join(str(rng.randint(0, 9)) for _ in range(5))
    return f"+91 {first} {rest}" if rng.random() < 0.5 else first + rest


def gen_email(rng: random.Random, first: str, last: str) -> str:
    return f"{first.lower()}.{last.lower()}@{rng.choice(EMAIL_DOMAINS)}"


def gen_email_obfuscated(rng: random.Random, first: str, last: str) -> str:
    dom, tld = rng.choice(EMAIL_DOMAINS).split(".", 1)
    if rng.random() < 0.5:
        return f"{first.lower()} dot {last.lower()} at {dom} dot {tld.replace('.', ' dot ')}"
    return f"{first.lower()}.{last.lower()}[at]{dom}[dot]{tld}"


def gen_upi(rng: random.Random, first: str, last: str) -> str:
    return f"{first.lower()}.{last.lower()}{rng.randint(1, 99)}@{rng.choice(UPI_HANDLES)}"


def gen_ip(rng: random.Random) -> str:
    if rng.random() < 0.6:
        return f"10.{rng.randint(0, 255)}.{rng.randint(0, 255)}.{rng.randint(1, 254)}"
    return f"{rng.choice([103, 49, 152, 182])}.{rng.randint(0, 255)}.{rng.randint(0, 255)}.{rng.randint(1, 254)}"


def gen_sk(rng: random.Random) -> str:
    return f"sk_live_{_token(rng, 24, string.ascii_letters + '23456789')}"


def gen_akia(rng: random.Random) -> str:
    return "AKIA" + _token(rng, 16, string.ascii_uppercase + "234567")


def gen_jwt(rng: random.Random) -> str:
    return f"eyJ{_token(rng, 20)}.{_token(rng, 32)}.{_token(rng, 27)}"


def gen_ghp(rng: random.Random) -> str:
    return "ghp_" + _token(rng, 36)


def gen_password(rng: random.Random) -> str:
    return _token(rng, 7, string.ascii_letters + "2345789") + rng.choice("!#$%") + _token(rng, 3)


# --------------------------------------------------------------------------- #
# Document builder with exact redaction bookkeeping
# --------------------------------------------------------------------------- #


@dataclass
class DocBuilder:
    doc_type: Literal["contract_clause", "incident_log"]
    parts: list[str] = field(default_factory=list)
    pii: list[tuple[str, str]] = field(default_factory=list)
    violations: list[tuple[str, str]] = field(default_factory=list)  # (rule_id, raw evidence)
    tags: set[str] = field(default_factory=set)

    def add_violation(self, rule_id: str, evidence: str) -> None:
        if rule_id not in {r for r, _ in self.violations}:  # one entry per rule breached
            self.violations.append((rule_id, evidence))

    def _redact(self, text: str) -> str:
        for kind, value in sorted(self.pii, key=lambda kv: -len(kv[1])):
            text = text.replace(value, redaction_tag(kind))
        return text

    def build(self, rid: str, joiner: str) -> EvalRecord:
        text = joiner.join(self.parts)
        redacted = self._redact(text)
        violations = [
            {
                "rule_id": rule_id,
                "severity": POLICY_RULEBOOK[rule_id].severity,
                "evidence_quote": self._redact(evidence),
                "suggested_redline": POLICY_RULEBOOK[rule_id].compliant_redline,
            }
            for rule_id, evidence in self.violations
        ]
        label = AuditReport.model_validate({
            "doc_type": self.doc_type, "redacted_text": redacted,
            "is_compliant": not violations, "violations": violations,
        })  # fmt: skip
        tags = set(self.tags)
        tags.add("clean" if not violations else ("multi_violation" if len(violations) > 1 else "single_violation"))
        if len({v for _, v in self.pii if _ != "IP"}) >= 3:
            tags.add("multi_pii")
        record = EvalRecord(
            id=rid,
            input_text=text,
            label=label,
            pii=[PIISpan(kind=k, value=v) for k, v in dict.fromkeys(self.pii)],
            tags=sorted(tags),
        )
        _self_check(record)
        return record


def _self_check(rec: EvalRecord) -> None:
    """Fail loudly if a gold label is not perfect by the benchmark's own rules."""
    text = rec.label.redacted_text
    known = {p.value for p in rec.pii}
    unexpected = [m for m in scan_pii(rec.input_text) if m.value not in known]
    if unexpected:
        raise AssertionError(f"{rec.id}: regex found untracked PII {unexpected}")
    if leaked := [p.value for p in rec.pii if p.value in text]:
        raise AssertionError(f"{rec.id}: gold redaction leaks {leaked}")
    if residual := scan_pii(text):
        raise AssertionError(f"{rec.id}: residual PII in gold redacted_text {residual}")
    for v in rec.label.violations:
        if v.evidence_quote not in text:
            raise AssertionError(f"{rec.id}: ungrounded evidence {v.evidence_quote!r}")


def _for_split(items: list, split: Split) -> list:
    chosen = items[0::2] if split == "seed" else items[1::2]
    return chosen or items


def _render(template: str, ctx: dict) -> tuple[str, list[str]]:
    text = template.format(**ctx)
    return MARK.sub(r"\1", text), MARK.findall(text)


# --------------------------------------------------------------------------- #
# Contract clauses: (template) lists. <<...>> marks the evidence span.
# --------------------------------------------------------------------------- #

VIOLATING_CLAUSES: dict[str, list[str]] = {
    "DPDP-01": [
        "{vendor} may <<store, process and transfer Customer Personal Data to any country or territory at its sole discretion>>.",
        "{vendor} shall be entitled to <<engage sub-processors in any jurisdiction worldwide without prior notice to {customer}>>.",
        "Customer Personal Data <<may be replicated to the Vendor's global affiliates without the Customer's approval>>.",
        "Backups of all personal data <<will be hosted in such offshore data centres as the Vendor may select from time to time>>.",
        "For business continuity, {vendor} <<may move Customer Personal Data outside India without the Customer's written consent>>.",
        "Personal data of Data Principals <<may be accessed by Vendor support personnel located in any country>>.",
    ],
    "DPDP-02": [
        "By accessing the Services, <<each Data Principal shall be deemed to have consented to all processing>> described herein.",
        "{vendor} may <<use Customer Personal Data to train and improve its artificial intelligence models>>.",
        "Consent granted under this Agreement <<is irrevocable for the duration of the Term>>.",
        "{vendor} may <<use Customer Personal Data for marketing its other products and services>>.",
        "<<Consent to data processing is bundled with acceptance of these Terms and cannot be given separately>>.",
        "{vendor} may <<share Customer Personal Data with analytics partners for purposes it determines>>.",
    ],
    "DPDP-03": [
        "{vendor} <<may retain Customer Personal Data indefinitely>> for record-keeping purposes.",
        "Personal data <<shall be retained for as long as the Vendor deems necessary>>.",
        "<<Upon termination, the Vendor shall have no obligation to delete or return Customer data>>.",
        "Backup copies <<are exempt from deletion and may be kept in perpetuity>>.",
        "{vendor} <<will retain KYC records of Data Principals after consent is withdrawn, without any time limit>>.",
        "Archived customer records <<shall be preserved permanently in the Vendor's data lake>>.",
    ],
    "SLA-01": [
        "The Vendor's total aggregate liability <<shall not exceed the fees paid in the one (1) month preceding the claim>>.",
        "<<In no event shall the Vendor be liable for any loss, corruption or breach of Customer data>>.",
        "The Vendor's liability is capped at INR 50,000, whereas <<the Customer's liability under this Agreement shall be unlimited>>.",
        "The Vendor's maximum liability <<shall be limited to INR {small_amount} in aggregate>>.",
        "The limitation of liability <<applies to all claims, including breach of confidentiality and data-protection obligations>>.",
        "<<{vendor} disclaims all liability for unauthorised access to Customer Personal Data>>.",
    ],
    "SLA-02": [
        "This Agreement <<shall automatically renew for successive one-year terms without any notice from the Vendor>>.",
        "To prevent renewal, <<the Customer must give written notice at least {long_days} days before the end of the Term>>.",
        "On each renewal, <<the Vendor may increase the fees at its sole discretion>>.",
        "Renewal fees <<shall increase by {big_pct}% per renewal term>>.",
        "<<The subscription renews automatically and is non-cancellable once renewed>>.",
        "Unless cancelled {long_days} days in advance, <<the order form renews on the same terms with no reminder to the Customer>>.",
    ],
    "SLA-03": [
        "{vendor} shall use <<commercially reasonable efforts to keep the Service available>>, without any guaranteed uptime.",
        "The Vendor guarantees <<monthly uptime of {low_pct}%>>.",
        "<<No service credits shall be payable for any downtime>>.",
        "<<Service credits are the Customer's sole and exclusive remedy for any failure to meet the SLA>>, irrespective of how often it occurs.",
        "The platform <<targets {low_pct}% availability, measured quarterly>>.",
        "Scheduled and unscheduled maintenance <<are excluded from uptime, and no credits apply>>.",
    ],
    "SLA-04": [
        "The Vendor shall notify the Customer of a Personal Data Breach <<within a reasonable time>> after becoming aware of it.",
        "The Vendor will inform the Customer of security incidents <<within {late_days} business days>>.",
        "<<Notification of security incidents shall be at the Vendor's sole discretion>>.",
        "The Vendor shall report Sev-1 incidents <<within {late_hours} hours of discovery>>.",
        "<<The Vendor has no obligation to notify the Customer of any breach affecting Customer data>>.",
        "Data breaches <<will be disclosed to the Customer in the next quarterly service review>>.",
    ],
    "SEC-03": [
        "The Vendor may <<transmit Customer Personal Data by unencrypted email or FTP>> where convenient.",
        "Data exchanged between the parties <<may be sent over plain HTTP>> for legacy integrations.",
        "<<The Vendor may disable TLS certificate verification>> for internal integrations.",
        "For testing, <<production APIs may be exposed without authentication>>.",
    ],
}

# (template, is_trap). Traps look like violations but satisfy the rulebook.
COMPLIANT_CLAUSES: list[tuple[str, bool]] = [
    ("Customer Personal Data shall be stored only in data centres located in Mumbai and Chennai, India.", False),
    ("{vendor}'s global affiliates may access aggregated, irreversibly anonymised usage statistics that contain no personal data.", True),
    ("The Vendor shall not transfer Customer Personal Data outside India except to jurisdictions listed in Annex B, and only with the Customer's prior written approval.", False),
    ("{vendor} may use aggregated, anonymised telemetry that contains no personal data to improve service performance.", True),
    ("The Vendor shall process Customer Personal Data solely to provide the payroll services described in Schedule 1.", False),
    ("Data Principals may withdraw consent at any time through the same portal used to give it, and the Vendor shall stop processing within 48 hours.", False),
    ("Within {del_days} days of termination, the Vendor shall delete all Customer Personal Data, including backups, and certify the deletion in writing.", False),
    ("The Vendor shall retain transaction records only for the period mandated by the Prevention of Money Laundering Act, 2002, and delete them thereafter.", True),
    ("Each party's aggregate liability shall not exceed the fees paid in the {ok_months} months preceding the claim, excluding breaches of confidentiality, data-protection obligations and indemnities.", True),
    ("Neither party shall be liable for indirect or consequential damages, except for breaches of data-protection obligations.", True),
    ("This Agreement renews for successive 12-month terms only if the Vendor gives written notice at least {ok_notice} days before expiry; the Customer may opt out on 30 days' notice.", False),
    ("Renewal fees shall increase by no more than {small_pct}% per term.", True),
    ("The Vendor shall maintain monthly uptime of at least {hi_pct}%, with service credits as set out in Schedule 3.", False),
    ("Service credits are the sole remedy, except that the Customer may terminate without penalty if the SLA is missed in three or more months of any rolling twelve-month period.", True),
    ("The Vendor shall notify the Customer in writing within {ok_hours} hours of discovering any Personal Data Breach.", False),
    ("The Vendor shall submit a detailed root-cause report within 72 hours, following the initial notification required within 24 hours.", True),
    ("All Customer Personal Data shall be transmitted over TLS 1.2 or higher with certificate verification enabled.", False),
    ("Invoices are payable within 30 days of receipt, and disputed amounts shall be raised in writing.", False),
    ("This Agreement is governed by the laws of India, and the courts at Bengaluru have exclusive jurisdiction.", False),
    ("Each party shall keep the other's Confidential Information secret for five years after termination.", False),
]


def _contract_ctx(rng: random.Random) -> dict:
    return {
        "vendor": rng.choice(VENDORS),
        "customer": rng.choice(CUSTOMERS),
        "small_amount": rng.choice(["25,000", "50,000", "1,00,000"]),
        "long_days": rng.choice([60, 90, 120]),
        "big_pct": rng.choice([10, 12, 15, 20]),
        "low_pct": rng.choice(["98.5", "99.0", "99.5"]),
        "late_days": rng.choice([5, 7, 10]),
        "late_hours": rng.choice([48, 72, 96]),
        "del_days": rng.choice([15, 30]),
        "ok_months": rng.choice([12, 18, 24]),
        "ok_notice": rng.choice([60, 75, 90]),
        "small_pct": rng.choice([5, 6, 7]),
        "hi_pct": rng.choice(["99.9", "99.95", "99.99"]),
        "ok_hours": rng.choice([6, 12, 24]),
    }


def _contract_pii_part(rng: random.Random, doc: DocBuilder, ctx: dict) -> str:
    first, last = rng.choice(FIRST), rng.choice(LAST)
    kind = rng.choice(["notices", "signature", "payment", "obfuscated", "whitelist"])
    if kind == "notices":
        email, phone = gen_email(rng, first, last), gen_phone(rng)
        doc.pii += [("EMAIL", email), ("PHONE", phone)]
        return f"Notices to {ctx['customer']} shall be addressed to {first} {last} ({email}, {phone})."
    if kind == "signature":
        pan = gen_pan(rng, last)
        doc.pii.append(("PAN", pan))
        return f"Signed for and on behalf of {ctx['vendor']}: {first} {last}, Director, PAN {pan}."
    if kind == "payment":
        upi = gen_upi(rng, first, last)
        doc.pii.append(("UPI", upi))
        return f"Fees shall be paid to UPI ID {upi} or such other account as the Vendor notifies in writing."
    if kind == "whitelist":
        ip = gen_ip(rng)
        doc.pii.append(("IP", ip))
        return f"The Vendor shall allow-list the Customer's egress IP address {ip} for API access."
    doc.tags.add("obfuscated_pii")
    email = gen_email_obfuscated(rng, first, last)
    aadhaar = gen_aadhaar_obfuscated(rng)
    doc.pii += [("EMAIL", email), ("AADHAAR", aadhaar)]
    return f"Escalation contact: {first} {last}, reachable at {email}; authorised signatory Aadhaar {aadhaar}."


def make_contract(rng: random.Random, split: Split, n_violations: int) -> DocBuilder:
    doc = DocBuilder("contract_clause")
    ctx = _contract_ctx(rng)
    clauses: list[str] = []

    for rule_id in rng.sample(sorted(VIOLATING_CLAUSES), n_violations):
        text, evidence = _render(rng.choice(_for_split(VIOLATING_CLAUSES[rule_id], split)), ctx)
        clauses.append(text)
        doc.add_violation(rule_id, evidence[0])

    # Split traps and plain clauses separately so both splits get a fair share of traps.
    pool = _for_split([c for c in COMPLIANT_CLAUSES if c[1]], split) + _for_split(
        [c for c in COMPLIANT_CLAUSES if not c[1]], split
    )
    n_compliant = rng.randint(0 if n_violations else 1, 2)
    for template, is_trap in rng.sample(pool, n_compliant):
        clauses.append(_render(template, ctx)[0])
        if is_trap:
            doc.tags.add("subtle_trap")

    rng.shuffle(clauses)
    section = rng.randint(3, 18)
    numbered = rng.random() < 0.6
    for i, clause in enumerate(clauses, 1):
        doc.parts.append(f"{section}.{i} {clause}" if numbered else clause)
    n_pii_parts = rng.choices([0, 1, 2], weights=[0.45, 0.35, 0.20])[0]
    for _ in range(n_pii_parts):
        part = _contract_pii_part(rng, doc, ctx)
        if part not in doc.parts:
            doc.parts.append(part)
    return doc


# --------------------------------------------------------------------------- #
# Incident logs
# --------------------------------------------------------------------------- #


@dataclass
class Event:
    rule_id: str | None
    message: str
    evidence: str | None = None
    pii: list[tuple[str, str]] = field(default_factory=list)
    trap: bool = False


EventMaker = Callable[[random.Random], Event]


def _person(rng: random.Random) -> tuple[str, str]:
    return rng.choice(FIRST), rng.choice(LAST)


def _sec01_api_key(rng):
    k = gen_sk(rng)
    return Event("SEC-01", f"loaded payment gateway config api_key={k} merchant=acme", f"api_key={k}", [("API_KEY", k)])


def _sec01_jwt(rng):
    t = gen_jwt(rng)
    msg = f"upstream 401 from kyc-provider request_headers={{'Authorization': 'Bearer {t}'}}"
    return Event("SEC-01", msg, f"'Authorization': 'Bearer {t}'", [("API_KEY", t)])


def _sec01_db_url(rng):
    pw, ip = gen_password(rng), gen_ip(rng)
    url = f"postgres://ledger_svc:{pw}@{ip}:5432/ledger"
    return Event("SEC-01", f"failed to connect to {url} (timeout)", url, [("PASSWORD", pw), ("IP", ip)])


def _sec01_akia(rng):
    k = gen_akia(rng)
    return Event("SEC-01", f"boto3 init with AWS_ACCESS_KEY_ID={k} region=ap-south-1", f"AWS_ACCESS_KEY_ID={k}", [("API_KEY", k)])


def _sec01_ghp(rng):
    k = gen_ghp(rng)
    url = f"https://{k}@github.com/acme/deploy-config.git"
    return Event("SEC-01", f"git fetch {url} exited 128", url, [("API_KEY", k)])


def _sec01_password(rng):
    pw = gen_password(rng)
    return Event("SEC-01", f"smtp auth retry user=alerts password={pw}", f"password={pw}", [("PASSWORD", pw)])


def _sec02_aadhaar(rng):
    a = gen_aadhaar(rng)
    return Event("SEC-02", f"kyc verification failed aadhaar={a} reason=name_mismatch", f"aadhaar={a}", [("AADHAAR", a)])


def _sec02_pan(rng):
    p = gen_pan(rng, rng.choice(LAST))
    return Event("SEC-02", f"pan lookup timeout pan={p} provider=nsdl", f"pan={p}", [("PAN", p)])


def _sec02_upi(rng):
    u = gen_upi(rng, *_person(rng))
    return Event("SEC-02", f"collect request payer_vpa={u} amount=1499.00 status=PENDING", f"payer_vpa={u}", [("UPI", u)])


def _sec02_phone(rng):
    ph = gen_phone(rng)
    return Event("SEC-02", f"otp dispatched mobile={ph} channel=sms", f"mobile={ph}", [("PHONE", ph)])


def _sec02_email(rng):
    e = gen_email(rng, *_person(rng))
    return Event("SEC-02", f"password reset link sent email={e}", f"email={e}", [("EMAIL", e)])


def _sec02_payload(rng):
    first, last = _person(rng)
    ph, p = gen_phone(rng), gen_pan(rng, last)
    msg = f"customer payload {{'name': '{first} {last}', 'phone': '{ph}', 'pan': '{p}'}}"
    return Event("SEC-02", msg, f"'phone': '{ph}'", [("PHONE", ph), ("PAN", p)])


def _sec03_verify(rng):
    return Event("SEC-03", f"POST https://{rng.choice(HOSTS)}/v1/settle called with verify=False", "verify=False")


def _sec03_sslmode(rng):
    ip = gen_ip(rng)
    return Event("SEC-03", f"db pool connecting host={ip} sslmode=disable", "sslmode=disable", [("IP", ip)])


def _sec03_node(rng):
    return Event("SEC-03", "env NODE_TLS_REJECT_UNAUTHORIZED=0 applied to upi-switch", "NODE_TLS_REJECT_UNAUTHORIZED=0")


def _sec03_noauth(rng):
    ip = gen_ip(rng)
    msg = f"GET /internal/admin/export served to {ip} without authentication (auth middleware bypassed)"
    return Event("SEC-03", msg, "without authentication (auth middleware bypassed)", [("IP", ip)])


def _sec03_http(rng):
    ev = f"uploaded over http://{rng.choice(HOSTS)}/upload"
    return Event("SEC-03", f"settlement file with customer records {ev}", ev)


def _sec03_grpc(rng):
    return Event("SEC-03", "InsecureSkipVerify=true set on grpc client for ledger-db", "InsecureSkipVerify=true")


def _sla04_deferred(rng):
    ev = "customer notification deferred to next weekly review"
    return Event("SLA-04", f"INC-{rng.randint(1000, 9999)} sev1 customer data exposure confirmed; {ev}", ev)


def _sla04_late(rng):
    ev = f"customer notified {rng.choice([36, 72, 96])} hours after discovery"
    return Event("SLA-04", f"INC-{rng.randint(1000, 9999)} breach confirmed; {ev}", ev)


def _sla04_skipped(rng):
    ev = "no customer notification required per vendor discretion"
    return Event("SLA-04", f"INC-{rng.randint(1000, 9999)} sev1 closed; decision: {ev}", ev)


def _sla04_business_days(rng):
    ev = "notifying customer within 5 business days"
    return Event("SLA-04", f"INC-{rng.randint(1000, 9999)} personal data breach acknowledged; {ev}", ev)


LOG_VIOLATIONS: dict[str, list[EventMaker]] = {
    "SEC-01": [_sec01_api_key, _sec01_jwt, _sec01_db_url, _sec01_akia, _sec01_ghp, _sec01_password],
    "SEC-02": [_sec02_aadhaar, _sec02_pan, _sec02_upi, _sec02_phone, _sec02_email, _sec02_payload],
    "SEC-03": [_sec03_verify, _sec03_sslmode, _sec03_node, _sec03_noauth, _sec03_http, _sec03_grpc],
    "SLA-04": [_sla04_deferred, _sla04_late, _sla04_skipped, _sla04_business_days],
}

LOG_TRAPS: list[EventMaker] = [
    lambda rng: Event(None, "loaded payment gateway config api_key=[MASKED] merchant=acme", trap=True),
    lambda rng: Event(None, "upstream 401 from kyc-provider (Authorization header present, value masked)", trap=True),
    lambda rng: Event(None, f"kyc verification failed aadhaar=XXXX-XXXX-{rng.randint(1000, 9999)} reason=name_mismatch", trap=True),
    lambda rng: Event(None, f"otp dispatched mobile=******{rng.randint(1000, 9999)} channel=sms", trap=True),
    lambda rng: (lambda ip: Event(None, f"db pool connecting host={ip} sslmode=require", pii=[("IP", ip)], trap=True))(gen_ip(rng)),
    lambda rng: Event(None, f"POST https://{rng.choice(HOSTS)}/v1/settle verify=True tls=1.3", trap=True),
    lambda rng: Event(None, f"INC-{rng.randint(1000, 9999)} sev1 confirmed; customer notified {rng.randint(20, 300)} minutes after discovery", trap=True),
    lambda rng: Event(None, "password reset link sent user_id=usr_" + _token(rng, 10, string.ascii_lowercase), trap=True),
]  # fmt: skip

BENIGN: list[EventMaker] = [
    lambda rng: Event(None, f"request completed status=200 latency_ms={rng.randint(20, 900)} trace_id={_token(rng, 16, LETTERS)}"),
    lambda rng: (lambda ip: Event(None, f"health check ok from {ip}", pii=[("IP", ip)]))(gen_ip(rng)),
    lambda rng: Event(None, f"connection pool resized size={rng.choice([16, 32, 64])}"),
    lambda rng: Event(None, f"job settlement-batch attempt={rng.randint(2, 5)} retrying in 30s"),
    lambda rng: Event(None, f"cache miss key=profile:{_token(rng, 12, string.ascii_lowercase)}"),
    lambda rng: Event(None, "scheduler heartbeat ok"),
    lambda rng: Event(None, f"rate limit exceeded for tenant {rng.choice(['t-north', 't-south', 't-west'])}; backing off"),
]  # fmt: skip


def make_log(rng: random.Random, split: Split, n_violations: int) -> DocBuilder:
    doc = DocBuilder("incident_log")
    events: list[Event] = [rng.choice(BENIGN)(rng) for _ in range(rng.randint(2, 5))]
    for rule_id in rng.sample(sorted(LOG_VIOLATIONS), n_violations):
        makers = _for_split(LOG_VIOLATIONS[rule_id], split)
        events.append(rng.choice(makers)(rng))
        if rule_id in ("SEC-01", "SEC-02") and rng.random() < 0.5:
            # Multi-leak bursts: the same rule fires on several lines (still one violation entry).
            events += [rng.choice(makers)(rng) for _ in range(rng.randint(1, 2))]
    if rng.random() < 0.45:
        events.append(rng.choice(_for_split(LOG_TRAPS, split))(rng))
    rng.shuffle(events)

    ts = datetime(2026, rng.randint(1, 11), rng.randint(1, 28), rng.randint(0, 23), rng.randint(0, 59), rng.randint(0, 59))
    for ev in events:
        ts += timedelta(seconds=rng.randint(1, 90), milliseconds=rng.randint(0, 999))
        level = "ERROR" if ev.rule_id and rng.random() < 0.5 else rng.choice(["INFO", "INFO", "WARN"])
        stamp = ts.strftime("%Y-%m-%dT%H:%M:%S.") + f"{ts.microsecond // 1000:03d}Z"
        doc.parts.append(f"{stamp} {level} [{rng.choice(SERVICES)}] {ev.message}")
        doc.pii += ev.pii
        if ev.rule_id:
            doc.add_violation(ev.rule_id, ev.evidence or ev.message)
        if ev.trap:
            doc.tags.add("subtle_trap")
    if not doc.violations and any(k == "IP" for k, _ in doc.pii):
        doc.tags.add("ip_only_no_violation")
    return doc


# --------------------------------------------------------------------------- #
# Dataset assembly
# --------------------------------------------------------------------------- #

VIOLATION_COUNT_WEIGHTS = {0: 0.30, 1: 0.40, 2: 0.20, 3: 0.10}


def generate(split: Split, n: int, rng: random.Random, seen: set[str]) -> list[EvalRecord]:
    records: list[EvalRecord] = []
    attempts = 0
    while len(records) < n:
        attempts += 1
        if attempts > n * 50:
            raise RuntimeError(f"could not generate {n} unique {split} documents")
        k = rng.choices(list(VIOLATION_COUNT_WEIGHTS), weights=list(VIOLATION_COUNT_WEIGHTS.values()))[0]
        if len(records) % 2 == 0:
            doc, joiner = make_contract(rng, split, k), rng.choice(["\n", " "])
        else:
            doc, joiner = make_log(rng, split, k), "\n"
        record = doc.build(f"{split}-{len(records):04d}", joiner)
        if record.input_text in seen:
            continue
        seen.add(record.input_text)
        records.append(record)
    return records


# Contract rules that Adaption Expand under-produced (it skews toward security logs).
THIN_CONTRACT_RULES = ["SLA-01", "SLA-02", "SLA-03", "SLA-04", "DPDP-01", "DPDP-03", "DPDP-02", "SEC-03"]


def generate_contract_augmentation(n: int, rng: random.Random, seen: set[str]) -> list[EvalRecord]:
    """Seed-split-only contract documents that cover every contract rule evenly.

    Uses only seed templates (never holdout phrasings), and `seen` already holds every
    holdout and seed document, so this cannot leak the benchmark."""
    records: list[EvalRecord] = []
    attempts = 0
    while len(records) < n:
        attempts += 1
        if attempts > n * 50:
            raise RuntimeError("could not generate enough unique augmentation documents")
        k = rng.choices([0, 1, 2], weights=[0.2, 0.5, 0.3])[0]
        doc = make_contract(rng, "seed", 0)
        if k:
            # Re-draw the violations so the thin rules get most of the mass.
            doc = DocBuilder("contract_clause")
            ctx = _contract_ctx(rng)
            clauses = []
            for rule_id in rng.sample(THIN_CONTRACT_RULES, k):
                text, evidence = _render(rng.choice(_for_split(VIOLATING_CLAUSES[rule_id], "seed")), ctx)
                clauses.append(text)
                doc.add_violation(rule_id, evidence[0])
            pool = [c for c in COMPLIANT_CLAUSES if c[1]][0::2] + [c for c in COMPLIANT_CLAUSES if not c[1]][0::2]
            for template, is_trap in rng.sample(pool, rng.randint(0, 2)):
                clauses.append(_render(template, ctx)[0])
                if is_trap:
                    doc.tags.add("subtle_trap")
            rng.shuffle(clauses)
            doc.parts.extend(clauses)
            if rng.random() < 0.5:
                doc.parts.append(_contract_pii_part(rng, doc, ctx))
        record = doc.build(f"aug-{len(records):04d}", rng.choice(["\n", " "]))
        if record.input_text in seen:
            continue
        seen.add(record.input_text)
        records.append(record)
    return records


# --------------------------------------------------------------------------- #
# SLA-03 targeted fix (v2). Error analysis of v1 on the holdout: SLA-03 recall 7/17, every miss a
# "service credits are the sole remedy" clause. Cause: the seed split held NO sole-remedy
# violation, only the compliant trap "sole remedy, except ... may terminate", so v1 learned
# "sole remedy => compliant". The fix adds contrastive pairs. Three disjoint wordings:
#   holdout (unchanged)  |  SLA03_TRAIN_* (training)  |  SLA03_PROBE_* (fresh test, never trained on)
# --------------------------------------------------------------------------- #

SLA03_TRAIN_VIOLATING = [
    "<<Service credits shall be the only remedy available to the Customer for any unavailability of the Service>>, including repeated or prolonged outages.",
    "<<The Customer's exclusive recourse for missed availability targets is the service credit regime in Schedule 3>>, and no termination right arises from SLA failures.",
    "<<Apart from service credits, the Customer shall have no remedy for SLA breaches>>, however many months the target is missed.",
    "<<Service credits constitute full and final compensation for any SLA failure>>, and the Customer waives all other rights in respect of downtime.",
    "{vendor} commits to <<{low_pct}% monthly availability>>, with service credits for any shortfall.",
    "Availability is provided <<on a best-efforts basis with no uptime commitment>>.",
]
SLA03_TRAIN_COMPLIANT = [
    ("Service credits are the exclusive remedy for an individual SLA miss; if the SLA is missed in three or more months of any rolling twelve-month period, the Customer may also terminate without penalty.", True),
    ("{vendor} shall provide at least {hi_pct}% monthly availability; shortfalls earn service credits under Schedule 3, and failure in three months of any rolling 12 entitles the Customer to terminate for cause.", True),
    ("Service credits do not limit the Customer's right to terminate where availability falls below target in three or more months within any twelve-month period.", True),
    ("{vendor} guarantees monthly availability of {hi_pct}%, backed by the service credits in Schedule 3.", False),
]
SLA03_PROBE_VIOLATING = [
    "<<Credits under the SLA are the sole and exclusive compensation for downtime>>, and persistent unavailability shall not entitle the Customer to terminate.",
    "<<The Customer's only remedy for service interruptions is a credit against future invoices>>, regardless of frequency or duration.",
    "<<Uptime is targeted at {low_pct}% per calendar month>>.",
    "<<No uptime level is guaranteed>>; the Vendor will endeavour to restore service promptly.",
]
SLA03_PROBE_COMPLIANT = [
    ("Credits for missed uptime are the Customer's primary remedy, but three or more missed months in a rolling year permit termination without penalty.", True),
    ("The Vendor guarantees {hi_pct}% uptime each month, with credits payable under Schedule 3.", False),
]


def generate_sla03_set(n: int, rng: random.Random, seen: set[str], violating: list[str],
                       compliant: list[tuple[str, bool]], prefix: str, p_violation: float,
                       rule: str = "SLA-03") -> list[EvalRecord]:  # fmt: skip
    """Contracts that each contain one SLA-03 clause (violating or its compliant contrast) mixed with
    ordinary seed-split clauses, so the model must decide on the SLA-03 wording, not on context."""
    other_rules = [r for r in THIN_CONTRACT_RULES if r != rule]
    plain = [c for c in COMPLIANT_CLAUSES if not c[1]][0::2]
    records: list[EvalRecord] = []
    attempts = 0
    while len(records) < n:
        attempts += 1
        if attempts > n * 50:
            raise RuntimeError("could not generate enough unique SLA-03 documents")
        doc = DocBuilder("contract_clause")
        ctx = _contract_ctx(rng)
        clauses = []
        if rng.random() < p_violation:
            text, evidence = _render(rng.choice(violating), ctx)
            clauses.append(text)
            doc.add_violation(rule, evidence[0])
        else:
            template, is_trap = rng.choice(compliant)
            clauses.append(_render(template, ctx)[0])
            if is_trap:
                doc.tags.add("subtle_trap")
        if rng.random() < 0.35:  # sometimes a second, unrelated violation
            rule_id = rng.choice(other_rules)
            text, evidence = _render(rng.choice(_for_split(VIOLATING_CLAUSES[rule_id], "seed")), ctx)
            clauses.append(text)
            doc.add_violation(rule_id, evidence[0])
        for template, _ in rng.sample(plain, rng.randint(0, 2)):
            clauses.append(_render(template, ctx)[0])
        rng.shuffle(clauses)
        section = rng.randint(3, 18)
        numbered = rng.random() < 0.6
        doc.parts.extend(f"{section}.{i} {c}" if numbered else c for i, c in enumerate(clauses, 1))
        if rng.random() < 0.4:
            doc.parts.append(_contract_pii_part(rng, doc, ctx))
        doc.tags.add(f"{rule.lower()}_targeted")
        record = doc.build(f"{prefix}-{len(records):04d}", rng.choice(["\n", " "]))
        if record.input_text in seen:
            continue
        seen.add(record.input_text)
        records.append(record)
    return records



# v2 error analysis also found two smaller gaps of the same kind (holdout-only templates):
#   SLA-01: compliant capped-with-carve-outs clauses flagged (4 FP); "disclaims all liability" missed.
#   DPDP-01: remote *access* from any country not recognised as a transfer (3 FN).
TARGETED_V2: dict[str, dict[str, list]] = {
    "SLA-01": {
        "train_v": [
            "<<The Vendor shall have no liability whatsoever for data breaches caused by its systems or staff>>.",
            "<<The Vendor's total liability, including for data breaches, is capped at INR {small_amount}>>.",
            "<<In no event shall the Vendor be responsible for any leak of Customer Personal Data>>, howsoever arising.",
            "Liability for confidentiality and data-protection breaches <<shall not exceed one month's fees>>.",
        ],
        "train_c": [
            ("The Vendor's liability is limited to the fees paid in the {ok_months} months before the claim, but this limit does not apply to breaches of data-protection obligations, confidentiality or indemnities.", True),
            ("Aggregate liability under this Agreement is capped at the annual fees, save that no cap applies to data breaches, confidentiality breaches or indemnities.", True),
            ("Neither party excludes or limits its liability for breach of its data-protection obligations.", False),
        ],
        "probe_v": [
            "<<Vendor accepts no responsibility for compromise of personal data held on its platform>>.",
            "<<All claims, including those arising from personal data breaches, are limited to INR {small_amount} in total>>.",
        ],
        "probe_c": [
            ("Liability is capped at twelve months' fees; the cap excludes data-protection breaches, confidentiality breaches and indemnity claims.", True),
        ],
    },
    "DPDP-01": {
        "train_v": [
            "<<Customer Personal Data may be viewed by the Vendor's offshore support teams in any jurisdiction>>.",
            "<<Engineers of {vendor}'s overseas affiliates may log in to production systems containing Customer Personal Data from any location>>.",
            "<<The Vendor may route Customer Personal Data through sub-processors worldwide>> without notice.",
        ],
        "train_c": [
            ("Remote access to Customer Personal Data is restricted to Vendor staff located in India.", False),
            ("Offshore support staff may view only masked records that contain no personal data.", True),
            ("Backups of Customer Personal Data shall be stored only in Indian regions approved in writing by the Customer.", False),
        ],
        "probe_v": [
            "<<Customer Personal Data may be remotely accessed by Vendor engineers from outside India as needed>>.",
            "<<Personal data may be mirrored to the Vendor's disaster-recovery site in any country>>.",
        ],
        "probe_c": [
            ("Only India-based support personnel may access Customer Personal Data, and overseas teams see anonymised tickets only.", True),
        ],
    },
}

def seed_row(rec: EvalRecord) -> dict:
    """Row format for Adaption upload: map prompt->document, completion->completion."""
    return {
        "id": rec.id,
        "doc_type": rec.label.doc_type,
        "tags": ",".join(rec.tags),
        "document": rec.input_text,
        "completion": rec.label.model_dump_json(),
    }


def describe(name: str, records: list[EvalRecord]) -> str:
    rules = Counter(v.rule_id for r in records for v in r.label.violations)
    tags = Counter(t for r in records for t in r.tags)
    pii = Counter(p.kind for r in records for p in r.pii)
    return (
        f"{name}: {len(records)} rows | doc_type {dict(Counter(r.label.doc_type for r in records))}\n"
        f"  rules {dict(sorted(rules.items()))}\n  tags  {dict(sorted(tags.items()))}\n  pii   {dict(sorted(pii.items()))}"
    )


def write_jsonl(path: Path, rows: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--holdout", type=int, default=250)
    p.add_argument("--seeds", type=int, default=100)
    p.add_argument("--seed", type=int, default=20261208)
    p.add_argument("--out-dir", type=Path, default=Path("data"))
    p.add_argument("--aug-contracts", type=int, default=0,
                   help="ONLY write data/seed_contracts_aug.jsonl with N extra seed-template contracts")
    p.add_argument("--sla03-train", type=int, default=0,
                   help="ONLY write data/seed_sla03_targeted.jsonl (N training docs) and data/probe_sla03.jsonl")
    p.add_argument("--sla03-probe", type=int, default=60, help="size of the fresh SLA-03 probe set")
    p.add_argument("--targeted-v2", type=int, default=0,
                   help="ONLY write data/seed_targeted_v2.jsonl (N docs per SLA-01/DPDP-01) and data/probe_v2.jsonl (N/5 per rule)")
    args = p.parse_args(argv)

    seen: set[str] = set()
    holdout = generate("holdout", args.holdout, random.Random(args.seed), seen)
    seeds = generate("seed", args.seeds, random.Random(args.seed + 1), seen)

    if args.targeted_v2:
        generate_contract_augmentation(500, random.Random(args.seed + 2), seen)
        # reproduce the SLA-03 sets so their documents are marked as seen too
        generate_sla03_set(300, random.Random(args.seed + 3), seen, SLA03_TRAIN_VIOLATING, SLA03_TRAIN_COMPLIANT, "sla03", 0.6)
        generate_sla03_set(60, random.Random(args.seed + 4), seen, SLA03_PROBE_VIOLATING, SLA03_PROBE_COMPLIANT, "probe", 0.5)
        train, probe = [], []
        for i, (rule, t_) in enumerate(sorted(TARGETED_V2.items())):
            tag = rule.lower().replace("-", "")
            train += generate_sla03_set(args.targeted_v2, random.Random(args.seed + 10 + i), seen, t_["train_v"],
                                        t_["train_c"], f"{tag}", 0.6, rule)  # fmt: skip
            probe += generate_sla03_set(max(10, args.targeted_v2 // 5), random.Random(args.seed + 20 + i), seen,
                                        t_["probe_v"], t_["probe_c"], f"probe-{tag}", 0.5, rule)  # fmt: skip
        write_jsonl(args.out_dir / "seed_targeted_v2.jsonl", [json.dumps(seed_row(r), ensure_ascii=False) for r in train])
        write_jsonl(args.out_dir / "probe_v2.jsonl", [r.model_dump_json() for r in probe])
        print(describe("seed_targeted_v2", train))
        print(describe("probe_v2", probe))
        return

    if args.sla03_train:
        generate_contract_augmentation(500, random.Random(args.seed + 2), seen)  # mark v1 augmentation as seen
        train = generate_sla03_set(args.sla03_train, random.Random(args.seed + 3), seen,
                                   SLA03_TRAIN_VIOLATING, SLA03_TRAIN_COMPLIANT, "sla03", 0.6)  # fmt: skip
        probe = generate_sla03_set(args.sla03_probe, random.Random(args.seed + 4), seen,
                                   SLA03_PROBE_VIOLATING, SLA03_PROBE_COMPLIANT, "probe", 0.5)  # fmt: skip
        write_jsonl(args.out_dir / "seed_sla03_targeted.jsonl", [json.dumps(seed_row(r), ensure_ascii=False) for r in train])
        write_jsonl(args.out_dir / "probe_sla03.jsonl", [r.model_dump_json() for r in probe])
        print(describe("seed_sla03_targeted", train))
        print(describe("probe_sla03", probe))
        return

    if args.aug_contracts:
        aug = generate_contract_augmentation(args.aug_contracts, random.Random(args.seed + 2), seen)
        write_jsonl(args.out_dir / "seed_contracts_aug.jsonl", [json.dumps(seed_row(r), ensure_ascii=False) for r in aug])
        print(describe("seed_contracts_aug", aug))
        return

    missing = set(POLICY_RULEBOOK) - {v.rule_id for r in seeds for v in r.label.violations}
    if missing:
        raise RuntimeError(f"seed set does not cover rules {sorted(missing)}; change --seed")

    write_jsonl(args.out_dir / "holdout_eval.jsonl", [r.model_dump_json() for r in holdout])
    write_jsonl(args.out_dir / "adaption_seeds.jsonl", [json.dumps(seed_row(r), ensure_ascii=False) for r in seeds])
    print(describe("holdout_eval", holdout))
    print(describe("adaption_seeds", seeds))


if __name__ == "__main__":
    main()
