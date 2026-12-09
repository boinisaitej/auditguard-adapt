#!/usr/bin/env python3
"""Record a real screen capture of the web app auditing an uploaded folder (for the LinkedIn demo video).

    python app.py                      # in another terminal (needs Ollama + auditguard-adapt)
    python video/record_demo.py        # -> video/build/demo/recording.mp4 + timeline.json

Drives the installed Microsoft Edge with Playwright, so nothing is downloaded. The uploaded folder is built
from the synthetic samples in examples/ (no real personal data).
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "video" / "build" / "demo"
INPUT = OUT / "client-audit"
URL = "http://127.0.0.1:7860"

CURSOR_JS = """
window.addEventListener('DOMContentLoaded', () => {
  const c = document.createElement('div');
  c.innerHTML = '<svg width="28" height="28" viewBox="0 0 24 24"><path d="M4 2l16 10-7 1.5L16 21l-3 1.2-3-7.4L4 19z" fill="white" stroke="black" stroke-width="1.4"/></svg>';
  Object.assign(c.style, {position:'fixed', left:'0', top:'0', zIndex:99999, pointerEvents:'none', transition:'none'});
  document.body.appendChild(c);
  document.addEventListener('mousemove', e => { c.style.transform = `translate(${e.clientX-4}px, ${e.clientY-2}px)`; }, true);
  document.addEventListener('mousedown', e => {
    const r = document.createElement('div');
    Object.assign(r.style, {position:'fixed', left:(e.clientX-22)+'px', top:(e.clientY-22)+'px', width:'44px', height:'44px',
      borderRadius:'50%', border:'3px solid #38bdf8', zIndex:99998, pointerEvents:'none', transition:'all .5s ease-out'});
    document.body.appendChild(r);
    requestAnimationFrame(() => { r.style.transform = 'scale(1.8)'; r.style.opacity = '0'; });
    setTimeout(() => r.remove(), 600);
  }, true);
});
"""


def build_input() -> None:
    """A realistic 'client handover' folder, made only of synthetic data."""
    if INPUT.exists():
        shutil.rmtree(INPUT)
    (INPUT / "contracts").mkdir(parents=True)
    shutil.copy(ROOT / "examples" / "vendor_contract.pdf", INPUT / "contracts" / "vendor_contract.pdf")
    shutil.copytree(ROOT / "examples" / "sample_repo", INPUT / "payments-service")
    _docx(INPUT / "contracts" / "data_addendum.docx", [
        "DATA PROCESSING ADDENDUM",
        "4. Retention",
        "4.1 Vendor may retain Customer personal data indefinitely after termination and is not required to delete it on request.",
        "5. Security Contact",
        "5.1 Security questions may be sent to the Vendor security desk during business hours.",
    ])  # fmt: skip
    img = Image.new("RGB", (1240, 1754), "white")
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 34)
    except OSError:
        font = ImageFont.load_default()
    d.text((120, 160), "SIGNED SIGNATURE PAGE (scanned image, no text layer)", fill="black", font=font)
    img.save(INPUT / "contracts" / "signed_page_scan.pdf")
    (INPUT / "finance").mkdir()
    (INPUT / "finance" / "budget_2026.xlsx").write_bytes(b"PK\x03\x04 placeholder spreadsheet")


def _docx(path: Path, paragraphs: list[str]) -> None:
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml", f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{ns}"><w:body>{body}</w:body></w:document>')


class Recorder:
    """Screenshot-based capture: crisp 1920x1080 frames, nearly no CPU, so the model runs at normal speed.

    (A continuous browser screen recording competes with the model for the CPU and slowed a 2-minute audit to 18.)
    """

    def __init__(self, page, frames_dir: Path) -> None:
        self.page, self.dir, self.t0 = page, frames_dir, time.monotonic()
        self.frames: list[tuple[float, Path]] = []
        self.marks: dict[str, float] = {}
        self.pos = (640.0, 400.0)

    def now(self) -> float:
        return time.monotonic() - self.t0

    def snap(self) -> None:
        f = self.dir / f"{len(self.frames):05d}.jpg"
        self.page.screenshot(path=str(f), type="jpeg", quality=88)
        self.frames.append((self.now(), f))

    def mark(self, key: str) -> None:
        self.marks[key] = round(self.now(), 2)

    def hold(self, seconds: float, every: float = 0.12) -> None:
        end = self.now() + seconds
        while self.now() < end:
            self.snap()
            time.sleep(max(0.0, every - 0.05))

    def move(self, x: float, y: float, steps: int = 14) -> None:
        x0, y0 = self.pos
        for i in range(1, steps + 1):
            k = i / steps
            k = k * k * (3 - 2 * k)  # ease in-out
            self.page.mouse.move(x0 + (x - x0) * k, y0 + (y - y0) * k)
            self.snap()
        self.pos = (x, y)

    def glide(self, locator) -> None:
        box = locator.bounding_box()
        self.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        self.hold(0.3)

    def wait_for(self, selector: str, every: float, timeout: float) -> None:
        end = self.now() + timeout
        while self.now() < end:
            self.snap()
            if self.page.query_selector(selector):
                return
            time.sleep(every)
        raise TimeoutError(selector)

    def scroll(self, js: str, seconds: float = 1.2) -> None:
        self.page.evaluate(js)
        self.hold(seconds)

    def to_mp4(self, out: Path) -> None:
        import imageio_ffmpeg

        lst = self.dir / "frames.txt"
        lines = []
        for (t, f), nxt in zip(self.frames, self.frames[1:] + [(self.frames[-1][0] + 1.0, None)]):
            lines += [f"file '{f.name}'", f"duration {max(0.02, nxt[0] - t):.3f}"]
        lines.append(f"file '{self.frames[-1][1].name}'")
        lst.write_text("\n".join(lines) + "\n", encoding="utf-8")
        # relative names + cwd: ffmpeg's concat reader mis-parses '#' in absolute paths such as C:\#GIC\...
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst.name,
                        "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-crf", "18", "recording.mp4"], check=True, cwd=self.dir)  # fmt: skip
        shutil.move(str(self.dir / "recording.mp4"), str(out))


def main() -> None:
    build_input()
    frames_dir = OUT / "frames"
    if frames_dir.exists():
        shutil.rmtree(frames_dir)
    frames_dir.mkdir(parents=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True, args=[
            "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
            "--disable-backgrounding-occluded-windows"])  # fmt: skip
        ctx = browser.new_context(viewport={"width": 1280, "height": 720}, device_scale_factor=1.5, accept_downloads=True)
        ctx.add_init_script(CURSOR_JS)
        page = ctx.new_page()
        r = Recorder(page, frames_dir)
        page.goto(URL)
        page.mouse.move(*r.pos)
        r.hold(1.5)
        r.mark("page")

        # 1) one document: the incident-log example
        demo_btn = page.locator("button[data-demo]").first
        r.glide(demo_btn)
        demo_btn.click()
        r.hold(1.0)
        r.glide(page.locator("#go"))
        r.mark("single_click")
        page.click("#go")
        r.hold(0.6)
        r.wait_for("#out .verdict", every=0.4, timeout=300)
        r.mark("single_done")
        r.move(900, 330)
        r.hold(3.0)
        r.mark("single_end")

        # 2) upload a folder
        r.scroll("window.scrollTo({top: document.body.scrollHeight, behavior: 'smooth'})", 1.4)
        folder_btn = page.locator("label.btn").nth(1)
        r.glide(folder_btn)
        r.mark("choose_folder")
        with page.expect_file_chooser() as fc:
            folder_btn.click()
        fc.value.set_files(INPUT)
        r.hold(1.5)
        r.glide(page.locator("#bulk"))
        r.mark("bulk_click")
        page.click("#bulk")
        r.wait_for(".bar", every=0.2, timeout=120)
        r.scroll("window.scrollTo({top: document.body.scrollHeight, behavior: 'smooth'})", 1.0)
        r.mark("progress")
        r.move(1150, 250)
        while not page.query_selector("#bulkout .verdict"):
            page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            r.snap()
            time.sleep(1.5)
            if r.now() > 3600:
                raise TimeoutError("bulk audit")
        r.mark("bulk_done")
        r.hold(1.0)

        # 3) walk through the results
        r.scroll("document.querySelector('#bulkout').scrollIntoView({behavior:'smooth', block:'start'})", 2.5)
        r.mark("results")
        for _ in range(7):
            page.mouse.wheel(0, 240)
            r.hold(1.0)
        r.hold(1.5)
        r.mark("skipped")
        r.scroll("document.querySelector('#bulkout').scrollIntoView({behavior:'smooth', block:'start'})", 1.8)
        csv_btn = page.locator("#bulkout a[download] button").first
        r.glide(csv_btn)
        r.mark("download")
        with page.expect_download() as dl:
            csv_btn.click()
        dl.value.save_as(OUT / "auditguard-report.csv")
        r.hold(2.0)
        r.mark("end")
        job = page.locator("#bulkout a[download]").first.get_attribute("href").split("/")[2]
        summary = page.evaluate(f"fetch('/job/{job}').then(r => r.json())")
        ctx.close()
        browser.close()
    (OUT / "timeline.json").write_text(json.dumps({"marks": r.marks, "summary": summary.get("summary")}, indent=2), encoding="utf-8")
    r.to_mp4(OUT / "recording.mp4")
    print(json.dumps(r.marks, indent=2), f"\n{len(r.frames)} frames")
    s = summary.get("summary") or {}
    print({k: s.get(k) for k in ("files", "pieces_total", "pieces_audited", "violations", "by_rule", "seconds")})
    print("skipped:", s.get("skipped_files"))


if __name__ == "__main__":
    main()
