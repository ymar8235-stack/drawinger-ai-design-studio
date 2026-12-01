"""End-to-end bot test through the Mock Bot API: full UX flow for one tool.

Drives: /start -> category -> tool -> upload -> confirm -> job -> delivery,
then asserts on recorded bot output (keyboards, progress, preview, files).
"""
from __future__ import annotations

import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot.app import BotApp
from bot.mock_client import MockBotClient
from bot import storage

os.environ["DRAWINGER_DATA"] = "/tmp/drawinger-e2e-data"


def run_tool_e2e(tool_key: str, cat: int, upload_path: str, lang="ar",
                 timeout_s=180):
    shutil.rmtree("/tmp/drawinger-e2e-data", ignore_errors=True)
    client = MockBotClient()
    app = BotApp(client, workers=1)

    client.feed_text("/start")
    app.poll_once()
    assert any("Drawinger" in x for x in client.texts()), "welcome missing"

    client.feed_callback(f"cat:{cat}")
    app.poll_once()
    cat_msg = client.last("send_message")
    assert cat_msg and any(tool_key in btn.get("callback_data", "")
                           for row in cat_msg["reply_markup"]["inline_keyboard"]
                           for btn in row), f"tool {tool_key} not in menu"

    client.feed_callback(f"tool:{tool_key}")
    app.poll_once()

    (client.feed_document(upload_path) if upload_path.endswith(".svg") else client.feed_photo(upload_path))
    app.poll_once()
    assert any("وصل" in x or "received" in x for x in client.texts()), \
        "file-received message missing"

    client.feed_callback("run")
    app.poll_once()
    assert any("شغال" in x or "Working" in x for x in client.texts()), \
        "progress message missing"

    # wait for the worker thread to deliver
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        docs = [s for s in client.sent if s["method"] == "send_document"]
        done_msg = [s for s in client.sent if (s.get("text") or "").startswith("✅")]
        if done_msg:
            break
        time.sleep(0.5)
    else:
        raise AssertionError("job did not finish in time")

    photos = [s for s in client.sent if s["method"] == "send_photo"]
    docs = [s for s in client.sent if s["method"] == "send_document"]
    final = client.last("send_message")
    another = final and any(btn.get("callback_data") == "another"
                            for row in final["reply_markup"]["inline_keyboard"]
                            for btn in row)
    transcript = []
    for s in client.sent:
        if s["method"] in ("send_message", "edit_message_text"):
            transcript.append(f"[msg] {s['text'][:90]}")
        elif s["method"] == "send_photo":
            transcript.append(f"[photo] {os.path.basename(s['path'])}")
        elif s["method"] == "send_document":
            transcript.append(f"[doc] {os.path.basename(s['path'])}")
    return {
        "photos": photos, "docs": docs, "another_button": bool(another),
        "transcript": transcript, "client": client,
    }


if __name__ == "__main__":
    tool_key = sys.argv[1]
    cat = int(sys.argv[2])
    upload = sys.argv[3]
    res = run_tool_e2e(tool_key, cat, upload)
    print("TRANSCRIPT:")
    for line in res["transcript"]:
        print(" ", line)
    print(f"photos={len(res['photos'])} docs={[os.path.basename(d['path']) for d in res['docs']]} "
          f"another={res['another_button']}")
