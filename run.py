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
    if "--mock" in sys.argv or not os.environ.get("BOT_TOKEN"):
        from bot.app import BotApp
        from bot.mock_client import MockBotClient
        client = MockBotClient()
        print("MOCK MODE — no BOT_TOKEN set. Feed updates via tests.")
        app = BotApp(client)
        return app, client
    if os.environ.get("PUBLIC_URL"):
        # Webhook mode: bind the port first (hosts like Render scan for it),
        # load the app and set the webhook in the background.
        from bot.server import serve
        serve(os.environ["BOT_TOKEN"], os.environ["PUBLIC_URL"],
              int(os.environ.get("PORT", "7860")))
        return None, None
    from bot.app import BotApp
    from bot.client import RealBotClient
    app = BotApp(RealBotClient())
    app.client._call("deleteWebhook")
    app.run_forever()
    return app, app.client


if __name__ == "__main__":
    main()
