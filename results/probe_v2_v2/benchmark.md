## AuditGuard-Adapt benchmark — `data\probe_v2.jsonl` (prompt v1, temperature 0.0)

| Model | N | JSON Schema Validity | Violation F1 | PII Redaction Recall | Evidence Grounding | Zero-Leak Rows | Exact Rule-Set Match | Verdict Acc. | Sec/doc |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `file:ollama_qwen35-4b-base.jsonl` | 60 | 100.0% | 55.4% | 88.9% | 97.4% | 96.7% | 33.3% | 83.3% | 0.00 |
| `file:ollama_auditguard-adapt.jsonl` | 60 | 100.0% | 88.3% | 100.0% | 100.0% | 100.0% | 88.3% | 100.0% | 0.00 |
| `ollama:auditguard-adapt-v2` | 60 | 100.0% | 99.1% | 100.0% | 100.0% | 100.0% | 98.3% | 100.0% | 7.59 |
| Δ `file:ollama_auditguard-adapt.jsonl` vs `file:ollama_qwen35-4b-base.jsonl` | | +0.0 pp | +32.9 pp | +11.1 pp | +2.6 pp | +3.3 pp | +55.0 pp | +16.7 pp | |
| Δ `ollama:auditguard-adapt-v2` vs `file:ollama_qwen35-4b-base.jsonl` | | +0.0 pp | +43.7 pp | +11.1 pp | +2.6 pp | +3.3 pp | +65.0 pp | +16.7 pp | |

### Per-rule F1

| Rule | `file:ollama_qwen35-4b-base.jsonl` | `file:ollama_auditguard-adapt.jsonl` | `ollama:auditguard-adapt-v2` |
|---|---:|---:|---:|
| DPDP-01 Cross-border transfer of personal data | 79.1% | 97.1% | 97.1% |
| DPDP-02 Purpose-specific, withdrawable consent | 40.0% | 100.0% | 100.0% |
| DPDP-03 Time-bound retention and erasure | 37.5% | 100.0% | 100.0% |
| SLA-01 Liability cap and carve-outs | 59.1% | 82.4% | 100.0% |
| SLA-02 Auto-renewal notice and opt-out | 66.7% | 100.0% | 100.0% |
| SLA-03 Uptime commitment and service credits | 31.6% | 100.0% | 100.0% |
| SLA-04 Breach and Sev-1 incident notification | 28.6% | 50.0% | 100.0% |
| SEC-01 Credentials written to logs | n/a | n/a | n/a |
| SEC-02 Unmasked personal identifiers in logs | 0.0% | n/a | n/a |
| SEC-03 Insecure transport or authentication bypass | 54.5% | 100.0% | 100.0% |

### Top failure clusters

- `file:ollama_qwen35-4b-base.jsonl`: `spurious_rule:SLA-03` ×13, `spurious_rule:SLA-01` ×11, `spurious_rule:DPDP-03` ×10, `verdict_mismatch` ×10, `spurious_rule:DPDP-02` ×9, `spurious_rule:DPDP-01` ×8, `missed_rule:SLA-01` ×7, `spurious_rule:SEC-03` ×5
- `file:ollama_auditguard-adapt.jsonl`: `missed_rule:SLA-01` ×6, `spurious_rule:SLA-04` ×6, `missed_rule:DPDP-01` ×1
- `ollama:auditguard-adapt-v2`: `missed_rule:DPDP-01` ×1
