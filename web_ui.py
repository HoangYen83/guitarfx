"""Pedal front-panel simulator + preset manager, served with the standard library.
Open http://<ip>:8000 in any browser on the same network."""
import json
import os
import threading
from urllib.parse import unquote

from guitarfx.audio_source import MAX_UPLOAD_BYTES
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))


def start_web(controller, port=8000, host="0.0.0.0", stats_fn=None, source=None, pedal=None):
    upload_lock = threading.Lock()
    with open(os.path.join(HERE, "static", "index.html"), encoding="utf-8") as f:
        page = f.read()

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code, body, ctype="application/json"):
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/":
                self._send(200, page, "text/html")
            elif self.path == "/api/state":
                s = controller.state()
                s["stats"] = stats_fn() if stats_fn else {}
                s["audio_source"] = source.state() if source else None
                s["gpio_mode"] = "mock pins" if pedal else "direct controller"
                s["mock_events"] = pedal.events if pedal else 0
                self._send(200, json.dumps(s))
            else:
                self._send(404, '{"error":"not found"}')

        def do_POST(self):
            self.connection.settimeout(20)
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if self.path == "/api/audio/upload":
                    if source is None:
                        raise ValueError("Chạy với --file-mode hoặc --wav để nạp WAV.")
                    if not 0 < n <= MAX_UPLOAD_BYTES:
                        self.close_connection = True
                        return self._send(413, '{"error":"WAV tối đa 32 MiB."}')
                    if not upload_lock.acquire(blocking=False):
                        self.close_connection = True
                        return self._send(409, '{"error":"Đang xử lý file khác; hãy thử lại."}')
                    try:
                        raw = self.rfile.read(n)
                        if len(raw) != n:
                            raise ValueError("Upload chưa đầy đủ.")
                        source.upload(raw, unquote(self.headers.get("X-Filename", "input.wav")))
                    finally:
                        upload_lock.release()
                    return self._send(202, '{"ok":true}')
                prefix = "/api/event/"
                if not self.path.startswith(prefix):
                    return self._send(404, '{"error":"not found"}')
                if not 0 <= n <= 4096:
                    self.close_connection = True
                    return self._send(413, '{"error":"Event quá lớn."}')
                body = json.loads(self.rfile.read(n) or b"{}")
                (pedal or controller).handle(self.path[len(prefix):], **body)
                self._send(200, '{"ok":true}')
            except (ValueError, KeyError, TypeError, OSError) as e:
                self._send(400, json.dumps({"error": str(e)}))

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer((host, port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
