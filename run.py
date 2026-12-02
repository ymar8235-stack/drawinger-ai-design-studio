"""Drawinger control panel bot. Entry point.

Needs BOT_TOKEN env var (from the vault, never stored in code) and
PUBLIC_URL (the service's public https URL) for webhook mode.
"""
from __future__ import annotations

import logging
import os


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    token = os.environ.get("BOT_TOKEN")
    public_url = os.environ.get("PUBLIC_URL")
    if not token:
        raise SystemExit("BOT_TOKEN environment variable is not set")
    if not public_url:
        raise SystemExit("PUBLIC_URL environment variable is not set")
    from bot.server import serve
    serve(token, public_url, int(os.environ.get("PORT", "7860")))


if __name__ == "__main__":
    main()
