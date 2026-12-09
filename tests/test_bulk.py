"""audit_bulk: splitting, file handling and the run loop, with the model call faked (no Ollama needed)."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

import audit_bulk
from schema import AuditReport

CONTRACT = """MASTER SERVICES AGREEMENT

1. Definitions
1.1 "Services" means the hosted software described in Schedule A and any related support provided by Vendor.

2. Data Location
2.1 Vendor may store and process Customer Personal Data in any country where Vendor operates, at its sole discretion.

3. Liability
3.1 Vendor's total liability shall not exceed INR 25,000, including for any personal data breach.
"""


def _report(text: str) -> AuditReport:
    return AuditReport(doc_type="contract_clause", redacted_text=text, is_compliant=True, violations=[])


def _docx(path: Path, paragraphs: list[str]) -> None:
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f'<w:document xmlns:w="{ns}"><w:body>{body}</w:body></w:document>')


def test_split_clauses_one_clause_per_piece() -> None:
    pieces = audit_bulk.split_clauses("c.txt", CONTRACT)
    texts = [p.text for p in pieces]
    assert any("any country" in t and "Liability" not in t for t in texts)
    assert any("INR 25,000" in t for t in texts)
    assert all(len(t) <= audit_bulk.CHUNK_CHARS * 1.5 for t in texts)


def test_split_lines_respects_chunk_size_and_line_numbers() -> None:
    log = "\n".join(f"2026-03-02T10:14:{i % 60:02d}Z INFO request id={i} ok" for i in range(400))
    pieces = audit_bulk.split_lines("app.log", log)
    assert len(pieces) > 1
    assert all(len(p.text) <= audit_bulk.CHUNK_CHARS for p in pieces)
    assert pieces[0].start_line == 1 and pieces[-1].end_line == 400
    assert all(a.end_line + 1 == b.start_line for a, b in zip(pieces, pieces[1:]))


def test_docx_is_read(tmp_path: Path) -> None:
    f = tmp_path / "contract.docx"
    _docx(f, ["2. Data Location", "2.1 Vendor may store Customer Personal Data in any country.", "3. Other"])
    pieces = audit_bulk.pieces_for(f, f)
    assert any("any country" in p.text for p in pieces)


def test_broken_files_are_skipped_not_fatal(tmp_path: Path) -> None:
    (tmp_path / "broken.pdf").write_bytes(b"%PDF-1.4 this is not really a pdf")
    (tmp_path / "broken.docx").write_bytes(b"not a zip")
    (tmp_path / "data.bin.log").write_bytes(b"abc\x00def")
    (tmp_path / "sheet.xlsx").write_bytes(b"PK")
    (tmp_path / "photo.gif").write_bytes(b"GIF89a")
    (tmp_path / "ok.log").write_text("2026-03-02T10:14:09Z DEBUG password=hunter2\n", encoding="utf-8")
    pieces, skipped = audit_bulk.collect_pieces([tmp_path])
    reasons = {s["file"]: s["reason"] for s in skipped}
    assert [p.source for p in pieces] == ["ok.log"]
    assert reasons["broken.pdf"].startswith("could not read")
    assert reasons["broken.docx"].startswith("could not read")
    assert reasons["data.bin.log"] == "binary file"
    assert "save it as PDF" in reasons["sheet.xlsx"]
    assert "photo.gif" not in reasons  # ordinary non-documents are ignored quietly


def test_too_large_text_file_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(audit_bulk, "MAX_FILE_BYTES", 10)
    (tmp_path / "big.log").write_text("x" * 100, encoding="utf-8")
    _, skipped = audit_bulk.collect_pieces([tmp_path])
    assert skipped and skipped[0]["reason"].startswith("too large")


def test_run_bulk_reuses_duplicates_and_can_stop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def fake_audit(text: str, model: str, url: str) -> tuple[AuditReport, float]:
        calls.append(text)
        return _report(text), 1.0

    monkeypatch.setattr(audit_bulk, "audit", fake_audit)
    block = "\n".join(f"2026-03-02T10:14:09Z DEBUG retry password=hunter{i}x" for i in range(40))
    for name in ("a.log", "b.log", "c.log"):  # three identical files -> audited once each piece
        (tmp_path / name).write_text(block, encoding="utf-8")
    summary, results, _ = audit_bulk.run_bulk([tmp_path], "m", "u")
    per_file = len(audit_bulk.split_lines("a.log", block))
    assert len(calls) == per_file
    assert summary["duplicates_reused"] == 2 * per_file
    assert summary["pieces_audited"] == 3 * per_file and not summary["cancelled"]

    calls.clear()
    summary, results, _ = audit_bulk.run_bulk([tmp_path], "m", "u", cancelled=lambda: len(calls) >= 1)
    assert summary["cancelled"] and summary["pieces_cancelled"] > 0
    assert len(calls) == 1


def test_bad_piece_does_not_stop_the_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def flaky(text: str, model: str, url: str) -> tuple[AuditReport, float]:
        if "BOOM" in text:
            raise ValueError("invalid JSON from model")
        return _report(text), 1.0

    monkeypatch.setattr(audit_bulk, "audit", flaky)
    (tmp_path / "a.log").write_text("2026-03-02T10:14:09Z token=BOOM\n", encoding="utf-8")
    (tmp_path / "b.log").write_text("2026-03-02T10:14:09Z token=fine\n", encoding="utf-8")
    summary, _, _ = audit_bulk.run_bulk([tmp_path], "m", "u")
    assert summary["pieces_error"] == 1 and summary["pieces_audited"] == 1
