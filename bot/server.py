"""Webhook server for free hosts that sleep when idle (e.g. Render free).

Binds the TCP port IMMEDIATELY so the host's port scan succeeds, then loads
the bot app in a background thread and only then registers the webhook with
Telegram. GET / always answers 200 for keep-alive pingers.
"""
from __future__ import annotations

import hashlib
import json
import logging
import queue
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

log = logging.getLogger("drawinger.server")


def secret_for(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()[:24]


def serve(token: str, public_url: str, port: int):
    secret = secret_for(token)
    q: "queue.Queue[dict]" = queue.Queue()
    state = {"app": None}

    def worker():
        while True:
            up = q.get()
            a = state["app"]
            if a is None:
                continue
            try:
                a.handle_update(up)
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
            self._send(200, "Drawinger control panel is running".encode())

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
    log.info("port %s bound; loading app in background", port)

    def boot():
        try:
            from .app import BotApp
            from .client import RealBotClient
            state["app"] = BotApp(RealBotClient())
            state["app"].client._call(
                "setWebhook",
                url=public_url.rstrip("/") + "/hook/" + secret,
                allowed_updates=["message", "callback_query"],
                drop_pending_updates=False)
            log.info("webhook set, fully up")
            app = state["app"]
            if app.users is not None and app.users.configured():
                import os
                from .users import Notifier
                Notifier(app.users, app.alert_user,
                         int(os.environ.get("USERS_POLL_SECONDS", "60"))).start()
                log.info("user sign-up alerts on (project %s)", app.users.project_id)
        except Exception:  # noqa: BLE001
            log.exception("background boot failed")

    threading.Thread(target=boot, daemon=True).start()
    threading.Event().wait()
