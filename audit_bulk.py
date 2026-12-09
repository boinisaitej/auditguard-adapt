#!/usr/bin/env python3
"""Audit long documents, PDFs, folders and code repositories with AuditGuard-Adapt (offline).

The model was trained on one clause or one short log at a time, so long inputs are split into
pieces of that size, each piece is audited, and the results are merged into one report:

    python audit_bulk.py contract.pdf
    python audit_bulk.py logs/app.log --out reports/app
    python audit_bulk.py path/to/repo                 # walks text files, skips .git, node_modules, binaries
    python audit_bulk.py docs/ --all                  # audit every piece, not only suspicious ones

Outputs <out>.json (full findings) and <out>.csv (one row per violation, opens in Google Sheets / Excel),
and prints a summary. Every finding keeps its file, page and line range.

By default a fast pre-filter skips pieces with no PII and no risk keywords (most of a code repo);
pass --all to send every piece to the model.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

from audit import audit
from schema import scan_pii

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".mypy_cache", ".pytest_cache", "dist", "build",
             ".idea", ".vscode", "site-packages", ".tox", "artifacts"}  # fmt: skip
TEXT_EXT = {".txt", ".log", ".md", ".rst", ".csv", ".json", ".jsonl", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf",
            ".env", ".properties", ".xml", ".html", ".py", ".js", ".ts", ".java", ".go", ".rb", ".php", ".cs", ".sh",
            ".ps1", ".sql", ".tf", ".dockerfile", ""}  # fmt: skip
MAX_FILE_BYTES = 20_000_000  # text/log/code files; bigger ones are listed as skipped
CHUNK_CHARS = 1400
MIN_CLAUSE_CHARS = 120
# documents a user may expect us to read: reported when skipped (other unsupported files, e.g. images, are ignored quietly)
OFFICE_EXT = {".doc", ".xlsx", ".xls", ".pptx", ".ppt", ".odt", ".rtf", ".pages", ".png", ".jpg", ".jpeg", ".tiff"}

RISK_WORDS = re.compile(
    r"password|passwd|secret|token|api[_-]?key|bearer|private[_ ]key|http://|verify\s*=\s*false|ssl|tls|"
    r"auth|aadhaar|pan\b|upi|transfer|outside india|cross-border|countr|abroad|offshore|jurisdiction|sub-processor|"
    r"consent|retain|retention|erasure|delete|"
    r"liabilit|indemn|renew|termination|uptime|availability|service credit|breach|incident|notify|notification",
    re.I,
)
TIMESTAMP = re.compile(r"^\s*(\[?\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}|\w{3}\s+\d{1,2} \d{2}:\d{2}:\d{2})")
CLAUSE = re.compile(r"(?m)^\s*(?:(?:clause|section|article)\s+)?\d+(?:\.\d+)*[.)]?\s+(?=\S)", re.I)


@dataclass
class Piece:
    source: str
    start_line: int
    end_line: int
    text: str
    page: int | None = None


@dataclass
class Finding:
    source: str
    page: int | None
    lines: str
    rule_id: str
    severity: str
    evidence_quote: str
    suggested_redline: str


@dataclass
class PieceResult:
    source: str
    page: int | None
    lines: str
    status: str  # audited | skipped | error
    doc_type: str | None = None
    is_compliant: bool | None = None
    pii_found: int = 0
    seconds: float = 0.0
    error: str | None = None
    redacted_text: str | None = None
    violations: list[dict] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# reading
# --------------------------------------------------------------------------- #
def read_pdf(path: Path) -> list[tuple[int, str]]:
    from pypdf import PdfReader

    pages = [(i + 1, (p.extract_text() or "")) for i, p in enumerate(PdfReader(str(path)).pages)]
    return pages


def read_docx(path: Path) -> str:
    """Word .docx text with the standard library: paragraphs from word/document.xml."""
    import zipfile
    from xml.etree import ElementTree as ET

    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    paras = ["".join(t.text or "" for t in p.iter(ns + "t")) for p in root.iter(ns + "p")]
    return "\n".join(paras)


def skip_reason(path: Path) -> str | None:
    """None if we can audit the file, else a short human reason."""
    ext = path.suffix.lower()
    if ext in (".pdf", ".docx"):
        return None
    if ext not in TEXT_EXT and path.name.lower() not in {"dockerfile", "makefile"}:
        return "unsupported type: save it as PDF or text first" if ext in OFFICE_EXT else "unsupported type"
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return f"too large ({path.stat().st_size / 1e6:.0f} MB > {MAX_FILE_BYTES / 1e6:.0f} MB)"
        if b"\x00" in path.open("rb").read(4096):
            return "binary file"
    except OSError as e:
        return f"unreadable ({type(e).__name__})"
    return None


def walk(root: Path) -> tuple[list[Path], list[dict]]:
    """Files to audit under root, plus the files skipped and why (silent skips hide gaps in an audit)."""
    if root.is_file():
        reason = skip_reason(root)
        return ([], [{"file": root.name, "reason": reason}]) if reason else ([root], [])
    out, skipped = [], []
    for p in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in p.relative_to(root).parts[:-1]) or not p.is_file():
            continue
        reason = skip_reason(p)
        if reason is None:
            out.append(p)
        elif reason != "unsupported type":
            skipped.append({"file": str(p.relative_to(root)), "reason": reason})  # worth telling the user
    return out, skipped


def iter_files(root: Path) -> list[Path]:
    return walk(root)[0]


# --------------------------------------------------------------------------- #
# splitting into model-sized pieces
# --------------------------------------------------------------------------- #
def split_lines(source: str, text: str, page: int | None = None) -> list[Piece]:
    """Logs, code and config: consecutive lines up to CHUNK_CHARS."""
    pieces, buf, start = [], [], 1
    for n, line in enumerate(text.splitlines(), 1):
        if buf and sum(len(x) + 1 for x in buf) + len(line) > CHUNK_CHARS:
            pieces.append(Piece(source, start, n - 1, "\n".join(buf), page))
            buf, start = [], n
        buf.append(line[:CHUNK_CHARS])
    if any(x.strip() for x in buf):
        pieces.append(Piece(source, start, start + len(buf) - 1, "\n".join(buf), page))
    return pieces


def split_clauses(source: str, text: str, page: int | None = None) -> list[Piece]:
    """Contracts: split at clause numbers (7.1, 7.2, Section 3 ...), else paragraphs; merge small parts."""
    starts = [m.start() for m in CLAUSE.finditer(text)]
    if len(starts) >= 2:
        bounds = ([0] if starts[0] > 0 else []) + starts + [len(text)]
    else:
        bounds = [0] + [m.end() for m in re.finditer(r"\n\s*\n", text)] + [len(text)]
    parts = [(bounds[i], text[bounds[i]:bounds[i + 1]]) for i in range(len(bounds) - 1)]
    pieces: list[Piece] = []
    cur_off, cur = 0, ""
    for off, part in parts:
        if not part.strip():
            continue
        # one clause per piece (as in training); only tiny fragments such as headings ("5. Liability")
        # are carried into the next clause
        if cur and (len(cur.strip()) >= MIN_CLAUSE_CHARS or len(cur) + len(part) > CHUNK_CHARS):
            pieces.append(_piece(source, text, cur_off, cur, page))
            cur_off, cur = off, ""
        if not cur:
            cur_off = off
        cur += part
    if cur.strip():
        pieces.append(_piece(source, text, cur_off, cur, page))
    # a single clause longer than the limit falls back to line splitting
    out: list[Piece] = []
    for p in pieces:
        if len(p.text) > CHUNK_CHARS * 1.5:
            for sub in split_lines(source, p.text, page):
                out.append(Piece(source, p.start_line + sub.start_line - 1, p.start_line + sub.end_line - 1, sub.text, page))
        else:
            out.append(p)
    return out


def _piece(source: str, full: str, offset: int, chunk: str, page: int | None) -> Piece:
    start = full.count("\n", 0, offset) + 1
    return Piece(source, start, start + chunk.strip("\n").count("\n"), chunk.strip(), page)


def looks_like_log(text: str) -> bool:
    lines = [ln for ln in text.splitlines() if ln.strip()][:200]
    return bool(lines) and sum(bool(TIMESTAMP.match(ln)) for ln in lines) / len(lines) > 0.3


def pieces_for(path: Path, root: Path) -> list[Piece]:
    name = str(path.relative_to(root)) if root.is_dir() else path.name
    if path.suffix.lower() == ".pdf":
        out = []
        for page, text in read_pdf(path):
            out += split_lines(name, text, page) if looks_like_log(text) else split_clauses(name, text, page)
        return out
    if path.suffix.lower() == ".docx":
        return split_clauses(name, read_docx(path))
    text = path.read_text(encoding="utf-8", errors="replace")
    prose = path.suffix.lower() in {".txt", ".md", ".rst", ".html", ""} and not looks_like_log(text)
    return split_clauses(name, text) if prose else split_lines(name, text)


def suspicious(piece: Piece) -> bool:
    return bool(scan_pii(piece.text)) or bool(RISK_WORDS.search(piece.text))


def collect_pieces(paths: list[Path]) -> tuple[list[Piece], list[dict]]:
    """All pieces, plus skipped files with reasons. A broken file is skipped, never fatal."""
    pieces: list[Piece] = []
    skipped: list[dict] = []
    for root in paths:
        files, sk = walk(root)
        skipped += sk
        for f in files:
            name = str(f.relative_to(root)) if root.is_dir() else f.name
            try:
                got = pieces_for(f, root)
            except Exception as e:  # corrupt / encrypted PDF, broken .docx, ...
                skipped.append({"file": name, "reason": f"could not read ({type(e).__name__})"})
                continue
            if not got and f.suffix.lower() == ".pdf":
                skipped.append({"file": name, "reason": "no text layer (scanned PDF?): OCR it first, e.g. ocrmypdf"})
            pieces += got
    return pieces, skipped


def run_bulk(paths: list[Path], model: str, ollama_url: str, *, audit_all: bool = False, limit: int | None = None,
             log=lambda *_: None, progress=lambda done, total, loc: None, cancelled=lambda: False):  # fmt: skip
    """Split every input into pieces, audit them, return (summary, piece results, findings).

    Identical pieces (repeated log blocks, copied clauses) are audited once and the result reused.
    """
    pieces, skipped_files = collect_pieces(paths)
    for s in skipped_files:
        log(f"  - skipped {s['file']}: {s['reason']}")
    cache: dict[str, tuple] = {}
    stopped = False
    todo = [p for p in pieces if audit_all or suspicious(p)]
    if limit:
        todo = todo[:limit]
    log(f"{len(pieces)} pieces from {len({p.source for p in pieces})} file(s); auditing {len(todo)}"
        f"{'' if audit_all else ' (pre-filter skipped the rest: no PII, no risk words)'}")  # fmt: skip
    results: list[PieceResult] = []
    findings: list[Finding] = []
    todo_ids = {id(p) for p in todo}
    t_start = time.time()
    progress(0, len(todo), "")
    for p in pieces:
        lines = f"{p.start_line}-{p.end_line}"
        if id(p) not in todo_ids:
            results.append(PieceResult(p.source, p.page, lines, "skipped"))
            continue
        loc = f"{p.source}{f' p{p.page}' if p.page else ''}:{lines}"
        if stopped or cancelled():
            stopped = True
            results.append(PieceResult(p.source, p.page, lines, "cancelled"))
            continue
        key = " ".join(p.text.split())
        try:
            if key in cache:
                report, secs = cache[key][0], 0.0
            else:
                report, secs = audit(p.text, model, ollama_url)
                cache[key] = (report,)
        except Exception as e:  # keep going: one bad piece must not stop a repo scan
            results.append(PieceResult(p.source, p.page, lines, "error", error=f"{type(e).__name__}: {e}"[:300]))
            log(f"  ! {loc}: {type(e).__name__}")
        else:
            vs = [v.model_dump() for v in report.violations]
            results.append(PieceResult(p.source, p.page, lines, "audited", report.doc_type, report.is_compliant,
                                       len(scan_pii(p.text)), round(secs, 1), None, report.redacted_text, vs))  # fmt: skip
            for v in report.violations:
                findings.append(Finding(p.source, p.page, lines, v.rule_id, v.severity, v.evidence_quote, v.suggested_redline))
            log(f"  [{sum(r.status != 'skipped' for r in results)}/{len(todo)}] {loc}  ->  "
                f"{', '.join(v['rule_id'] for v in vs) or 'ok'}  ({secs:.0f}s)")  # fmt: skip
        progress(sum(r.status not in ("skipped",) for r in results), len(todo), loc)
    summary = {
        "cancelled": stopped,
        "skipped_files": skipped_files,
        "pieces_cancelled": sum(r.status == "cancelled" for r in results),
        "duplicates_reused": sum(r.status == "audited" and r.seconds == 0.0 for r in results),
        "inputs": [str(x) for x in paths],
        "files": len({p.source for p in pieces}),
        "pieces_total": len(pieces),
        "pieces_audited": sum(r.status == "audited" for r in results),
        "pieces_skipped": sum(r.status == "skipped" for r in results),
        "pieces_error": sum(r.status == "error" for r in results),
        "violations": len(findings),
        "by_rule": dict(Counter(f.rule_id for f in findings).most_common()),
        "by_severity": dict(Counter(f.severity for f in findings).most_common()),
        "files_with_violations": sorted({f.source for f in findings}),
        "seconds": round(time.time() - t_start, 1),
    }
    return summary, results, findings


def findings_csv(findings: list[Finding]) -> str:
    import io

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(Finding.__dataclass_fields__))
    w.writeheader()
    w.writerows(asdict(f) for f in findings)
    return buf.getvalue()


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+", help="files (.pdf, .txt, .log, code, config) and/or folders / repos")
    ap.add_argument("--out", default="audit_report", help="output prefix (writes .json and .csv)")
    ap.add_argument("--all", action="store_true", help="audit every piece (default: skip pieces with no PII or risk words)")
    ap.add_argument("--limit", type=int, help="audit at most N pieces (quick look)")
    ap.add_argument("--model", default="auditguard-adapt")
    ap.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    args = ap.parse_args()

    for raw in args.paths:
        if not Path(raw).exists():
            ap.error(f"{raw} not found")
    summary, results, findings = run_bulk([Path(x) for x in args.paths], args.model, args.ollama_url,
                                          audit_all=args.all, limit=args.limit, log=print)  # fmt: skip

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".json").write_text(json.dumps({"summary": summary, "pieces": [asdict(r) for r in results]},
                                                   indent=2, ensure_ascii=False), encoding="utf-8")  # fmt: skip
    out.with_suffix(".csv").write_text(findings_csv(findings), encoding="utf-8-sig")

    print(f"\n{summary['violations']} violation(s) in {len(summary['files_with_violations'])} file(s); "
          f"{summary['pieces_audited']} pieces audited, {summary['pieces_skipped']} skipped, "
          f"{summary['pieces_error']} errors, {summary['seconds']:.0f}s")  # fmt: skip
    for rule, n in summary["by_rule"].items():
        print(f"  {rule}: {n}")
    print(f"report -> {out.with_suffix('.json')} and {out.with_suffix('.csv')} (evidence is redacted; raw text is not stored)")


if __name__ == "__main__":
    main()
