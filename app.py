#!/usr/bin/env python3
"""Local web app for AuditGuard-Adapt: paste a contract clause or log, get the audit. Fully offline.

    python app.py            # then open http://localhost:7860

Needs `ollama serve` with the `auditguard-adapt` model (see README). Standard library only.
"""

from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from audit import DEMOS, audit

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
</script></body></html>"""

EXTRA_DEMO = {
    "compliant clause (trap)": (
        "12.3 Personal data shall be processed only within India. Any transfer outside India requires the Customer's "
        "prior written approval and is limited to countries not restricted by the Central Government."
    )
}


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

        def do_GET(self) -> None:  # noqa: N802
            self._send(200, page, "text/html; charset=utf-8")

        def do_POST(self) -> None:  # noqa: N802
            if self.path != "/audit":
                return self._send(404, b"{}", "application/json")
            try:
                doc = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))["document"]
                report, secs = audit(doc[:max_chars], model, url)
                body = {"report": report.model_dump(), "seconds": secs}
                self._send(200, json.dumps(body).encode(), "application/json")
            except Exception as e:  # surface model/schema errors to the page
                self._send(500, json.dumps({"error": f"{type(e).__name__}: {e}"[:500]}).encode(), "application/json")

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
