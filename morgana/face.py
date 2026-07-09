"""The face — Sukesh's own MORGANA HUD design, driven by the real assistant.

The design (built with Claude design, extracted from the bundled Morgana.html
into design-src/) is served verbatim with two tiny additive patches applied
in memory at startup:

  1. `window.__morgana = this;` inside componentDidMount — exposes the React
     component so voice turns can flow into its chat log and orb.
  2. A bridge <script> before </body> that:
       - redefines window.claude.complete to POST /chat — typing in the
         design's console talks to the REAL brain (tools, memory, gate);
       - subscribes to /events (SSE) so spoken conversations and heartbeat
         notices appear in the design's log and animate its orb.

The design's own code is never modified on disk. If the design is missing,
we fall back to the built-in face.html. The face is decoration, never a
dependency — Morgana runs fine with no browser open.

Events:
    {"type": "state", "value": "standby"|"listening"|"thinking"|"speaking"}
    {"type": "user", "text": ...}       — what Morgana heard/was told
    {"type": "delta", "text": ...}      — streamed piece of her reply
    {"type": "reply_done"}              — reply finished
    {"type": "notice", "text": ...}     — heartbeat notices
"""

import json
import queue
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable

from .config import PROJECT_ROOT

DESIGN_DIR = PROJECT_ROOT / "design-src"

_clients: list[queue.Queue] = []
_lock = threading.Lock()
_started = False
_index: bytes = b""
_chat_handler: Callable[[str], str] | None = None
_metrics_handler: Callable[[], dict] | None = None

_MIME = {
    ".js": "text/javascript",
    ".css": "text/css",
    ".woff2": "font/woff2",
    ".html": "text/html; charset=utf-8",
}

_MOUNT_HOOK = "componentDidMount() {"

_BRIDGE = """
<script>
(function () {
  // ---- typed input in the design's console -> the real Morgana brain ----
  window.claude = window.claude || {};
  window.claude.complete = function (prompt) {
    var m = prompt.match(/\\n\\nUser: ([\\s\\S]*?)\\n\\nMORGANA:\\s*$/);
    var text = m ? m[1] : prompt;
    return fetch("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: text })
    }).then(function (r) {
      if (!r.ok) throw new Error("chat " + r.status);
      return r.json();
    }).then(function (d) { return d.reply; });
  };

  // ---- voice turns & notices -> the design's chat log and orb ----
  function whenMounted(fn) {
    if (window.__morgana) return fn(window.__morgana);
    var t = setInterval(function () {
      if (window.__morgana) { clearInterval(t); fn(window.__morgana); }
    }, 200);
  }
  whenMounted(function (M) {
    var buf = "";

    // ---- live usage rows appended to CORE DIAGNOSTICS ----
    function fmtK(n) {
      return n >= 1000 ? (n / 1000).toFixed(1) + "K" : String(n);
    }
    function pct(part, whole) {
      if (!whole) return "0%";
      return Math.min(99, Math.round((part / whole) * 100)) + "%";
    }
    function pollMetrics() {
      fetch("/metrics").then(function (r) { return r.json(); }).then(function (d) {
        if (d.error || d.tokens === undefined) return;
        var rows = [
          { label: "AI TOKENS", val: fmtK(d.tokens), w: pct(d.tokens, d.token_scale) },
          { label: "AI COST EQ", val: "$" + d.cost.toFixed(2), w: pct(d.cost, d.cost_scale) }
        ];
        if (d.tts_limit) {
          rows.push({
            label: "VOICE QUOTA",
            val: fmtK(d.tts_used) + "/" + fmtK(d.tts_limit),
            w: pct(d.tts_used, d.tts_limit)
          });
        }
        if (d.stt_balance !== undefined) {
          rows.push({ label: "STT CREDIT", val: "$" + d.stt_balance.toFixed(0), w: "99%" });
        }
        M.setState(function (s) {
          return { metrics: s.metrics.slice(0, 5).concat(rows) };
        });
      }).catch(function () {});
    }
    pollMetrics();
    setInterval(pollMetrics, 10000);

    function connect() {
      var es = new EventSource("/events");
      es.onmessage = function (e) {
        var ev = JSON.parse(e.data);
        if (ev.type === "user") {
          buf = "";
          M.setState(function (s) {
            return { raw: s.raw.concat([{ role: "user", text: ev.text }]), thinking: true };
          });
          M._active = true;
        } else if (ev.type === "delta") {
          buf += ev.text;
        } else if (ev.type === "reply_done") {
          if (buf) { M._active = false; M._reveal(buf); buf = ""; }
        } else if (ev.type === "state") {
          if (ev.value === "listening" || ev.value === "thinking") {
            M._active = true;
            M.setState({ thinking: true });
          } else if (ev.value === "standby") {
            M._active = false;
            M.setState({ thinking: false });
          }
        } else if (ev.type === "notice") {
          M.setState(function (s) {
            return { raw: s.raw.concat([{ role: "sys", text: ev.text }]) };
          });
        }
      };
      es.onerror = function () { es.close(); setTimeout(connect, 2000); };
    }
    connect();
  });
})();
</script>
"""


def _build_index() -> bytes:
    """Load the design shell and apply the two additive patches in memory."""
    shell_path = DESIGN_DIR / "shell.html"
    if not shell_path.exists():
        # Fall back to the built-in minimal face.
        return (Path(__file__).parent / "face.html").read_bytes()
    shell = shell_path.read_text(encoding="utf-8")
    if _MOUNT_HOOK in shell:
        shell = shell.replace(
            _MOUNT_HOOK, _MOUNT_HOOK + "\n    window.__morgana = this;", 1
        )
    if "</body>" in shell:
        shell = shell.replace("</body>", _BRIDGE + "</body>")
    else:
        shell += _BRIDGE
    return shell.encode("utf-8")


def emit(event: dict) -> None:
    if not _started:
        return
    data = json.dumps(event, ensure_ascii=False)
    with _lock:
        for q in list(_clients):
            q.put(data)


def set_chat_handler(handler: Callable[[str], str]) -> None:
    """Register the function that turns typed UI text into a Morgana reply."""
    global _chat_handler
    _chat_handler = handler


def set_metrics_handler(handler: Callable[[], dict]) -> None:
    """Register the function that supplies live usage numbers for the panel."""
    global _metrics_handler
    _metrics_handler = handler


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args) -> None:  # keep the console clean
        pass

    def _send(self, code: int, content_type: str, body: bytes) -> None:
        try:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass  # client gave up mid-response — never worth a traceback

    def do_GET(self) -> None:  # noqa: N802 — http.server API
        if self.path in ("/", "/index.html"):
            self._send(200, "text/html; charset=utf-8", _index)
            return
        if self.path == "/events":
            self._stream_events()
            return
        if self.path == "/metrics":
            if _metrics_handler is None:
                self._send(503, "text/plain", b"no metrics attached")
                return
            try:
                body = json.dumps(_metrics_handler()).encode("utf-8")
            except Exception as e:  # noqa: BLE001 — panel data must never crash the face
                body = json.dumps({"error": str(e)}).encode("utf-8")
            self._send(200, "application/json", body)
            return
        # Design assets referenced by bare uuid (runtime js, fonts).
        name = self.path.lstrip("/")
        if name and "/" not in name and ".." not in name:
            for suffix in (".js", ".woff2", ".css", ".html", ""):
                candidate = DESIGN_DIR / f"{name}{suffix}"
                if candidate.is_file():
                    mime = _MIME.get(candidate.suffix, "application/octet-stream")
                    self._send(200, mime, candidate.read_bytes())
                    return
        self._send(404, "text/plain", b"not found")

    def do_POST(self) -> None:  # noqa: N802 — http.server API
        if self.path != "/chat":
            self._send(404, "text/plain", b"not found")
            return
        if _chat_handler is None:
            self._send(503, "text/plain", b"no brain attached")
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            text = json.loads(self.rfile.read(length)).get("text", "").strip()
        except (ValueError, json.JSONDecodeError):
            self._send(400, "text/plain", b"bad request")
            return
        if not text:
            self._send(400, "text/plain", b"empty")
            return
        try:
            reply = _chat_handler(text)
        except Exception as e:  # noqa: BLE001 — surface as a reply, never a crash
            reply = f"I hit a problem, sir: {e}"
        body = json.dumps({"reply": reply}, ensure_ascii=False).encode("utf-8")
        self._send(200, "application/json", body)

    def _stream_events(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        q: queue.Queue = queue.Queue()
        with _lock:
            _clients.append(q)
        try:
            while True:
                try:
                    data = q.get(timeout=15)
                    self.wfile.write(f"data: {data}\n\n".encode())
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")  # keep-alive
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass  # tab closed — fine
        finally:
            with _lock:
                if q in _clients:
                    _clients.remove(q)


def start(config: dict) -> str | None:
    """Start the face server; returns its URL (or None if disabled/failed)."""
    global _started, _index
    face_cfg = config.get("face", {})
    if not face_cfg.get("enabled", False):
        return None
    _index = _build_index()
    port = int(face_cfg.get("port", 7770))
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    except OSError as e:
        # Port already taken almost always means another Morgana is already
        # running (e.g. an auto-start instance, or a leftover process). Warn
        # loudly — a silent skip here would let THIS instance run "faceless"
        # while the OLD one keeps serving stale replies on the same port.
        print(
            f"\n[face] ⚠ Port {port} is already in use — another Morgana is "
            f"probably still running.\n"
            f"       This instance will run without its face/chat page. If the "
            f"page shows stale answers, close the other Morgana (or reboot), "
            f"then start one fresh.\n       ({e})\n"
        )
        return None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    _started = True
    url = f"http://127.0.0.1:{port}"
    if face_cfg.get("auto_open", True):
        webbrowser.open(url)
    return url
