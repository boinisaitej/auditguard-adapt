## AuditGuard-Adapt benchmark — `data\holdout_eval.jsonl` (prompt v1, temperature 0.0)

| Model | N | JSON Schema Validity | Violation F1 | PII Redaction Recall | Evidence Grounding | Zero-Leak Rows | Exact Rule-Set Match | Verdict Acc. | Sec/doc |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `file:file_ollama_qwen35-4b-base.jsonl.jsonl` | 250 | 97.2% | 69.4% | 55.1% | 83.0% | 71.6% | 51.6% | 82.4% | 0.00 |
| `file:ollama_auditguard-adapt.jsonl` | 250 | 100.0% | 91.0% | 99.1% | 100.0% | 99.2% | 84.8% | 93.2% | 0.00 |
| `ollama:auditguard-adapt-v2` | 250 | 99.2% | 95.5% | 98.4% | 100.0% | 98.4% | 92.4% | 97.2% | 10.92 |
| Δ `file:ollama_auditguard-adapt.jsonl` vs `file:file_ollama_qwen35-4b-base.jsonl.jsonl` | | +2.8 pp | +21.6 pp | +43.9 pp | +17.0 pp | +27.6 pp | +33.2 pp | +10.8 pp | |
| Δ `ollama:auditguard-adapt-v2` vs `file:file_ollama_qwen35-4b-base.jsonl.jsonl` | | +2.0 pp | +26.0 pp | +43.3 pp | +17.0 pp | +26.8 pp | +40.8 pp | +14.8 pp | |

### Per-rule F1

| Rule | `file:file_ollama_qwen35-4b-base.jsonl.jsonl` | `file:ollama_auditguard-adapt.jsonl` | `ollama:auditguard-adapt-v2` |
|---|---:|---:|---:|
| DPDP-01 Cross-border transfer of personal data | 61.9% | 88.0% | 100.0% |
| DPDP-02 Purpose-specific, withdrawable consent | 52.8% | 100.0% | 96.3% |
| DPDP-03 Time-bound retention and erasure | 76.2% | 94.1% | 100.0% |
| SLA-01 Liability cap and carve-outs | 63.4% | 78.6% | 100.0% |
| SLA-02 Auto-renewal notice and opt-out | 60.7% | 90.9% | 90.3% |
| SLA-03 Uptime commitment and service credits | 70.8% | 58.3% | 91.4% |
| SLA-04 Breach and Sev-1 incident notification | 73.9% | 90.3% | 92.0% |
| SEC-01 Credentials written to logs | 83.9% | 100.0% | 96.2% |
| SEC-02 Unmasked personal identifiers in logs | 66.7% | 90.0% | 95.1% |
| SEC-03 Insecure transport or authentication bypass | 73.3% | 96.0% | 97.1% |

### Top failure clusters

- `file:file_ollama_qwen35-4b-base.jsonl.jsonl`: `ungrounded_evidence` ×47, `verdict_mismatch` ×37, `spurious_rule:DPDP-02` ×25, `spurious_rule:SLA-04` ×23, `pii_leak:API_KEY` ×23, `spurious_rule:SLA-02` ×22, `spurious_rule:SEC-02` ×20, `pii_leak:PAN` ×18
- `file:ollama_auditguard-adapt.jsonl`: `verdict_mismatch` ×17, `missed_rule:SLA-03` ×10, `missed_rule:SLA-04` ×5, `spurious_rule:SLA-04` ×4, `spurious_rule:SLA-01` ×4, `spurious_rule:SEC-02` ×3, `missed_rule:DPDP-01` ×3, `missed_rule:SEC-03` ×3
- `ollama:auditguard-adapt-v2`: `missed_rule:SLA-04` ×7, `verdict_mismatch` ×5, `missed_rule:SLA-02` ×3, `invalid_json` ×2, `spurious_rule:SEC-02` ×2, `spurious_rule:SLA-03` ×2, `spurious_rule:SEC-03` ×2, `pii_leak:PHONE` ×1
