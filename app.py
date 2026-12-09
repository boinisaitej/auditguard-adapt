#!/usr/bin/env python3
"""Local web app for AuditGuard-Adapt: paste a contract clause or log, get the audit. Fully offline.

    python app.py            # then open http://localhost:7860

Paste one document, or upload files / a whole folder (PDF, text, logs, code, config): uploads are split into
model-sized pieces by audit_bulk.run_bulk, audited, and summarised with a CSV download. Uploaded files are
written to a temporary folder and deleted as soon as the audit ends.

Needs `ollama serve` with the `auditguard-adapt` model (see README). Standard library only.
"""

from __future__ import annotations

import argparse
import base64
import json
import tempfile
import threading
import uuid
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from audit import DEMOS, audit
from audit_bulk import findings_csv, run_bulk

MAX_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_UPLOAD_FILES = 500
JOBS: dict[str, dict] = {}

PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>AuditGuard-Adapt</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  :root { --bg:#0f172a; --panel:#1e293b; --text:#e2e8f0; --muted:#94a3b8; --accent:#38bdf8;
          --crit:#f87171; --high:#fb923c; --med:#facc15; --low:#4ade80; }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--text); font:16px/1.5 "Segoe UI", system-ui, sans-serif; }
  header { padding:22px 32px; border-bottom:1px solid var(--panel); }
  header h1 { margin:0; font-size:24px; } header p { margin:4px 0 0; color:var(--muted); }
  main { display:grid; grid-template-columns:1fr 1fr; gap:24px; padding:24px 32px; }
  @media (max-width: 1000px) { main { grid-template-columns:1fr; } }
  .card { background:var(--panel); border-radius:14px; padding:20px; }
  textarea { width:100%; min-height:320px; background:var(--bg); color:var(--text); border:1px solid #334155;
             border-radius:10px; padding:12px; font:14px/1.45 Consolas, monospace; resize:vertical; }
  .row { display:flex; gap:10px; flex-wrap:wrap; margin-top:12px; align-items:center; }
  button { background:var(--accent); color:#0f172a; border:0; border-radius:10px; padding:10px 20px;
           font-weight:600; font-size:15px; cursor:pointer; }
  button.ghost { background:transparent; color:var(--accent); border:1px solid var(--accent); }
  button:disabled { opacity:.5; cursor:wait; }
  h2 { font-size:15px; text-transform:uppercase; letter-spacing:1px; color:var(--accent); margin:0 0 10px; }
  pre { white-space:pre-wrap; word-break:break-word; background:var(--bg); border-radius:10px; padding:12px;
        font:13.5px/1.5 Consolas, monospace; margin:0; }
  .tag { background:#334155; color:var(--accent); border-radius:4px; padding:0 3px; }
  .verdict { font-size:20px; font-weight:700; margin-bottom:14px; }
  .ok { color:var(--low); } .bad { color:var(--crit); }
  .v { border-left:4px solid var(--muted); padding:8px 12px; margin:10px 0; background:var(--bg); border-radius:0 10px 10px 0; }
  .v b { margin-right:8px; } .sev { font-size:12px; font-weight:700; border-radius:6px; padding:2px 8px; color:#0f172a; }
  .CRITICAL { background:var(--crit); } .HIGH { background:var(--high); } .MEDIUM { background:var(--med); } .LOW { background:var(--low); }
  .q { color:var(--muted); margin-top:4px; } .muted { color:var(--muted); }
  details { margin-top:14px; } summary { cursor:pointer; color:var(--muted); }
  .wide { grid-column:1 / -1; }
  .drop { border:2px dashed #334155; border-radius:12px; padding:18px; text-align:center; color:var(--muted); }
  .drop.over { border-color:var(--accent); color:var(--text); }
  input[type=file] { display:none; }
  label.btn { background:transparent; color:var(--accent); border:1px solid var(--accent); border-radius:10px;
              padding:9px 18px; font-weight:600; font-size:15px; cursor:pointer; }
  .bar { height:10px; background:var(--bg); border-radius:6px; overflow:hidden; margin:10px 0; }
  .bar > div { height:100%; background:var(--accent); width:0; transition:width .4s; }
  table { width:100%; border-collapse:collapse; font-size:14px; margin-top:10px; }
  th, td { text-align:left; padding:7px 8px; border-bottom:1px solid #334155; vertical-align:top; }
  th { color:var(--muted); font-weight:600; } td code { font-size:13px; }
  .chips span { display:inline-block; background:var(--bg); border-radius:8px; padding:4px 10px; margin:4px 6px 0 0; }
</style></head><body>
<header><h1>AuditGuard-Adapt</h1>
<p>Offline DPDP / SLA / security auditor · Qwen3.5-4B fine-tuned with Adaption · __TAGLINE__</p>__BANNER__</header>
<main>
  <section class="card">
    <h2>Document</h2>
    <textarea id="doc" placeholder="Paste a contract clause or an incident log..."></textarea>
    <div class="row">
      <button id="go">Audit</button>
      <span class="muted">Examples:</span>
      __DEMO_BUTTONS__
    </div>
  </section>
  <section class="card" id="out"><h2>Report</h2><p class="muted">Results appear here. All data shown in the examples is synthetic.</p></section>
  <section class="card wide">
    <h2>Files &amp; folders</h2>
    <div class="drop" id="drop">Drop files here, or choose: PDF (with a text layer), Word .docx, .txt, .log, .md, code and config files, or a whole folder / repo.
      <div class="row" style="justify-content:center">
        <label class="btn">Choose files<input type="file" id="files" multiple></label>
        <label class="btn">Choose folder<input type="file" id="folder" webkitdirectory></label>
        <button id="bulk" disabled>Audit files</button>
        <button id="stop" class="ghost" style="display:none">Stop</button>
      </div>
      <div id="picked" class="muted" style="margin-top:8px">No files chosen.</div>
    </div>
    <div id="bulkout"></div>
  </section>
</main>
<script>
const DEMOS = __DEMOS__;
const $ = (id) => document.getElementById(id);
const esc = (s) => s.replace(/[&<>]/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;"}[c]));
const tags = (s) => esc(s).replace(/\[[A-Z_]+_REDACTED\]/g, (m) => `<span class="tag">${m}</span>`);
document.querySelectorAll("[data-demo]").forEach((b) => b.onclick = () => { $("doc").value = DEMOS[b.dataset.demo]; });
$("go").onclick = async () => {
  const doc = $("doc").value.trim(); if (!doc) return;
  $("go").disabled = true; $("go").textContent = "Auditing...";
  $("out").innerHTML = '<h2>Report</h2><p class="muted">The model is reading the document (10-30 s on a laptop GPU, 1-3 min on the free public demo)...</p>';
  try {
    const r = await fetch("/audit", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({document: doc})});
    const d = await r.json();
    if (!r.ok) throw new Error(d.error || r.statusText);
    const rep = d.report;
    const vs = rep.violations.map((v) => `<div class="v"><b>${v.rule_id}</b><span class="sev ${v.severity}">${v.severity}</span>
        <div class="q">Evidence: <code>${tags(v.evidence_quote)}</code></div>
        <div class="q">Fix: ${esc(v.suggested_redline)}</div></div>`).join("");
    $("out").innerHTML = `<h2>Report · ${d.seconds.toFixed(1)} s · schema-valid</h2>
      <div class="verdict ${rep.is_compliant ? "ok" : "bad"}">${rep.is_compliant ? "Compliant with the 10-rule rulebook" : rep.violations.length + " violation(s) found"}</div>
      ${vs}<h2 style="margin-top:18px">Redacted text</h2><pre>${tags(rep.redacted_text)}</pre>
      <details><summary>Raw JSON</summary><pre>${esc(JSON.stringify(rep, null, 2))}</pre></details>`;
  } catch (e) {
    $("out").innerHTML = `<h2>Report</h2><p class="bad">Error: ${esc(String(e.message || e))}</p><p class="muted">Is Ollama running with the auditguard-adapt model?</p>`;
  } finally { $("go").disabled = false; $("go").textContent = "Audit"; }
};

// ---------- files & folders ----------
let picked = [];
const SKIP = /(^|\/)(\.git|node_modules|\.venv|venv|__pycache__|dist|build)\//;
function setPicked(list) {
  picked = [...list].filter((f) => !SKIP.test(f.webkitRelativePath || f.name));
  const mb = picked.reduce((s, f) => s + f.size, 0) / 1048576;
  $("picked").textContent = picked.length ? `${picked.length} file(s), ${mb.toFixed(1)} MB selected` : "No files chosen.";
  $("bulk").disabled = !picked.length;
}
$("files").onchange = (e) => setPicked(e.target.files);
$("folder").onchange = (e) => setPicked(e.target.files);
const drop = $("drop");
drop.ondragover = (e) => { e.preventDefault(); drop.classList.add("over"); };
drop.ondragleave = () => drop.classList.remove("over");
drop.ondrop = (e) => { e.preventDefault(); drop.classList.remove("over"); setPicked(e.dataTransfer.files); };
const b64 = (buf) => { let s = ""; const a = new Uint8Array(buf); for (let i = 0; i < a.length; i += 32768) s += String.fromCharCode(...a.subarray(i, i + 32768)); return btoa(s); };
$("bulk").onclick = async () => {
  $("bulk").disabled = true;
  const out = $("bulkout");
  out.innerHTML = '<p class="muted">Uploading to this machine\'s local server...</p>';
  try {
    const files = [];
    for (const f of picked) files.push({path: f.webkitRelativePath || f.name, data: b64(await f.arrayBuffer())});
    const r = await fetch("/bulk", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({files})});
    const d = await r.json(); if (!r.ok) throw new Error(d.error || r.statusText);
    $("stop").style.display = ""; $("stop").onclick = () => { fetch("/job/" + d.job + "/cancel", {method: "POST"}); $("stop").textContent = "Stopping..."; };
    try { await poll(d.job); } finally { $("stop").style.display = "none"; $("stop").textContent = "Stop"; }
  } catch (e) {
    out.innerHTML = `<p class="bad">Error: ${esc(String(e.message || e))}</p>`;
  } finally { $("bulk").disabled = !picked.length; }
};
async function poll(job) {
  const out = $("bulkout");
  for (;;) {
    const d = await (await fetch("/job/" + job)).json();
    if (d.state === "error") throw new Error(d.error);
    if (d.state === "done") return showBulk(d, job);
    const pct = d.total ? Math.round(100 * d.done / d.total) : 0;
    out.innerHTML = `<p class="muted">${esc(d.message || "Splitting files into pieces...")}</p>
      <div class="bar"><div style="width:${pct}%"></div></div>
      <p class="muted">${d.done || 0} of ${d.total || "?"} pieces audited ${d.loc ? "· " + esc(d.loc) : ""}</p>`;
    await new Promise((res) => setTimeout(res, 1500));
  }
}
function showBulk(d, job) {
  const s = d.summary;
  const chips = Object.entries(s.by_rule).map(([k, v]) => `<span><b>${k}</b> × ${v}</span>`).join("") || "";
  const rows = d.findings.map((f) => `<tr><td>${esc(f.source)}</td><td>${f.page ?? ""}</td><td>${f.lines}</td>
      <td><b>${f.rule_id}</b></td><td><span class="sev ${f.severity}">${f.severity}</span></td>
      <td><code>${tags(f.evidence_quote)}</code></td><td>${esc(f.suggested_redline)}</td></tr>`).join("");
  const skipped = s.skipped_files.length ? `<details open><summary>${s.skipped_files.length} file(s) not audited</summary>
    <table><tr><th>File</th><th>Reason</th></tr>${s.skipped_files.map((x) => `<tr><td>${esc(x.file)}</td><td>${esc(x.reason)}</td></tr>`).join("")}</table></details>` : "";
  const note = s.cancelled ? `<p class="bad">Stopped early: ${s.pieces_cancelled} piece(s) not audited. Results below cover the audited part only.</p>` : "";
  $("bulkout").innerHTML = note + `
    <div class="verdict ${s.violations ? "bad" : "ok"}">${s.violations ? `${s.violations} violation(s) in ${s.files_with_violations.length} file(s)` : "No violations found"}</div>
    <p class="muted">${s.files} file(s) · ${s.pieces_total} pieces · ${s.pieces_audited} audited · ${s.pieces_skipped} skipped by the pre-filter (no PII, no risk words) · ${s.pieces_error} errors${s.duplicates_reused ? ` · ${s.duplicates_reused} duplicate(s) reused` : ""} · ${s.seconds.toFixed(0)} s</p>
    <div class="chips">${chips}</div>
    <div class="row"><a href="/job/${job}/csv" download="auditguard-report.csv"><button class="ghost">Download CSV</button></a>
      <a href="/job/${job}/json" download="auditguard-report.json"><button class="ghost">Download JSON</button></a></div>
    ${rows ? `<table><tr><th>File</th><th>Page</th><th>Lines</th><th>Rule</th><th>Severity</th><th>Evidence (redacted)</th><th>Fix</th></tr>${rows}</table>` : ""}${skipped}`;
}
</script></body></html>"""

EXTRA_DEMO = {
    "compliant clause (trap)": (
        "12.3 Personal data shall be processed only within India. Any transfer outside India requires the Customer's "
        "prior written approval and is limited to countries not restricted by the Central Government."
    )
}


def _run_job(job_id: str, tmp: tempfile.TemporaryDirectory, model: str, url: str) -> None:
    job = JOBS[job_id]

    def progress(done: int, total: int, loc: str) -> None:
        job.update(done=done, total=total, loc=loc)

    try:
        summary, results, findings = run_bulk([Path(tmp.name)], model, url, progress=progress,
                                              cancelled=lambda: job.get("cancel", False),
                                              log=lambda m: job.update(message=m) if "pieces from" in m else None)  # fmt: skip
        summary["inputs"] = ["(uploaded files)"]
        job.update(state="done", summary=summary, findings=[asdict(f) for f in findings],
                   pieces=[asdict(r) for r in results], csv=findings_csv(findings))  # fmt: skip
    except Exception as e:  # report to the page instead of dying silently
        job.update(state="error", error=f"{type(e).__name__}: {e}"[:500])
    finally:
        tmp.cleanup()  # uploaded files never outlive the audit


def make_handler(model: str, url: str, public: bool = False) -> type[BaseHTTPRequestHandler]:
    demos = {**DEMOS, **EXTRA_DEMO}
    buttons = "".join(f'<button class="ghost" data-demo="{k}">{k.split(" (")[0].title()}</button>' for k in demos)
    banner = (
        '<p style="margin-top:10px;color:#facc15">Public demo on a free 2-CPU server: an audit takes about 1-3 minutes. '
        'Use the examples or synthetic text only; do not paste real personal data. For private, fast use run it locally: '
        '<a style="color:#38bdf8" href="https://github.com/boinisaitej/auditguard-adapt">github.com/boinisaitej/auditguard-adapt</a></p>'
        if public else ""
    )
    tagline = "public demo" if public else "nothing leaves this machine"
    page = (PAGE.replace("__DEMOS__", json.dumps(demos)).replace("__DEMO_BUTTONS__", buttons)
            .replace("__BANNER__", banner).replace("__TAGLINE__", tagline).encode("utf-8"))  # fmt: skip
    max_chars = 6000 if public else 20000

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj: object) -> None:
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json")

        def do_GET(self) -> None:  # noqa: N802
            if self.path.startswith("/job/"):
                parts = self.path.split("/")
                job = JOBS.get(parts[2]) if len(parts) > 2 else None
                if job is None:
                    return self._json(404, {"error": "unknown job"})
                if len(parts) == 4 and parts[3] == "csv" and job["state"] == "done":
                    return self._send(200, job["csv"].encode("utf-8-sig"), "text/csv; charset=utf-8")
                if len(parts) == 4 and parts[3] == "json" and job["state"] == "done":
                    body = {"summary": job["summary"], "pieces": job["pieces"]}
                    return self._send(200, json.dumps(body, indent=2, ensure_ascii=False).encode("utf-8"), "application/json")
                return self._json(200, {k: v for k, v in job.items() if k not in ("csv", "pieces", "cancel")})
            self._send(200, page, "text/html; charset=utf-8")

        def do_POST(self) -> None:  # noqa: N802
            if self.path == "/bulk":
                return self._bulk()
            if self.path.startswith("/job/") and self.path.endswith("/cancel"):
                job = JOBS.get(self.path.split("/")[2])
                if job is not None:
                    job["cancel"] = True
                return self._json(200, {"ok": job is not None})
            if self.path != "/audit":
                return self._send(404, b"{}", "application/json")
            try:
                doc = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))["document"]
                report, secs = audit(doc[:max_chars], model, url)
                body = {"report": report.model_dump(), "seconds": secs}
                self._send(200, json.dumps(body).encode(), "application/json")
            except Exception as e:  # surface model/schema errors to the page
                self._send(500, json.dumps({"error": f"{type(e).__name__}: {e}"[:500]}).encode(), "application/json")

        def _bulk(self) -> None:
            size = int(self.headers.get("Content-Length", 0))
            if size > MAX_UPLOAD_BYTES * 4 // 3 + 65536:
                return self._json(413, {"error": f"upload too large (limit {MAX_UPLOAD_BYTES // 1048576} MB); use audit_bulk.py for big repos"})
            try:
                files = json.loads(self.rfile.read(size))["files"]
            except Exception:
                return self._json(400, {"error": "bad upload"})
            if not files or len(files) > MAX_UPLOAD_FILES:
                return self._json(400, {"error": f"choose 1-{MAX_UPLOAD_FILES} files; use audit_bulk.py for bigger repos"})
            tmp = tempfile.TemporaryDirectory(prefix="auditguard-")
            root = Path(tmp.name)
            for f in files:
                parts = [x for x in str(f.get("path", "")).replace("\\", "/").split("/") if x not in ("", ".", "..")]
                if not parts:
                    continue
                dest = root.joinpath(*parts)
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(base64.b64decode(f.get("data", "")))
            job_id = uuid.uuid4().hex[:12]
            JOBS[job_id] = {"state": "running", "done": 0, "total": 0, "loc": "", "message": ""}
            threading.Thread(target=_run_job, args=(job_id, tmp, model, url), daemon=True).start()
            self._json(200, {"job": job_id})

        def log_message(self, fmt: str, *args: object) -> None:
            pass

    return Handler


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=7860)
    ap.add_argument("--model", default="auditguard-adapt")
    ap.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    ap.add_argument("--host", default="127.0.0.1", help="127.0.0.1 = this machine only (default); 0.0.0.0 inside a container")
    ap.add_argument("--public", action="store_true", help="hosted demo: show a do-not-paste-real-data banner, shorter input limit")
    args = ap.parse_args()
    # default: bind to localhost only, so documents never leave this machine
    server = ThreadingHTTPServer((args.host, args.port), make_handler(args.model, args.ollama_url, args.public))
    print(f"AuditGuard-Adapt running at http://localhost:{args.port}  (Ctrl+C to stop)", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
