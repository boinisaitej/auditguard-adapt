#!/usr/bin/env python3
"""Build the AuditGuard-Adapt explainer video: slides (Pillow) + offline narration (Windows SAPI)
+ ffmpeg (imageio-ffmpeg) -> video/auditguard-adapt-explainer.mp4 and matching .srt subtitles.

    python video/make_video.py            # full video
    python video/make_video.py --only 3   # re-render one scene (for checking a slide)

The results scene reads results/final/summary.json, so re-run after the final benchmark.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import wave
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "video"
BUILD = OUT / "build"
W, H = 1920, 1080
BG, PANEL, TEXT, MUTED, ACCENT, GOOD, BAD = "#0f172a", "#1e293b", "#e2e8f0", "#94a3b8", "#38bdf8", "#4ade80", "#f87171"
FONT_DIR = Path("C:/Windows/Fonts")


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / name), size)


F_KICKER, F_TITLE, F_BODY, F_SMALL = font("seguisb.ttf", 30), font("segoeuib.ttf", 64), font("segoeui.ttf", 36), font("segoeui.ttf", 26)
F_CODE, F_BOX = font("consola.ttf", 25), font("seguisb.ttf", 28)


# --------------------------------------------------------------------------- #
# results (filled from the final benchmark)
# --------------------------------------------------------------------------- #
def load_results() -> dict | None:
    path = ROOT / "results" / "final" / "summary.json"
    if not path.exists():
        return None
    rows = json.loads(path.read_text(encoding="utf-8"))

    def pick(hint: str) -> dict | None:
        return next((r for r in rows if hint in r["model"]), None)

    base, tuned = pick("qwen35-4b-base"), pick("auditguard-adapt")
    return {"base": base, "tuned": tuned, "regex": pick("regex")} if base and tuned else None


RES = load_results()
METRICS = [("json_validity", "Valid JSON"), ("violation_f1", "Finds the right violations (F1)"),
           ("pii_redaction_recall", "Hides personal data (PII recall)"), ("evidence_grounding", "Quotes real evidence")]  # fmt: skip


def results_say() -> str:
    if not RES:
        return ("The final exam results will appear here. Both the original model and the fine-tuned model "
                "take the same exam of 250 documents they have never seen.")  # fmt: skip
    b, t = RES["base"], RES["tuned"]

    def n(v: float | None) -> str:
        return "not applicable" if v is None else f"{v:.0f} percent"

    return (
        f"Here are the real results on the 250-document exam. Before fine-tuning, the original model found the right "
        f"violations with an F1 score of {n(b['violation_f1'])}. After fine-tuning, AuditGuard-Adapt scores "
        f"{n(t['violation_f1'])}. For hiding personal data, it went from {n(b['pii_redaction_recall'])} to "
        f"{n(t['pii_redaction_recall'])}. Valid JSON went from {n(b['json_validity'])} to {n(t['json_validity'])}, "
        f"and evidence quotes that really appear in the document went from {n(b['evidence_grounding'])} to "
        f"{n(t['evidence_grounding'])}. Same size model, same 4-bit format, same exam. The only difference is the fine-tuning."
    )


# --------------------------------------------------------------------------- #
# scenes
# --------------------------------------------------------------------------- #
SCENES: list[dict] = [
    dict(kicker="Adaption Adaptive Intelligence Challenge", title="AuditGuard-Adapt",
         bullets=["A small AI model that reads contracts and system logs,",
                  "hides personal data and passwords,",
                  "finds privacy and security rule violations,",
                  "and answers in strict, machine-readable JSON.",
                  "It runs offline on an ordinary laptop."],
         say="Welcome. This video explains AuditGuard-Adapt from start to end, in simple words. "
             "AuditGuard-Adapt is a small A I model. It reads contract clauses and system logs, hides personal data and passwords, "
             "finds privacy and security rule violations, and answers in strict JSON that other software can read. "
             "And it runs offline, on an ordinary laptop."),
    dict(kicker="Why build this?", title="The problem",
         bullets=["Indian companies must follow the DPDP Act (personal data law) and their contracts (SLAs).",
                  "Logs often leak passwords, API keys, Aadhaar, PAN, UPI IDs, phone numbers.",
                  "Checking this by hand is slow. Sending it to a big cloud AI leaks the very data you want to protect.",
                  "Big general models also ramble, invent evidence, or break the JSON format.",
                  "Goal: a small, private, reliable specialist."],
         say="Why build this? Companies in India must follow the Digital Personal Data Protection Act, and the promises in their service contracts. "
             "At the same time, system logs often leak secrets: passwords, A P I keys, Aadhaar numbers, PAN numbers, U P I I Ds. "
             "Checking this by hand is slow. Sending it to a big cloud A I is risky, because you would be sending the very data you want to protect. "
             "And general models often ramble, invent evidence, or break the output format. "
             "So the goal was a small, private, reliable specialist."),
    dict(kicker="Input and output", title="What the model does",
         bullets=["Input: one contract clause or one incident log.",
                  "Output: one JSON report.",
                  "redacted_text: the document with secrets replaced by tags.",
                  "violations: which rule, how severe, the exact evidence quote, and a suggested fix.",
                  "is_compliant: true only when there are no violations."],
         code='{\n  "doc_type": "incident_log",\n  "redacted_text": "... password=\n     [PASSWORD_REDACTED] ...",\n  "is_compliant": false,\n  "violations": [{\n    "rule_id": "SEC-01",\n    "severity": "CRITICAL",\n    "evidence": "password=\n     [PASSWORD_REDACTED]",\n    "redline": "Mask credentials\n     before logging."\n  }]\n}',
         say="Here is what the model does. You give it one contract clause, or one incident log. "
             "It gives back one JSON report. The redacted text is the document with every secret replaced by a tag, like PASSWORD REDACTED. "
             "Then a list of violations: which rule was broken, how severe it is, the exact quote that proves it, and a suggested fix. "
             "And a simple yes or no: is this document compliant. The format is checked by a strict schema written with Pydantic in schema dot p y."),
    dict(kicker="Fixed rulebook", title="The 10 rules it checks",
         bullets=["DPDP-01 cross-border transfer · DPDP-02 consent · DPDP-03 retention and erasure",
                  "SLA-01 liability cap · SLA-02 auto-renewal notice · SLA-03 uptime and credits",
                  "SLA-04 breach notification within 24 hours",
                  "SEC-01 credentials in logs (critical) · SEC-02 unmasked personal identifiers",
                  "SEC-03 insecure transport or authentication bypass"],
         say="The model checks a fixed rulebook of ten rules. Three come from the D P D P Act: cross-border transfer, consent, and data retention. "
             "Four come from service contracts: liability caps, auto-renewal notice, uptime promises, and notifying a breach within twenty four hours. "
             "And three are security rules for logs: credentials written to logs, which is critical, unmasked personal identifiers, and insecure connections. "
             "A fixed rulebook means every answer can be checked exactly."),
    dict(kicker="The toolbox", title="Apps and websites used",
         flow=["Claude Code", "Adaption", "Hugging Face", "Kaggle", "Ollama", "GitHub"],
         bullets=["Claude Code: the AI coding assistant that wrote and ran the code, connected through MCP.",
                  "Adaption (adaptionlabs.ai): grew the training data and fine-tuned the model (AutoScientist).",
                  "Hugging Face: home of the base model Qwen3.5-4B, and where our model and data are published.",
                  "Kaggle: the competition's model hub. Ollama + llama.cpp: run and shrink the model locally.",
                  "GitHub: all the code. Google Sheets: CSV exports so humans can review data and results."],
         say="Here is the toolbox. Claude Code is the A I coding assistant that wrote and ran the code. "
             "Adaption, at adaption labs dot A I, grew the training data and fine-tuned the model with its AutoScientist. "
             "Hugging Face is where the starting model came from, and where our finished model and data are published. "
             "Kaggle is the competition's model hub. Ollama and llama dot c p p let us shrink the model and run it on the laptop. "
             "GitHub holds all the code, and Google Sheets is used to review the data and results by hand."),
    dict(kicker="Development setup", title="How development was done",
         bullets=["Windows laptop: RTX 3050 GPU with 4 GB memory, 16 GB RAM.",
                  "Python 3.12 installed with winget, one virtual environment, requirements.txt.",
                  "Claude Code wrote each script, ran it, read the errors, and fixed them.",
                  "39 automated tests (pytest) check the schema, the scoring and the data pipeline.",
                  "Every step is a script, so anyone can reproduce it from GitHub."],
         code="auditguard-adapt/\n  schema.py           rules + JSON schema\n  prompts.py          the instruction\n  generate_seeds.py   seed + exam data\n  adaption_pipeline.py  Adaption steps\n  eval_benchmark.py   the exam\n  export_and_publish.py merge, GGUF,\n                      HF + Kaggle\n  finalize_docs.py    fill in results\n  tests/              39 tests",
         say="How was it developed? On a normal Windows laptop, with a small R T X thirty fifty graphics card with four gigabytes of memory. "
             "Python three point twelve was installed with winget, inside one virtual environment. "
             "Claude Code wrote each script, ran it, read the errors, and fixed them, step by step. "
             "Thirty nine automated tests check the schema, the scoring, and the data pipeline. "
             "Every step is a script in the repository, so anyone can repeat the whole project."),
    dict(kicker="Connecting the AI assistant to Adaption", title="MCP configuration",
         bullets=["MCP (Model Context Protocol) is a plug that lets an AI assistant use outside tools.",
                  "The Adaption plugin adds Adaption's tools to Claude Code: list datasets, start runs, check status.",
                  "Keys live in a private .env file that is never committed to GitHub.",
                  "The scripts use the same key through the Adaption Python SDK (pip install adaption)."],
         code="# add Adaption's plugin to Claude Code\nclaude plugin marketplace add \\\n   adaptionlabs/adaption-claude-plugin\nclaude plugin install adaption@adaption\n\n# .env  (git-ignored, never shared)\nADAPTION_API_KEY=pt_live_...\nHF_TOKEN=hf_...\nKAGGLE_API_TOKEN=KGAT_...",
         say="How was M C P configured? M C P, the Model Context Protocol, is like a plug that lets an A I assistant use outside tools. "
             "We added Adaption's plugin to Claude Code with two commands, claude plugin marketplace add, and claude plugin install. "
             "After that, the assistant can list datasets, start training runs, and check their status directly. "
             "The secret keys for Adaption, Hugging Face and Kaggle live in a private dot env file that is never uploaded to GitHub. "
             "The scripts use the same Adaption key through the Adaption Python package."),
    dict(kicker="Step 1", title="Make seed data and a fair exam",
         flow=["Templates", "Fake PII inserted", "100 seeds", "250-doc exam"],
         bullets=["generate_seeds.py writes contracts and logs from templates, with fake personal data.",
                  "Every secret is recorded as it is inserted, so the correct answer is known exactly.",
                  "Includes tricky 'trap' documents that look bad but are compliant.",
                  "Seeds use even templates, the exam uses odd ones: the exam is never seen in training."],
         say="Step one: make the seed data and a fair exam. A script writes contract clauses and logs from templates, and inserts fake personal data. "
             "Because every secret is recorded at the moment it is inserted, we know the correct answer exactly. "
             "It also includes trap documents, which look suspicious but are actually fine. "
             "One hundred examples become seeds for training. Two hundred and fifty become the exam, built from different templates, "
             "so the model can never memorise the exam."),
    dict(kicker="Step 2 · Adaption Adaptive Data", title="Grow the data with Adaption",
         flow=["Upload 100 seeds", "Adapt + Expand", "2,000 new rows"],
         bullets=["The seeds were uploaded to Adaption with the Python SDK.",
                  "Adaption's Expand rewrote and multiplied them into 2,000 new, varied examples.",
                  "Cost: about 21 credits.",
                  "Fine-tuning needs at least 1,000 rows, so this step is what makes training possible."],
         say="Step two: grow the data with Adaption. We uploaded the one hundred seeds to Adaption. "
             "Its Adapt and Expand feature rewrote and multiplied them into two thousand new and varied examples, for about twenty one credits. "
             "This matters, because fine-tuning on Adaption needs at least one thousand examples."),
    dict(kicker="Step 3", title="Quality gate: trust, but check",
         bullets=["Every generated row is checked: valid schema, no leaked secrets, evidence really in the text,",
                  "labels that agree with the rulebook, no duplicates, no overlap with the exam.",
                  "It found real problems: 1,747 duplicated documents, 763 quotes leaking raw secrets,",
                  "146 wrong labels, 87 leaks. Safe ones were repaired, the rest rejected.",
                  "Contracts were rare, so 500 extra seed-template contracts were added: 2,193 rows in total."],
         code="kept           1,693 of 2,100\n+ contracts      500\n= final SFT    2,193 rows\n\nrepaired\n  evidence PII    763\n  duplicate rules 179\nrejected\n  wrong labels    146\n  duplicates      100\n  schema errors    88\n  PII leaks        87",
         say="Step three is the quality gate. Generated data is useful, but it must be checked. "
             "Every row is tested: valid format, no leaked secrets, evidence that really appears in the text, labels that agree with the rulebook, "
             "no duplicates, and no overlap with the exam. "
             "This found real problems. Seventeen hundred documents were duplicated. Seven hundred and sixty three evidence quotes leaked raw secrets. "
             "One hundred and forty six labels were wrong. Safe problems were repaired automatically, and the rest were rejected. "
             "Contracts were rare in the generated data, so five hundred extra contracts from the seed templates were added. "
             "The final training set has two thousand one hundred and ninety three rows, and it is published on Hugging Face."),
    dict(kicker="Step 4 · Adaption AutoScientist", title="Fine-tuning, in simple words",
         bullets=["Fine-tuning = teaching an already smart model one specific job, by showing it examples.",
                  "Base model: Qwen3.5-4B. Small enough for a laptop, open, and good at following instructions.",
                  "LoRA: instead of changing all 4 billion numbers, train a small add-on (rank 32).",
                  "The model learns only from the answers, not from copying the question.",
                  "AutoScientist ran 3 iterations, trying settings and judging each result."],
         code="method     instruction SFT + LoRA\nbase       Qwen/Qwen3.5-4B\nrows       2,193\nepochs     4   (96 steps)\nLoRA       r=32, alpha=64\n\ntrain loss 0.275 -> 0.018\neval loss  0.059\nwin-rate   0.725 vs base",
         say="Step four: fine-tuning, in simple words. Fine-tuning means taking a model that is already smart, and teaching it one specific job by showing it many examples. "
             "We started from Qwen three point five, with four billion parameters. It is small enough for a laptop, openly licensed, and good at following instructions. "
             "We used a technique called LoRA. Instead of changing all four billion numbers, we train a small add-on that sits on top. "
             "Adaption's AutoScientist ran the training in the cloud for three rounds, tried different settings, and judged each result. "
             "The training error fell from zero point two seven five to zero point zero one eight, and the fine-tuned model won seventy two point five percent of comparisons against the original."),
    dict(kicker="Step 5", title="Make it run on a laptop",
         flow=["Download add-on", "Merge into Qwen", "Convert to GGUF", "Shrink to 4-bit", "Run in Ollama"],
         bullets=["Download the trained add-on from Adaption and merge it into the base model.",
                  "Convert it to GGUF, the file format used by local AI apps.",
                  "Shrink it to 4-bit (Q4_K_M) with llama.cpp: 8.4 GB becomes 2.7 GB.",
                  "Load it in Ollama: it now runs fully offline. No data ever leaves the machine."],
         say="Step five: make it run on a laptop. We downloaded the trained add-on and merged it into the base model. "
             "Then we converted it to G G U F, the file format used by local A I apps, and shrank it to four bits with llama dot c p p. "
             "Eight point four gigabytes became two point seven gigabytes. "
             "Finally we loaded it into Ollama. Now it runs fully offline, so sensitive documents never leave the machine."),
    dict(kicker="Step 6", title="The exam: before vs after",
         bullets=["eval_benchmark.py gives both models the same 250 unseen documents, temperature 0.",
                  "Both models are the same 4-bit size, so only the fine-tuning differs.",
                  "Scores: valid JSON, violation F1, PII recall (any leaked secret counts as a miss),",
                  "and evidence grounding (is the quoted evidence really in the document?).",
                  "Every failure is saved to failures.jsonl so mistakes can be studied."],
         say="Step six: the exam. A benchmark script gives both models the same two hundred and fifty documents they have never seen, with no randomness. "
             "Both are the same four bit size, so the only difference is the fine-tuning. "
             "We score four things: is the JSON valid, does it find the right violations, does it hide every secret, where any leak anywhere counts as a miss, "
             "and is the quoted evidence really in the document. Every failure is saved, so mistakes can be studied."),
    dict(kicker="Results", title="Before vs after fine-tuning", chart=True, bullets=[], say=None),
    dict(kicker="Publishing", title="Why Hugging Face and Kaggle?",
         bullets=["Hugging Face is like GitHub for AI models: anyone can download, read the model card, and reuse.",
                  "Published there: the full model, the 4-bit GGUF, and the 2,193-row dataset with rejected rows.",
                  "Kaggle is the competition's model hub, and lets people try the model in notebooks.",
                  "GitHub holds the code; Google Sheets CSVs let reviewers browse data and results.",
                  "Together: open, reproducible, and easy for judges to check."],
         say="Why Hugging Face and Kaggle? Hugging Face is like GitHub, but for A I models. Anyone can download the model, read its model card, and reuse it. "
             "We publish the full model, the small four bit version, and the training dataset, including the rejected rows and why they were rejected. "
             "Kaggle is the competition's model hub, and it lets people try the model in notebooks. "
             "GitHub holds the code, and the Google Sheets exports let reviewers browse the data. Together, the project is open, reproducible, and easy to check."),
    dict(kicker="Honest engineering", title="Problems we hit, and fixed",
         bullets=["Generated data had duplicates, leaked secrets and wrong labels: the quality gate caught them.",
                  "Only 976 good rows at first, under the 1,000 minimum: repairs + rebalancing fixed it.",
                  "Training API rejected column names; the checkpoint was a zstd file named .tgz.",
                  "Qwen3.5 is a vision-language model, so the merge needed the right model class.",
                  "Ollama could not make 4-bit K-quants: used llama.cpp's official quantizer instead."],
         say="Real projects hit real problems, so here are ours. The generated data had duplicates, leaked secrets, and wrong labels, and the quality gate caught them. "
             "At first only nine hundred and seventy six rows passed, under the one thousand minimum, so we added safe repairs and more contracts. "
             "The training A P I rejected our column names, and the downloaded model was compressed in a different format than its name said. "
             "Qwen three point five is actually a vision and language model, so merging needed the right model type. "
             "And Ollama could not make the four bit format we wanted, so we used llama dot c p p's official tool instead. Each fix is in the code and its history."),
    dict(kicker="Try it yourself", title="Reproduce it",
         code="git clone https://github.com/boinisaitej/auditguard-adapt\npip install -r requirements.txt\npython generate_seeds.py\npython adaption_pipeline.py upload-seeds\npython adaption_pipeline.py adapt\npython adaption_pipeline.py pull\npython adaption_pipeline.py clean\npython adaption_pipeline.py train\npython adaption_pipeline.py download\npython export_and_publish.py --steps merge gguf\npython eval_benchmark.py --model ollama:auditguard-adapt",
         bullets=["Every step is one command.", "Keys go in .env (see .env.example).", "Tests: python -m pytest"],
         say="You can reproduce everything. Clone the GitHub repository, install the requirements, and run each step as one command: "
             "make the seeds, upload them to Adaption, expand, pull, clean, train, download, merge and shrink, and finally run the exam."),
    dict(kicker="Thank you", title="AuditGuard-Adapt",
         bullets=["Code: github.com/boinisaitej/auditguard-adapt",
                  "Model: huggingface.co/boinisaitej/auditguard-adapt-4b",
                  "Data: huggingface.co/datasets/boinisaitej/auditguard-adapt-data",
                  "Kaggle: kaggle.com/models/saitejboini/auditguard-adapt",
                  "Small, private, checkable AI for privacy and security audits."],
         say="That is AuditGuard-Adapt: a small, private, and checkable A I for privacy and security audits, "
             "built with Adaption, Hugging Face, Kaggle, Ollama, and Claude Code. The links to the code, model and data are on screen. Thank you for watching."),
]
SCENES[13]["say"] = results_say()


# --------------------------------------------------------------------------- #
# drawing
# --------------------------------------------------------------------------- #
def wrap(draw: ImageDraw.ImageDraw, text: str, f: ImageFont.FreeTypeFont, width: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if draw.textlength(trial, font=f) <= width:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    return lines + [cur] if cur else lines


def draw_bullets(d: ImageDraw.ImageDraw, bullets: list[str], x: int, y: int, width: int) -> int:
    for b in bullets:
        d.ellipse([x, y + 17, x + 12, y + 29], fill=ACCENT)
        for line in wrap(d, b, F_BODY, width - 40):
            d.text((x + 34, y), line, font=F_BODY, fill=TEXT)
            y += 50
        y += 18
    return y


def draw_flow(d: ImageDraw.ImageDraw, steps: list[str], y: int) -> int:
    gap, n = 50, len(steps)
    bw = (W - 160 - gap * (n - 1)) // n
    for i, s in enumerate(steps):
        x = 80 + i * (bw + gap)
        d.rounded_rectangle([x, y, x + bw, y + 90], radius=18, fill=PANEL, outline=ACCENT, width=3)
        lines = wrap(d, s, F_BOX, bw - 20)
        ty = y + 45 - (len(lines) - 1) * 18
        for line in lines:
            d.text((x + bw / 2, ty), line, font=F_BOX, fill=TEXT, anchor="mm")
            ty += 36
        if i < n - 1:
            ax, bx = x + bw + 8, x + bw + gap - 8
            d.line([ax, y + 45, bx - 10, y + 45], fill=ACCENT, width=4)
            d.polygon([(bx - 12, y + 35), (bx, y + 45), (bx - 12, y + 55)], fill=ACCENT)
    return y + 140


def draw_code(d: ImageDraw.ImageDraw, code: str, box: tuple[int, int, int, int]) -> None:
    d.rounded_rectangle(box, radius=20, fill=PANEL)
    y = box[1] + 30
    for line in code.splitlines():
        d.text((box[0] + 30, y), line, font=F_CODE, fill="#a5f3fc" if line.lstrip().startswith("#") else TEXT)
        y += 34


def draw_chart(d: ImageDraw.ImageDraw) -> None:
    if not RES:
        d.rounded_rectangle([160, 330, W - 160, 800], radius=24, fill=PANEL)
        d.text((W / 2, 560), "Final exam running - numbers fill in automatically", font=F_TITLE, fill=MUTED, anchor="mm")
        return
    x0, x1, y = 700, W - 220, 300
    for key, label in METRICS:
        d.text((120, y + 22), label, font=F_BODY, fill=TEXT)
        for who, color, dy in (("base", MUTED, 0), ("tuned", GOOD, 52)):
            v = RES[who].get(key)
            frac = 0 if v is None else v / 100
            d.rounded_rectangle([x0, y + dy, x0 + max(8, int((x1 - x0) * frac)), y + dy + 40], radius=8, fill=color)
            d.text((x0 + int((x1 - x0) * frac) + 16, y + dy + 20), "n/a" if v is None else f"{v:.1f}%", font=F_BOX, fill=TEXT, anchor="lm")
        y += 165
    d.rounded_rectangle([x0, 230, x0 + 30, 260], radius=6, fill=MUTED)
    d.text((x0 + 44, 245), "Qwen3.5-4B base (4-bit)", font=F_SMALL, fill=TEXT, anchor="lm")
    d.rounded_rectangle([x0 + 420, 230, x0 + 450, 260], radius=6, fill=GOOD)
    d.text((x0 + 464, 245), "AuditGuard-Adapt-4B (4-bit)", font=F_SMALL, fill=TEXT, anchor="lm")


def render(i: int, s: dict) -> Path:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((80, 60), s["kicker"].upper(), font=F_KICKER, fill=ACCENT)
    d.text((80, 100), s["title"], font=F_TITLE, fill="white")
    y = 230
    if s.get("chart"):
        draw_chart(d)
    elif s.get("code"):
        draw_bullets(d, s["bullets"], 80, y, 880)
        draw_code(d, s["code"], (1010, y - 10, W - 80, 960))
    else:
        if s.get("flow"):
            y = draw_flow(d, s["flow"], y)
        draw_bullets(d, s["bullets"], 80, y, W - 160)
    # footer: progress
    d.rectangle([0, H - 12, W, H], fill=PANEL)
    d.rectangle([0, H - 12, int(W * (i + 1) / len(SCENES)), H], fill=ACCENT)
    d.text((W - 80, H - 50), f"AuditGuard-Adapt  ·  {i + 1}/{len(SCENES)}", font=F_SMALL, fill=MUTED, anchor="rm")
    path = BUILD / f"scene{i:02d}.png"
    img.save(path)
    return path


# --------------------------------------------------------------------------- #
# narration (Windows SAPI, offline) and assembly
# --------------------------------------------------------------------------- #
def narrate(indices: list[int]) -> None:
    for i in indices:
        (BUILD / f"scene{i:02d}.txt").write_text(SCENES[i]["say"], encoding="utf-8")
    ps = BUILD / "tts.ps1"
    ps.write_text(
        "Add-Type -AssemblyName System.Speech\n"
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer\n"
        "try { $s.SelectVoice('Microsoft David Desktop') } catch {}\n"
        "$s.Rate = 0\n"
        f"foreach ($i in @({','.join(str(i) for i in indices)})) {{\n"
        "  $n = '{0:D2}' -f $i\n"
        f"  $t = Get-Content -Raw -Encoding UTF8 -Path ('{BUILD}\\scene' + $n + '.txt')\n"
        f"  $s.SetOutputToWaveFile('{BUILD}\\scene' + $n + '.wav')\n"
        "  $s.Speak($t)\n"
        "}\n"
        "$s.SetOutputToNull()\n",
        encoding="utf-8",
    )
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps)], check=True)


def wav_seconds(path: Path) -> float:
    with wave.open(str(path)) as w:
        return w.getnframes() / w.getframerate()


def segment(i: int) -> tuple[Path, float]:
    png, wav, mp4 = (BUILD / f"scene{i:02d}{ext}" for ext in (".png", ".wav", ".mp4"))
    dur = wav_seconds(wav) + 1.2
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-loop", "1", "-i", str(png), "-i", str(wav),
                    "-af", "adelay=400:all=1,apad", "-t", f"{dur:.2f}", "-r", "30", "-c:v", "libx264", "-tune", "stillimage",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-ar", "44100", str(mp4)], check=True)  # fmt: skip
    return mp4, dur


def srt_time(t: float) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def linkedin_scenes() -> list[dict]:
    """~90 s first-person story for a LinkedIn post (portrait 1080x1350)."""
    b, t = (RES["base"], RES["tuned"]) if RES else ({}, {})

    def v(d: dict, k: str) -> str:
        return "?" if d.get(k) is None else f"{d[k]:.0f}%"

    stats = [["Finds violations (F1)", v(b, "violation_f1"), v(t, "violation_f1")],
             ["Hides personal data", v(b, "pii_redaction_recall"), v(t, "pii_redaction_recall")],
             ["Valid JSON", v(b, "json_validity"), v(t, "json_validity")]]  # fmt: skip
    return [
        dict(kicker="Adaption Adaptive Intelligence Challenge", title="I fine-tuned an AI auditor that runs on my laptop",
             bullets=["Reads contracts and logs", "Hides personal data and passwords", "Flags DPDP, SLA and security violations"],
             say="I just fine-tuned my own A I model for the Adaption Adaptive Intelligence Challenge. "
                 "It audits contracts and system logs for privacy and security problems, and it runs offline, on my laptop."),
        dict(kicker="The problem", title="Logs leak secrets",
             bullets=["Passwords, API keys, Aadhaar, PAN, UPI IDs", "India's DPDP Act makes this a real risk",
                      "You can't paste this into a cloud chatbot"],
             say="The problem: system logs quietly leak passwords, A P I keys, Aadhaar and PAN numbers. "
                 "With India's D P D P Act, that is a real compliance risk, and you can't just paste sensitive logs into a cloud chatbot."),
        dict(kicker="Adaption · Adaptive Data", title="100 seeds → 2,193 training rows",
             bullets=["Wrote 100 seed examples with exact answers", "Adaption Expand grew them to 2,000",
                      "My quality gate kept the trustworthy ones"],
             say="So I wrote one hundred seed examples where I knew every answer exactly. "
                 "Adaption's Adaptive Data expanded them to two thousand, and a quality gate I built kept only the trustworthy rows."),
        dict(kicker="Lesson learned", title="Trust synthetic data, but verify it",
             bullets=["763 evidence quotes leaked raw secrets", "146 labels contradicted the rulebook",
                      "Automatic checks fixed or rejected them"],
             say="Biggest lesson: verify your synthetic data. My checks caught seven hundred and sixty three quotes that leaked raw secrets, "
                 "and one hundred and forty six wrong labels. Fixing those mattered more than any training setting."),
        dict(kicker="Adaption · AutoScientist", title="Fine-tuned Qwen3.5-4B",
             bullets=["LoRA, 3 AutoScientist iterations", "Won 72.5% of comparisons vs the base model",
                      "Shrunk to a 2.7 GB 4-bit file"],
             say="Then Adaption's AutoScientist fine-tuned Qwen three point five, four billion parameters, over three iterations. "
                 "It won seventy two point five percent of comparisons against the original. I shrank it to a two point seven gigabyte file."),
        dict(kicker="Results on 250 unseen documents", title="Before → after", stats=stats, bullets=[],
             say=(f"On two hundred and fifty documents it had never seen, finding violations went from {v(b, 'violation_f1')} to "
                  f"{v(t, 'violation_f1')}, and hiding personal data went from {v(b, 'pii_redaction_recall')} to "
                  f"{v(t, 'pii_redaction_recall')}." if RES else "The before and after results are on screen.")),
        dict(kicker="Open weights", title="Try it yourself",
             bullets=["Hugging Face + Kaggle: open weights", "GitHub: every step reproducible",
                      "One-click Kaggle notebook demo"],
             say="Everything is open: the weights on Hugging Face and Kaggle, the data, and the code on GitHub, with a one-click Kaggle notebook. "
                 "Thanks to Adaption and HackCulture. Links are in the post."),
    ]


def export_linkedin() -> None:
    import shutil

    pub = OUT / "remotion" / "public"
    (pub / "audio").mkdir(parents=True, exist_ok=True)
    scenes = linkedin_scenes()
    global SCENES
    saved, SCENES = SCENES, scenes  # narrate() reads SCENES
    try:
        for i, s in enumerate(scenes):
            (BUILD / f"li{i:02d}.txt").write_text(s["say"], encoding="utf-8")
        ps = BUILD / "tts_li.ps1"
        ps.write_text(
            "Add-Type -AssemblyName System.Speech\n$s = New-Object System.Speech.Synthesis.SpeechSynthesizer\n"
            "try { $s.SelectVoice('Microsoft David Desktop') } catch {}\n"
            f"foreach ($i in 0..{len(scenes) - 1}) {{\n  $n = '{{0:D2}}' -f $i\n"
            f"  $t = Get-Content -Raw -Encoding UTF8 -Path ('{BUILD}\\li' + $n + '.txt')\n"
            f"  $s.SetOutputToWaveFile(('{BUILD}\\li' + $n + '.wav'))\n  $s.Speak($t)\n}}\n$s.SetOutputToNull()\n",
            encoding="utf-8",
        )
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps)], check=True)
    finally:
        SCENES = saved
    out = []
    for i, s in enumerate(scenes):
        wav = BUILD / f"li{i:02d}.wav"
        shutil.copy(wav, pub / "audio" / wav.name)
        d = {k: val for k, val in s.items() if k != "say"}
        d.update(audio=f"audio/{wav.name}", seconds=round(wav_seconds(wav) + 1.0, 2), caption=s["say"])
        out.append(d)
    (pub / "linkedin.json").write_text(json.dumps({"scenes": out}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"linkedin data -> {pub / 'linkedin.json'} ({sum(s['seconds'] for s in out):.0f}s, results {'in' if RES else 'pending'})")


def export_remotion() -> None:
    """Write scenes.json + narration WAVs into video/remotion/public for the animated Remotion version."""
    import shutil

    pub = OUT / "remotion" / "public"
    (pub / "audio").mkdir(parents=True, exist_ok=True)
    indices = list(range(len(SCENES)))
    narrate(indices)
    scenes = []
    for i in indices:
        wav = BUILD / f"scene{i:02d}.wav"
        shutil.copy(wav, pub / "audio" / wav.name)
        s = {k: v for k, v in SCENES[i].items() if k != "say"}
        s.update(audio=f"audio/{wav.name}", seconds=round(wav_seconds(wav) + 1.2, 2), caption=SCENES[i]["say"])
        scenes.append(s)
    chart = None
    if RES:
        chart = [{"label": label, "base": RES["base"].get(k), "tuned": RES["tuned"].get(k)} for k, label in METRICS]
    (pub / "scenes.json").write_text(json.dumps({"scenes": scenes, "chart": chart}, indent=1, ensure_ascii=False), encoding="utf-8")
    total = sum(s["seconds"] for s in scenes)
    print(f"remotion data -> {pub / 'scenes.json'} ({len(scenes)} scenes, {total / 60:.1f} min, results {'in' if chart else 'pending'})")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", type=int, help="render just this scene index (png + mp4) for checking")
    ap.add_argument("--remotion", action="store_true", help="export scenes.json + narration for video/remotion")
    ap.add_argument("--linkedin", action="store_true", help="export linkedin.json + narration (portrait, ~90 s)")
    args = ap.parse_args()
    BUILD.mkdir(parents=True, exist_ok=True)
    if args.remotion or args.linkedin:
        if args.remotion:
            export_remotion()
        if args.linkedin:
            export_linkedin()
        return
    indices = [args.only] if args.only is not None else list(range(len(SCENES)))
    for i in indices:
        render(i, SCENES[i])
    narrate(indices)
    parts, t, srt = [], 0.0, []
    for i in indices:
        mp4, dur = segment(i)
        parts.append(mp4)
        srt.append(f"{len(srt) + 1}\n{srt_time(t + 0.4)} --> {srt_time(t + dur - 0.6)}\n{SCENES[i]['say']}\n")
        t += dur
    if args.only is not None:
        print(f"scene {args.only}: {parts[0]} ({t:.1f}s)")
        return
    (BUILD / "concat.txt").write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    final = OUT / "auditguard-adapt-explainer.mp4"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                    "-i", str(BUILD / "concat.txt"), "-c", "copy", "-movflags", "+faststart", str(final)], check=True)  # fmt: skip
    final.with_suffix(".srt").write_text("\n".join(srt), encoding="utf-8")
    state = "with final results" if RES else "results pending (re-run after the final benchmark)"
    print(f"video -> {final} ({t / 60:.1f} min, {final.stat().st_size / 1e6:.1f} MB), subtitles -> {final.with_suffix('.srt').name}; {state}")


if __name__ == "__main__":
    main()
