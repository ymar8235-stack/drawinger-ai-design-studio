"""Generic bot e2e: python tests/e2e_flow.py TOOL CAT [--opt key:val]... [--wz key:val]... [files...]"""
import os, shutil, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["DRAWINGER_DATA"] = "/tmp/drawinger-e2e-data"
from bot.app import BotApp
from bot.mock_client import MockBotClient

tool, cat = sys.argv[1], int(sys.argv[2])
opts, wz, files = [], [], []
a = sys.argv[3:]
i = 0
while i < len(a):
    if a[i] == "--opt": opts.append(a[i+1]); i += 2
    elif a[i] == "--wz": wz.append(a[i+1]); i += 2
    else: files.append(a[i]); i += 1
shutil.rmtree("/tmp/drawinger-e2e-data", ignore_errors=True)
c = MockBotClient(); app = BotApp(c, workers=1)
c.feed_text("/start"); app.poll_once()
c.feed_callback(f"cat:{cat}"); app.poll_once()
c.feed_callback(f"tool:{tool}"); app.poll_once()
for w in wz:
    k, v = w.split(":", 1)
    if v.startswith("TEXT="): c.feed_text(v[5:])
    else: c.feed_callback(f"wz:{k}:{v}")
    app.poll_once()
for f in files:
    (c.feed_document if f.endswith(".svg") else c.feed_photo)(f); app.poll_once()
for o in opts:
    c.feed_callback("opt:" + o); app.poll_once()
c.feed_callback("run"); app.poll_once()
t0 = time.time()
while time.time() - t0 < 240:
    if any((s.get("text") or "").startswith(("✅", "❌")) or "فشل" in (s.get("text") or "") for s in c.sent): break
    time.sleep(0.5)
for s in c.sent:
    m = s["method"]
    if m in ("send_message", "edit_message_text"): print("[msg]", s["text"][:160].replace("\n", " | "))
    elif m in ("send_photo", "send_document"): print("[%s]" % m[5:], s["path"])
print("elapsed %.1fs" % (time.time() - t0))
