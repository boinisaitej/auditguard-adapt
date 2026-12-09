## AuditGuard-Adapt benchmark — `data\holdout_eval.jsonl` (prompt v1, temperature 0.0)

| Model | N | JSON Schema Validity | Violation F1 | PII Redaction Recall | Evidence Grounding | Zero-Leak Rows | Exact Rule-Set Match | Verdict Acc. | Sec/doc |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `regex-baseline` | 250 | 100.0% | 0.0% | 87.5% | n/a | 93.6% | 31.6% | 31.6% | 0.00 |
| `ollama:qwen35-4b-base` | 250 | 97.2% | 69.4% | 55.1% | 83.0% | 71.6% | 51.6% | 82.4% | 137.78 |
| Δ `ollama:qwen35-4b-base` vs `regex-baseline` | | -2.8 pp | +69.4 pp | -32.4 pp | n/a | -22.0 pp | +20.0 pp | +50.8 pp | |

### Per-rule F1

| Rule | `regex-baseline` | `ollama:qwen35-4b-base` |
|---|---:|---:|
| DPDP-01 Cross-border transfer of personal data | 0.0% | 61.9% |
| DPDP-02 Purpose-specific, withdrawable consent | 0.0% | 52.8% |
| DPDP-03 Time-bound retention and erasure | 0.0% | 76.2% |
| SLA-01 Liability cap and carve-outs | 0.0% | 63.4% |
| SLA-02 Auto-renewal notice and opt-out | 0.0% | 60.7% |
| SLA-03 Uptime commitment and service credits | 0.0% | 70.8% |
| SLA-04 Breach and Sev-1 incident notification | 0.0% | 73.9% |
| SEC-01 Credentials written to logs | 0.0% | 83.9% |
| SEC-02 Unmasked personal identifiers in logs | 0.0% | 66.7% |
| SEC-03 Insecure transport or authentication bypass | 0.0% | 73.3% |

### Top failure clusters

- `regex-baseline`: `verdict_mismatch` ×171, `missed_rule:SEC-03` ×51, `missed_rule:SLA-04` ×47, `missed_rule:SEC-02` ×30, `missed_rule:SEC-01` ×27, `missed_rule:SLA-02` ×17, `missed_rule:DPDP-03` ×17, `missed_rule:SLA-03` ×17
- `ollama:qwen35-4b-base`: `ungrounded_evidence` ×47, `verdict_mismatch` ×37, `spurious_rule:DPDP-02` ×25, `spurious_rule:SLA-04` ×23, `pii_leak:API_KEY` ×23, `spurious_rule:SLA-02` ×22, `spurious_rule:SEC-02` ×20, `pii_leak:PAN` ×18
