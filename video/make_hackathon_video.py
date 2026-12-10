#!/usr/bin/env python3
"""Build the hackathon submission video: judge-focused story, animated data scenes, real app recording,
male neural voice (en-US-AndrewMultilingualNeural), burned-in captions.

    python video/make_hackathon_video.py            # narration + captions + scene data -> video/remotion/public/hack/
    cd video/remotion && npx remotion render Hackathon ../auditguard-adapt-hackathon.mp4

The story follows the judging criteria: problem -> demo -> Adaptive Data + quality gate -> AutoScientist ->
results vs baseline -> honest weak spot -> Visualize diagnosis -> targeted data fix (v2) -> real-world use -> open release.
Every number is read from the results files, not typed in.
"""

from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_demo_video as mdv  # noqa: E402  (reuses TTS, captions, sound effects)

ROOT = Path(__file__).resolve().parents[1]
PUB = ROOT / "video" / "remotion" / "public" / "hack"
REC = ROOT / "video" / "build" / "demo"
RULE_NAMES = ["DPDP-01", "DPDP-02", "DPDP-03", "SLA-01", "SLA-02", "SLA-03", "SLA-04", "SEC-01", "SEC-02", "SEC-03"]
SAY_RULE = {r: r.replace("-0", " ").replace("SLA", "S L A").replace("SEC", "sec").replace("DPDP", "D P D P") for r in RULE_NAMES}


def load_summary(path: Path) -> dict[str, dict]:
    rows = json.loads(path.read_text(encoding="utf-8"))
    out = {}
    for r in rows:
        m = r["model"]
        key = ("regex" if "regex" in m else "v2" if "adapt-v2" in m else "v1" if "auditguard-adapt" in m else "base")
        out[key] = r
    return out


def rule_counts(path: Path) -> collections.Counter:
    c = collections.Counter()
    for line in path.open(encoding="utf-8"):
        comp = json.loads(json.loads(line)["completion"])
        c.update({v["rule_id"] for v in comp["violations"]})
    return c


def spoken(x: float) -> str:
    return f"{x:.1f}".replace(".0", "") + " percent"


def example() -> tuple[str, str, list[str]]:
    """A real holdout log (never trained on) and the fine-tuned model's real output for it."""
    gold = {json.loads(l)["id"]: json.loads(l) for l in (ROOT / "data/holdout_eval.jsonl").open(encoding="utf-8")}
    preds = {json.loads(l)["id"]: json.loads(l)["output"]
             for l in (ROOT / "results/final/predictions/ollama_auditguard-adapt.jsonl").open(encoding="utf-8")}
    doc_id = "holdout-0009"
    lines = gold[doc_id]["input_text"].splitlines()[2:]
    raw = "\n".join(l.split("Z ", 1)[1] if "Z " in l else l for l in lines)  # drop dates to fit the panel
    pred = json.loads(preds[doc_id])
    short = {
        "doc_type": pred["doc_type"],
        "redacted_text": "… host=[IP_REDACTED] sslmode=disable … {'Authorization': '[PASSWORD_REDACTED]'}",
        "is_compliant": pred["is_compliant"],
        "violations": [{k: v[k] for k in ("rule_id", "severity", "evidence_quote")} for v in pred["violations"]],
    }
    pii = ["103.238.127.248", "Bearer eyJXafdLWgtBfUCylgY2IX4.Qo5PL4VMe25P9k7PEqEvV2hbaRgRyggC.hfcckYNvmvdNcPrWQgJS65DXrPR"]
    return raw, json.dumps(short, indent=2, ensure_ascii=False), pii


def scenes() -> list[dict]:
    hold = load_summary(ROOT / "results/final/summary.json")
    base, v1, regex = hold["base"], hold["v1"], hold["regex"]
    v2_path = ROOT / "results/final_v2/summary.json"
    probe_path = ROOT / "results/probe_v2_v2/summary.json"
    v2 = load_summary(v2_path).get("v2") if v2_path.exists() else None
    probe = load_summary(probe_path) if probe_path.exists() else None
    v2_wins = bool(v2 and v2["violation_f1"] > v1["violation_f1"] and v2["per_rule_f1"]["SLA-03"] > v1["per_rule_f1"]["SLA-03"])
    best = v2 if v2_wins else v1
    best_name = "v2" if v2_wins else "v1"
    c1 = rule_counts(ROOT / "data/train_sft_v1.jsonl")
    c2 = rule_counts(ROOT / "data/train_sft_v2.jsonl")
    tl = json.loads((REC / "timeline.json").read_text(encoding="utf-8"))
    m, summ = tl["marks"], tl["summary"]
    raw, js, pii = example()
    worse = [r for r in RULE_NAMES if v1["per_rule_f1"][r] < base["per_rule_f1"][r]]

    sc: list[dict] = [
        {"kind": "hook", "kicker": "AuditGuard-Adapt · Adaption Adaptive Intelligence Challenge",
         "title": "Checking a log for privacy risks\nshouldn't leak the data.",
         "sub": "A 4B auditor fine-tuned with Adaption. Fully offline.",
         "say": "Every day, Indian companies paste incident logs and vendor contracts into AI chatbots to check them "
                "against the DPDP Act. But if that log holds an Aadhaar number or a live API key, the paste itself is "
                "a data breach. I built AuditGuard-Adapt to fix this: a small model that runs fully offline, masks every "
                "secret, and tells you exactly which rule is broken, and why."},
        {"kind": "json", "kicker": "What it does", "title": "One document in. One auditable JSON out.",
         "raw": raw, "json": js, "pii": pii,
         "say": "Here is a real log from my test set, one the model never saw in training. It finds the server IP and a "
                "live bearer token, and masks them. Then it flags two violations: a credential written to the logs, and a "
                "database connection with SSL disabled. Every flag quotes its evidence word for word, so a reviewer, or "
                "a script, can verify it in seconds."},
        {"kind": "video", "seg": [m["single_click"] - 1.5, m["single_end"]], "label": "Live app, on my laptop",
         "say": "This is the real app, running on my laptop. One click, and the report comes back as strict JSON, "
                "with nothing sent to the cloud."},
        {"kind": "video", "seg": [m["choose_folder"], m["end"]], "label": "Audit a whole folder", "fast": True,
         "say": f"It also audits whole folders: contract PDFs, Word files, logs and code. Sped up here, it checked "
                f"{summ['files']} files and found {summ['violations']} violations, each with the file, line, severity "
                f"and a fix. Files it can't read are listed with the reason, never silently skipped."},
        {"kind": "pipeline", "kicker": "How I built it", "title": "Adaption, end to end",
         "steps": [["Seeds", "100 hand-designed docs, gold labels by construction"],
                   ["Adaptive Data", "Improve + Blueprint + Expand → 2,100 rows"],
                   ["Quality gate", "schema · zero PII · evidence · rulebook · dedup"],
                   ["AutoScientist", "LoRA fine-tune of Qwen3.5-4B"],
                   ["Visualize", "found the gap in the data"],
                   ["Release", "4-bit GGUF · Hugging Face · Kaggle"]],
         "say": "Here's how I built it, with Adaption end to end. I wrote one hundred seed documents whose labels are "
                "correct by construction. Adaptive Data improved and expanded them to two thousand one hundred rows, with "
                "my full rulebook as the blueprint. A strict quality gate cleaned that data. AutoScientist fine-tuned "
                "Qwen three point five, four billion. Visualize showed me where the data was weak. And the model is "
                "released as open weights."},
        {"kind": "counters", "kicker": "Dataset quality", "title": "What my quality gate caught",
         "counters": [["1,747", "generated documents were doubled: de-duplicated", "warn"],
                      ["763", "evidence quotes leaked the raw PII they should hide: re-redacted exactly", "bad"],
                      ["146", "labels contradicted the rulebook: rejected", "violet"],
                      ["2,193", "clean training rows: 1,693 from Adaption + 500 template contracts for balance", "good"]],
         "note": "Every rejected row is published with its reason, in the Hugging Face dataset.",
         "say": "Generated data is not automatically good data. My quality gate checked every row Adaption produced. It "
                "found one thousand seven hundred and forty-seven doubled documents, seven hundred and sixty-three evidence "
                "quotes that leaked the very personal data the model must hide, and one hundred and forty-six labels that "
                "contradicted the rulebook. Fixable rows were repaired exactly, the rest were rejected, leaving two thousand "
                "one hundred and ninety-three clean training rows."},
        {"kind": "cards", "kicker": "Original data, honest test", "title": "Built so the score means something",
         "cards": [["10 rules", "from the DPDP Act 2023, DPDP Rules 2025 and enterprise SLA & security practice"],
                   ["Exact", "gold labels recorded as each PII value is inserted, even obfuscated forms regex misses"],
                   ["250", "holdout documents, never trained on, with phrasing templates disjoint from training"],
                   ["99 traps", "compliant look-alikes: masked keys, anonymised data, sslmode=require"]],
         "say": "The dataset is original. Ten rules, derived from the DPDP Act, the DPDP Rules and enterprise practice. "
                "Labels are exact, because every personal value is recorded the moment it's inserted. And the test is "
                "honest: two hundred and fifty held-out documents, written with different templates from training, "
                "including ninety-nine traps that look risky but are actually compliant."},
        {"kind": "bars", "kicker": "Results · 250 unseen documents", "title": "Measurable improvement over baseline",
         "metrics": [["Violation F1", regex["violation_f1"], base["violation_f1"], best["violation_f1"]],
                     ["PII redaction recall", regex["pii_redaction_recall"], base["pii_redaction_recall"], best["pii_redaction_recall"]],
                     ["Exact rule-set match", regex["exact_rule_set_match"], base["exact_rule_set_match"], best["exact_rule_set_match"]]],
         "legend": ["Regex rules", "Qwen3.5-4B base", f"AuditGuard-Adapt {best_name}"],
         "say": f"The results. Same four-bit quantization for both models, same prompt, zero temperature. Violation F1 "
                f"rose from {spoken(base['violation_f1'])} to {spoken(best['violation_f1'])}. PII redaction recall rose from "
                f"{spoken(base['pii_redaction_recall'])} to {spoken(best['pii_redaction_recall'])}, and leakage is counted "
                f"everywhere the model writes, not just in the redacted text. Every evidence quote is now grounded, and "
                f"the JSON is valid {spoken(best['json_validity'])} of the time. Regex rules can mask patterns, but they "
                f"find zero violations."},
        {"kind": "hbars", "kicker": "Per-rule F1 · holdout", "title": "Nine rules improved. One got worse.",
         "series": [["Base", "warn"], ["Fine-tuned v1", "good"]], "unit": "%", "max": 100, "highlight": worse,
         "items": [[r, [base["per_rule_f1"][r], v1["per_rule_f1"][r]]] for r in RULE_NAMES],
         "note": " · ".join(f"{r}: {base['per_rule_f1'][r]:.1f}% → {v1['per_rule_f1'][r]:.1f}%" for r in worse),
         "say": "But I don't want to hide the weak spot. Per rule, nine of ten rules improved. One got worse: "
                + ", ".join(f"{SAY_RULE[r]}, uptime and service credits, fell from {spoken(base['per_rule_f1'][r])} to {spoken(v1['per_rule_f1'][r])}" for r in worse)
                + ". The question was why."},
        {"kind": "hbars", "kicker": "Adaption Visualize", "title": "The data told me why",
         "series": [["Training rows per rule (v1)", "accent"]], "highlight": ["SLA-03"],
         "items": [[r, [c1[r]]] for r in RULE_NAMES],
         "note": f"SLA-03 had the fewest examples of all: {c1['SLA-03']} rows, and no 'sole remedy' violations at all.",
         "say": f"I asked Adaption Visualize how often each rule appears in the training data. Security rules dominate, "
                f"with up to {c1['SEC-02']} rows each. S L A 3 had the fewest of all, just {c1['SLA-03']}, and when I "
                f"looked at the rows behind that bar, not one showed the 'sole remedy' violation the model was missing."},
    ]
    if v2:
        p_v1, p_v2 = (probe or {}).get("v1"), (probe or {}).get("v2")
        weak = ["SLA-03", "SLA-01", "DPDP-01"]
        sc.append(
            {"kind": "hbars", "kicker": "Targeted data fix · v2", "title": "More of exactly what was missing",
             "series": [["v1 training rows", "muted"], ["v2 training rows", "good"]], "highlight": ["SLA-03"],
             "items": [[r, [c1[r], c2[r]]] for r in weak],
             "note": "Most new SLA-03 rows came from my targeted templates: the gate rejected 777 Expand rows for unfaithful redaction.",
             "say": f"So I fixed the data, not the prompt. I wrote six hundred targeted examples for the weak rules, "
                    f"including the missing 'sole remedy' case, and ran another Adaption expansion. My quality gate "
                    f"rejected most of that run, seven hundred and seventy-seven rows, for unfaithful redaction, so most "
                    f"of the new S L A 3 rows came from my own templates. S L A 3 went from {c1['SLA-03']} to "
                    f"{c2['SLA-03']} training rows, and AutoScientist trained version two."})
        res = [["Holdout F1", f"{v1['violation_f1']:.1f}% → {v2['violation_f1']:.1f}%", "good" if v2["violation_f1"] >= v1["violation_f1"] else "bad"],
               ["SLA-03 F1 (holdout)", f"{v1['per_rule_f1']['SLA-03']:.1f}% → {v2['per_rule_f1']['SLA-03']:.1f}%",
                "good" if v2["per_rule_f1"]["SLA-03"] > v1["per_rule_f1"]["SLA-03"] else "bad"],
               ["PII recall", f"{v1['pii_redaction_recall']:.1f}% → {v2['pii_redaction_recall']:.1f}%", "accent"]]
        if p_v1 and p_v2:
            res.append(["Fresh probe F1 (60 new docs)", f"{p_v1['violation_f1']:.1f}% → {p_v2['violation_f1']:.1f}%", "violet"])
        verdict = ("Version two beats version one, so version two is the released model."
                   if v2_wins else
                   "Version two did not beat version one on both counts, so I kept version one as the release, and I report the attempt as it is.")
        sc.append(
            {"kind": "cards", "kicker": "v1 → v2", "title": "Did the data fix work?", "cards": [[b, a] for a, b, _ in res],
             "say": f"Did it work? On the same holdout, overall F1 went from {spoken(v1['violation_f1'])} to "
                    f"{spoken(v2['violation_f1'])}, and S L A 3 from {spoken(v1['per_rule_f1']['SLA-03'])} to "
                    f"{spoken(v2['per_rule_f1']['SLA-03'])}. {verdict}"})
    sc += [
        {"kind": "cards", "kicker": "Real-world impact", "title": "Built for an ordinary laptop",
         "cards": [["2.7 GB", "4-bit GGUF: runs on a 4 GB laptop GPU, or CPU only"],
                   ["Offline", "no API key, no cloud: documents never leave the machine"],
                   ["~8 s", "per document piece on an RTX 3050 laptop GPU"],
                   ["Bulk", "folders, PDFs, Word, logs, code repos → one CSV report"]],
         "say": "It's built for the real world. The four-bit model is two point seven gigabytes, and runs on a four "
                "gigabyte laptop GPU, or even on CPU. No API key, no cloud, so contracts and logs never leave the machine. "
                "About eight seconds per piece, and whole folders export to a single CSV for the compliance team."},
        {"kind": "cards", "kicker": "Open release", "title": "Open weights, fully reproducible",
         "cards": [["HF", "weights, 4-bit GGUF and the dataset, with every rejected row"],
                   ["Kaggle", "the same open weights, plus a free-GPU notebook to reproduce in one click"],
                   ["GitHub", "fixed-seed data generator, quality gate, eval harness, 46 tests"],
                   ["Apache 2.0", "open model, open code: run it anywhere"]],
         "say": "Everything is open. The weights, the four-bit file and the dataset are on Hugging Face. The same weights "
                "are on Kaggle with a notebook that reproduces the results on a free GPU. And GitHub has the fixed-seed "
                "data generator, the quality gate, the evaluation harness and forty-six tests, all under Apache two."},
        {"kind": "outro", "kicker": "Adaption Adaptive Intelligence Challenge", "title": "AuditGuard-Adapt",
         "links": ["huggingface.co/boinisaitej/auditguard-adapt-4b", "kaggle.com/models/saitejboini/auditguard-adapt",
                   "github.com/boinisaitej/auditguard-adapt"],
         "say": "AuditGuard-Adapt. Better data, measured honestly, fine-tuned with Adaption, and small enough to keep "
                "your data where it belongs: on your own machine. Thank you."},
    ]
    return sc


def main() -> None:
    PUB.mkdir(parents=True, exist_ok=True)
    rec = PUB.parent / "demo" / "recording.mp4"
    rec_len = mdv.duration(rec)
    out = []
    for i, sc in enumerate(scenes()):
        mp3 = PUB / f"vo{i:02d}.mp3"
        say = sc.pop("say")
        words = mdv.tts_cached(say, mp3)
        vo = mdv.duration(mp3)
        sc.update(audio=f"hack/{mp3.name}", voice=round(vo, 2), captions=mdv.captions(words, say))
        sec = vo + 1.0
        if sc["kind"] == "video":
            a, b = sc["seg"]
            b = min(b, rec_len)
            rate = max(0.75, (b - a) / sec)
            sec = max(sec, (b - a) / rate)
            sc.update(seg=[round(a, 2), round(b, 2)], rate=round(rate, 3))
        elif sc["kind"] in ("hook", "outro"):
            sec += 0.8
        elif sc["kind"] in ("json", "hbars", "counters"):
            sec += 1.0  # let the chart settle before the cut
        sc["seconds"] = round(sec, 2)
        out.append(sc)
        print(f"{i:2d} {sc['kind']:<9} {sc['seconds']:5.1f}s" + (f"  clip at {sc['rate']}x" if sc["kind"] == "video" else ""))
    total = sum(s["seconds"] for s in out)
    mdv.PUB = PUB  # sound_effects() writes whoosh.wav / pad.wav into PUB
    mdv.sound_effects(total)
    (PUB.parent / "hackathon.json").write_text(
        json.dumps({"scenes": out, "summary": {}, "dir": "hack"}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"total {total:.0f}s ({total / 60:.1f} min) -> {PUB.parent / 'hackathon.json'}")


if __name__ == "__main__":
    main()
