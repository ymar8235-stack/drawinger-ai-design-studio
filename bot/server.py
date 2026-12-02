"""Webhook server for free hosts that sleep when idle (e.g. Hugging Face Spaces).

Telegram posts each update to /hook/<secret>. The secret is a hash of the token, so the
token itself never appears in a URL. Needs env BOT_TOKEN and PUBLIC_URL (https://...).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import queue
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

log = logging.getLogger("drawinger.server")


def secret_for(token: str) -> str:
    return hashlib.sha256(("drawinger:" + token).encode()).hexdigest()[:40]


def serve(app, token: str, public_url: str, port: int):
    from . import storage
    storage.start_sweeper()
    secret = secret_for(token)
    q: "queue.Queue[dict]" = queue.Queue()

    def worker():
        while True:
            up = q.get()
            try:
                app.handle_update(up)
            except Exception:  # noqa: BLE001
                log.exception("update handling failed")

    for _ in range(2):
        threading.Thread(target=worker, daemon=True).start()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body=b"ok"):
            self.send_response(code)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self._send(200, "Drawinger - AI DESIGN STUDIO is running".encode())

        def do_POST(self):
            if self.path != "/hook/" + secret:
                return self._send(404, b"no")
            n = int(self.headers.get("Content-Length", "0"))
            try:
                q.put(json.loads(self.rfile.read(n).decode("utf-8")))
            except Exception:  # noqa: BLE001
                return self._send(400, b"bad")
            self._send(200)

    srv = ThreadingHTTPServer(("0.0.0.0", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    app.client._call("setWebhook", url=public_url.rstrip("/") + "/hook/" + secret,
                     allowed_updates=["message", "callback_query"], drop_pending_updates=False)
    log.info("webhook set, listening on %s", port)
    threading.Event().wait()
