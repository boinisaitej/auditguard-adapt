#!/usr/bin/env python3
"""Build the LinkedIn demo video: real screen recording + animated explainer scenes + neural male voice.

    python video/record_demo.py          # 1) record the real app (needs app.py + Ollama running)
    python video/make_demo_video.py      # 2) narration, captions, sound effects -> video/remotion/public/demo/
    cd video/remotion && npx remotion render DemoVideo ../auditguard-adapt-demo.mp4

Voice: Microsoft Edge neural TTS (edge-tts, en-US-AndrewMultilingualNeural). Only the narration script below is
sent to the speech service. Word timings from the TTS drive the burned-in captions (LinkedIn autoplays muted).
"""

from __future__ import annotations

import asyncio
import json
import math
import re
import shutil
import subprocess
import wave
from pathlib import Path

import edge_tts
import imageio_ffmpeg
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
REC = ROOT / "video" / "build" / "demo"
PUB = ROOT / "video" / "remotion" / "public" / "demo"
VOICE = "en-US-AndrewMultilingualNeural"
RATE = "+4%"
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
SEC_PER_PIECE = 8  # measured on the RTX 3050 4 GB laptop GPU (91 s for 12 pieces with nothing else running)


def scenes(tl: dict) -> list[dict]:
    m, s = tl["marks"], tl["summary"]
    n_viol, n_files = s["violations"], len(s["files_with_violations"])
    n_skip = len(s["skipped_files"])
    return [
        {"kind": "hook", "kicker": "AuditGuard-Adapt", "title": "Drop a folder.\nGet every privacy & security risk.",
         "sub": "Redacted. Explained. Fully offline.",
         "say": "What if you could drop a whole folder, contracts, Word files, logs, even a code repository, into one app, "
                "and get back every privacy and security violation, with the secrets already masked, "
                "without a single byte leaving your laptop? This is AuditGuard-Adapt. Let me show you."},
        {"kind": "video", "seg": [m["single_click"] - 1.5, m["single_end"]], "label": "Single document",
         "say": "First, one incident log. One click, and the fine-tuned model returns strict JSON. "
                "The password, Aadhaar number, phone and email are redacted, and every violation comes with "
                "the exact evidence and a suggested fix."},
        {"kind": "video", "seg": [m["single_end"], m["progress"] + 3], "label": "Upload a folder",
         "say": "Now the real job. I choose a client folder: a contract PDF, a Word addendum, a payments service "
                "with config, logs and code, a scanned signature page, and a spreadsheet. Everything is read locally, "
                "and the audit starts."},
        {"kind": "video", "seg": [m["progress"] + 3, m["bulk_done"] + 1], "label": "Auditing", "fast": True,
         "say": "This part is sped up. The progress bar shows which file and which lines are being checked. "
                "Each piece takes about ten seconds on my laptop GPU, and identical pieces, like repeated log blocks, "
                "are audited once and reused."},
        {"kind": "video", "seg": [m["bulk_done"], m["end"]], "label": "Results",
         "say": f"Done, in about {round(s['seconds'] / 60)} minutes. {n_viol} violations across {n_files} files, each with the file, page and line, the severity, "
                f"the redacted evidence, and a fix. The {n_skip} files it could not read are not silently ignored: "
                "they are listed with the reason. And one click exports everything to CSV."},
        {"kind": "pipeline", "kicker": "Under the hood", "title": "How it reads files and folders",
         "steps": [["Walk", "every file in the folder; skips .git, node_modules, builds"],
                   ["Read", "PDF text layer · Word .docx · text, logs, code, config"],
                   ["Split", "contracts by clause number; logs & code in ~1,400-char line blocks"],
                   ["Pre-filter", "no personal data and no risk words? skip it"],
                   ["Audit", "fine-tuned model → redacted text + violations as strict JSON"],
                   ["Merge", "one report: file · page · line · rule · fix → CSV / JSON"]],
         "say": "How does it handle files and folders? It walks every file and skips things like dot git and node "
                "modules. It reads the text layer of PDFs, Word files, logs, code and config. Then it splits: "
                "contracts at each clause number, logs and code into blocks of about fourteen hundred characters, "
                "the same size the model was trained on. Pieces with no personal data and no risky words are skipped. "
                "Every other piece goes to the model, and the answers are merged into one report with file, page and line."},
        {"kind": "cards", "kicker": "The model", "title": "Why Qwen3.5-4B?",
         "cards": [["4B", "small enough: 2.7 GB in 4-bit, runs on a 4 GB laptop GPU"],
                   ["Open", "Apache-2.0 open weights: run it anywhere, offline, no API key"],
                   ["JSON", "strong at following a strict output format"],
                   ["LoRA", "fine-tuned with Adaption AutoScientist on 2,193 curated examples"]],
         "say": "Why this model? Qwen three point five, four billion parameters. Quantized to four bits it is just "
                "two point seven gigabytes, so it runs on an ordinary laptop GPU. It has open weights under Apache two, "
                "so it runs offline with no API key, and it is good at strict formats. I fine-tuned it with LoRA, "
                "using Adaption's AutoScientist, on two thousand one hundred and ninety-three curated examples."},
        {"kind": "bars", "kicker": "Why fine-tune?", "title": "250 unseen documents",
         "metrics": [["Violation F1", 0, 69.4, 91.0], ["PII redaction recall", 87.5, 55.1, 99.1], ["Valid JSON", 100, 97.2, 100]],
         "legend": ["Regex rules", "Base model", "Fine-tuned"],
         "say": "Why fine-tune at all? Hard-coded rules find patterns, but they can't read meaning. "
                "'Any country where the vendor operates' is a cross-border transfer, and regex scores zero on violations. "
                "The base model understands more, but on two hundred and fifty unseen documents it reached sixty-nine "
                "percent F1, caught only fifty-five percent of personal data, and sometimes leaked a key it should have hidden. "
                "After fine-tuning: ninety-one percent F1, ninety-nine percent of personal data redacted, and valid JSON every time."},
        {"kind": "platforms", "kicker": "Open weights", "title": "Why Hugging Face and Kaggle?",
         "cards": [["Adaption", "cleaned & expanded the data, ran the fine-tuning"],
                   ["Hugging Face", "model, 4-bit GGUF and dataset · ollama run hf.co/boinisaitej/auditguard-adapt-4b-GGUF"],
                   ["Kaggle", "same open weights + a free-GPU notebook anyone can run in one click"]],
         "say": "Why Kaggle and Hugging Face? Open weights mean anyone can check the results and use the model. "
                "Hugging Face hosts the model, the four-bit file and the dataset, so one Ollama command runs it on any "
                "machine. Kaggle hosts the same weights with a free GPU notebook, so anyone can reproduce the results "
                "in one click. Adaption did the heavy lifting in between: cleaning the data and running the training."},
        {"kind": "timing", "kicker": "How long does it take?", "title": "≈ 8–10 s per piece on a 4 GB laptop GPU",
         "rows": [["1 clause or short log", "5–20 s", 0.03], ["3-page contract", "≈ 1 min", 0.08],
                  ["30-page contract", "≈ 10 min", 0.28], ["Small repo (50 files)", "5–15 min", 0.36],
                  ["100-page PDF", "30–40 min", 0.62], ["Large repo (1,000+ files)", "1–3 h, overnight", 1.0]],
         "say": "How long does it take? About eight to ten seconds per piece on a four gigabyte laptop GPU. "
                "A single clause takes seconds. A three-page contract, about a minute. Thirty pages, about ten minutes. "
                "A small repository, five to fifteen minutes. A hundred-page PDF, around half an hour, and a large "
                "repository is an overnight job from the command line. Clean pieces are skipped, so real runs are often faster."},
        {"kind": "outro", "kicker": "Adaption Adaptive Intelligence Challenge", "title": "AuditGuard-Adapt",
         "links": ["github.com/boinisaitej/auditguard-adapt", "huggingface.co/boinisaitej/auditguard-adapt-4b",
                   "kaggle.com/models/saitejboini/auditguard-adapt"],
         "say": "AuditGuard-Adapt. Open weights, fully offline, fine-tuned with Adaption. "
                "The links are in the post. Try it on your own documents: they never leave your machine."},
    ]  # fmt: skip


async def tts(text: str, out: Path) -> list[dict]:
    """Synthesize text to mp3; return word timings [{t, d, w}] in seconds."""
    com = edge_tts.Communicate(text, VOICE, rate=RATE, boundary="WordBoundary")
    words = []
    with out.open("wb") as fh:
        async for chunk in com.stream():
            if chunk["type"] == "audio":
                fh.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                words.append({"t": chunk["offset"] / 1e7, "d": chunk["duration"] / 1e7, "w": chunk["text"]})
    return words


def tts_cached(text: str, mp3: Path, tries: int = 5) -> list[dict]:
    """tts() with retries (the free service sometimes drops a request) and a cache keyed on voice + text."""
    import hashlib
    import time

    key = hashlib.sha1(f"{VOICE}|{RATE}|{text}".encode()).hexdigest()[:12]
    meta = mp3.with_suffix(".words.json")
    if mp3.exists() and meta.exists():
        cached = json.loads(meta.read_text(encoding="utf-8"))
        if cached.get("key") == key:
            return cached["words"]
    for attempt in range(tries):
        try:
            words = asyncio.run(tts(text, mp3))
            meta.write_text(json.dumps({"key": key, "words": words}), encoding="utf-8")
            return words
        except Exception as e:  # noqa: BLE001 - network / service hiccup
            if attempt == tries - 1:
                raise
            print(f"   tts retry {attempt + 1}: {type(e).__name__}")
            time.sleep(3 * (attempt + 1))
    raise AssertionError("unreachable")


def captions(words: list[dict], text: str, max_words: int = 7) -> list[dict]:
    """Short caption lines timed by the TTS word boundaries, with the script's own punctuation restored."""
    spans, pos = [], 0
    for w in words:  # locate each spoken word in the script, in order
        i = text.find(w["w"], pos)
        if i < 0:
            i = pos
        j = i + len(w["w"])
        while j < len(text) and text[j] in ".,:;?!'\")":
            j += 1
        spans.append((i, j))
        pos = j
    out, cur = [], []
    for k, w in enumerate(words):
        cur.append(k)
        end_char = text[spans[k][1] - 1] if spans[k][1] else ""
        if len(cur) >= max_words or end_char in ".?!" or (end_char in ",:;" and len(cur) >= 3) or k == len(words) - 1:
            a, b = spans[cur[0]][0], spans[cur[-1]][1]
            line = text[a:b].strip().rstrip(",;:")
            out.append({"from": words[cur[0]]["t"], "to": words[cur[-1]]["t"] + words[cur[-1]]["d"], "text": line})
            cur = []
    return out


def duration(path: Path) -> float:
    err = subprocess.run([FFMPEG, "-i", str(path)], capture_output=True, text=True).stderr
    h, mi, se = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err).groups()
    return int(h) * 3600 + int(mi) * 60 + float(se)


def write_wav(path: Path, samples: np.ndarray, sr: int = 44100) -> None:
    pcm = (np.clip(samples, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def sound_effects(total: float) -> None:
    """Synthesized (no licensing questions): a soft whoosh for transitions and a quiet ambient pad."""
    sr = 44100
    rng = np.random.default_rng(7)
    n = int(0.6 * sr)
    t = np.arange(n) / sr
    noise = rng.standard_normal(n)
    # band-pass-ish sweep: moving average of decreasing width + rising envelope
    out = np.zeros(n)
    for i, k in enumerate(np.linspace(40, 4, 6).astype(int)):
        seg = slice(i * n // 6, (i + 1) * n // 6)
        out[seg] = np.convolve(noise, np.ones(k) / k, mode="same")[seg]
    env = np.sin(np.pi * t / t[-1]) ** 2
    write_wav(PUB / "whoosh.wav", 0.5 * out * env / np.abs(out).max())
    # pad: slow chord progression (Am - F - C - G), sine + soft fifth, long fades
    n = int(total * sr)
    t = np.arange(n) / sr
    chords = [[220.0, 261.63, 329.63], [174.61, 220.0, 261.63], [261.63, 329.63, 392.0], [196.0, 246.94, 293.66]]
    pad = np.zeros(n)
    bar = 8.0
    for i, start in enumerate(np.arange(0, total, bar)):
        a, b = int(start * sr), min(n, int((start + bar + 1.5) * sr))
        tt = t[a:b] - start
        env = np.minimum(1, tt / 2.0) * np.minimum(1, np.maximum(0, (bar + 1.5 - tt) / 2.0))
        for f in chords[i % 4]:
            pad[a:b] += env * (np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(2 * np.pi * f * 2 * tt)) / 3
    fade = np.minimum(1, np.minimum(t / 3, (total - t) / 4))
    write_wav(PUB / "pad.wav", 0.18 * pad / np.abs(pad).max() * fade)


def main() -> None:
    tl = json.loads((REC / "timeline.json").read_text(encoding="utf-8"))
    PUB.mkdir(parents=True, exist_ok=True)
    shutil.copy(REC / "recording.mp4", PUB / "recording.mp4")
    rec_len = duration(PUB / "recording.mp4")
    out = []
    for i, sc in enumerate(scenes(tl)):
        mp3 = PUB / f"vo{i:02d}.mp3"
        say = sc.pop("say")
        words = tts_cached(say, mp3)
        vo = duration(mp3)
        sc.update(audio=f"demo/{mp3.name}", voice=round(vo, 2), captions=captions(words, say))
        sec = vo + 1.0
        if sc["kind"] == "video":
            a, b = sc["seg"]
            b = min(b, rec_len)
            rate = (b - a) / sec
            if rate < 0.75:  # never slow-motion: extend the clip instead
                rate = 0.75
                b = min(rec_len, a + rate * sec)
                sec = max(sec, (b - a) / rate)
            sc.update(seg=[round(a, 2), round(b, 2)], rate=round(rate, 3))
        elif sc["kind"] in ("hook", "outro"):
            sec += 0.8
        sc["seconds"] = round(sec, 2)
        out.append(sc)
        print(f"{i:2d} {sc['kind']:<9} {sc['seconds']:5.1f}s" + (f"  clip {sc['seg']} at {sc['rate']}x" if sc["kind"] == "video" else ""))
    total = sum(s["seconds"] for s in out)
    sound_effects(total)
    summary = tl["summary"]
    (PUB.parent / "demo.json").write_text(json.dumps({"scenes": out, "summary": summary}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"total {total:.0f}s ({total / 60:.1f} min) -> {PUB.parent / 'demo.json'}")


if __name__ == "__main__":
    main()
