"""Drawinger — AI DESIGN STUDIO. Entry point.

Real mode (needs BOT_TOKEN env var):  python3 run.py
Mock demo/test mode (no token):       python3 run.py --mock
"""
from __future__ import annotations

import logging
import os
import sys


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    from bot.app import BotApp
    if "--mock" in sys.argv or not os.environ.get("BOT_TOKEN"):
        from bot.mock_client import MockBotClient
        client = MockBotClient()
        print("MOCK MODE — no BOT_TOKEN set. Feed updates via tests.")
        app = BotApp(client)
        return app, client
    from bot.client import RealBotClient
    app = BotApp(RealBotClient())
    if os.environ.get("PUBLIC_URL"):
        from bot.server import serve
        serve(app, os.environ["BOT_TOKEN"], os.environ["PUBLIC_URL"], int(os.environ.get("PORT", "7860")))
    else:
        app.client._call("deleteWebhook")
        app.run_forever()
    return app, app.client


if __name__ == "__main__":
    main()
