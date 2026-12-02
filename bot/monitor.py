"""Clients for the monitor server admin API and the GitHub releases API.

Monitor admin API (owned by the Build agent's monitor server):
  GET  /api/stats -> {live, total, versions{}, daily{},
                      kill{active, mode, message, url, updated}}
  POST /api/kill  JSON {active:bool, mode:"block"|"message",
                        message:str<=500, url?:optional} -> kill object
  Auth: Authorization: Bearer <MONITOR_ADMIN_TOKEN>
  401 = bad token, 400 = bad body. Free tier sleeps: 60s timeout.

Env vars (never hardcoded secrets):
  MONITOR_BASE_URL    e.g. https://drawinger-monitor.onrender.com
  MONITOR_ADMIN_TOKEN Bearer token for the admin endpoints
  GITHUB_REPO         default ymar8235-stack/drawinger-ai-design-studio
  GITHUB_TOKEN        optional, raises the GitHub rate limit
"""
from __future__ import annotations

import os

import requests

TIMEOUT = 60  # free tier sleeps; cold start can be slow


def _base() -> str:
    return os.environ.get("MONITOR_BASE_URL", "").rstrip("/")


def _headers() -> dict:
    tok = os.environ.get("MONITOR_ADMIN_TOKEN", "")
    return {"Authorization": f"Bearer {tok}"} if tok else {}


def monitor_configured() -> bool:
    return bool(_base())


def get_stats() -> dict:
    r = requests.get(_base() + os.environ.get("MONITOR_STATS_PATH", "/api/stats"),
                     headers=_headers(), timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def site_stats() -> dict:
    """Website counters (public JSON, plain GET, no key). Raises on failure."""
    url = os.environ.get("SITE_STATS_URL", "https://drawinger.pages.dev/stats")
    r = requests.get(url, timeout=20)
    r.raise_for_status()
    return r.json()


def _kill(payload: dict) -> dict:
    r = requests.post(_base() + os.environ.get("MONITOR_KILL_PATH", "/api/kill"),
                      json=payload, headers=_headers(), timeout=TIMEOUT)
    r.raise_for_status()
    try:
        return r.json()
    except ValueError:
        return {}


def kill_app(message: str) -> dict:
    """Close the app for everyone (block mode), showing `message` to users."""
    return _kill({"active": True, "mode": "block", "message": message})


def reopen_app() -> dict:
    return _kill({"active": False})


def github_downloads() -> list:
    """Returns [(release_tag, asset_name, download_count), ...]."""
    repo = os.environ.get("GITHUB_REPO", "ymar8235-stack/drawinger-ai-design-studio")
    headers = {"Accept": "application/vnd.github+json"}
    tok = os.environ.get("GITHUB_TOKEN", "")
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    r = requests.get(f"https://api.github.com/repos/{repo}/releases",
                     headers=headers, timeout=TIMEOUT)
    r.raise_for_status()
    rows = []
    for rel in r.json():
        for a in rel.get("assets", []):
            rows.append((rel.get("tag_name", "?"), a.get("name", "?"),
                         int(a.get("download_count", 0))))
    return rows
