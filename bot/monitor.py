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

import logging
import os
import re
import time

import requests

log = logging.getLogger(__name__)

TIMEOUT = 100  # free tier sleeps; a cold start has been measured at >90s


def _base() -> str:
    return os.environ.get("MONITOR_BASE_URL", "").rstrip("/")


def _nc(url: str) -> str:
    """Cache-buster. A CDN or proxy in front of the site or the monitor can answer
    with a minutes-old copy, which is exactly how a panel ends up showing old
    numbers; a fresh query string forces the origin."""
    return url + ("&" if "?" in url else "?") + "_=%d" % int(time.time() * 1000)


NO_CACHE = {"Cache-Control": "no-cache", "Pragma": "no-cache"}


def _headers() -> dict:
    tok = os.environ.get("MONITOR_ADMIN_TOKEN", "")
    return {"Authorization": f"Bearer {tok}"} if tok else {}


def monitor_configured() -> bool:
    return bool(_base())


def _once(method: str, url: str, **kw):
    """One call with one retry: a sleeping free instance answers the retry in seconds."""
    last = None
    for attempt in range(2):
        try:
            r = requests.request(method, url, timeout=TIMEOUT, **kw)
            r.raise_for_status()
            return r
        except (requests.exceptions.ReadTimeout, requests.exceptions.ConnectionError,
                requests.exceptions.Timeout) as e:
            last = e
            log.warning("monitor call failed (attempt %d): %s", attempt + 1, type(e).__name__)
    raise last


def get_stats() -> dict:
    url = _base() + os.environ.get("MONITOR_STATS_PATH", "/api/stats")
    r = _once("GET", _nc(url), headers={**_headers(), **NO_CACHE})
    return r.json()


def site_stats() -> dict:
    """Website counters (public JSON, plain GET, no key). Raises on failure."""
    url = os.environ.get("SITE_STATS_URL", "https://drawinger.pages.dev/stats")
    r = requests.get(_nc(url), timeout=20, headers=NO_CACHE)
    r.raise_for_status()
    return r.json()


def _kill(payload: dict) -> dict:
    r = _once("POST", _base() + os.environ.get("MONITOR_KILL_PATH", "/api/kill"),
              json=payload, headers=_headers())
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

def _version_key(tag: str):
    """'v1.0.2' / '1.0.1-windows' -> (1, 0, 2). None when the tag has no version."""
    m = re.search(r"(\d+(?:\.\d+)*)", tag or "")
    if not m:
        return None
    return tuple(int(x) for x in m.group(1).split("."))


def releases() -> list:
    """Published (not draft, not prerelease) releases, newest version first."""
    repo = os.environ.get("GITHUB_REPO", "ymar8235-stack/drawinger-ai-design-studio")
    headers = {"Accept": "application/vnd.github+json"}
    tok = os.environ.get("GITHUB_TOKEN", "")
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    r = requests.get(f"https://api.github.com/repos/{repo}/releases",
                     headers=headers, timeout=TIMEOUT)
    r.raise_for_status()
    rels = [x for x in r.json() if not x.get("draft") and not x.get("prerelease")]

    def key(rel):
        v = _version_key(rel.get("tag_name", ""))
        return (v is not None, v or (), rel.get("published_at") or "")

    rels.sort(key=key, reverse=True)
    return rels


def _is_installer(name: str) -> bool:
    """The app itself, not a side file such as the face-enhance model."""
    return bool(re.search(r"(setup|portable).*\.exe$", name or "", re.I))


def download_summary() -> dict:
    """Downloads per release, newest version first.

    current = the release with the highest version number (not whatever GitHub
    calls "latest"), so a new release counts itself with no code change. A
    release with no downloads yet reports 0.
    """
    rows, total = [], 0
    for rel in releases():
        assets = [(a.get("name", "?"), int(a.get("download_count", 0) or 0))
                  for a in rel.get("assets", [])]
        n = sum(c for _, c in assets)
        total += n
        installer = sum(c for name, c in assets if _is_installer(name))
        rows.append((rel.get("tag_name", "?"), assets, n, installer))
    return {"rows": rows, "total": total,
            "current_tag": rows[0][0] if rows else None,
            "current": rows[0][3] if rows else 0,
            "current_all_assets": rows[0][2] if rows else 0}


def site_numbers() -> dict:
    """The site counter, normalised. It has been both flat
    {downloads, visits, guide, days, updated} and nested {total:{...}, today:{...}},
    so read either shape instead of showing 0 for fields that moved."""
    raw = site_stats()
    total = raw.get("total") if isinstance(raw.get("total"), dict) else raw
    today = raw.get("today") if isinstance(raw.get("today"), dict) else {}

    def num(src, *keys):
        for k in keys:
            try:
                if src.get(k) is not None:
                    return int(src.get(k) or 0)
            except (TypeError, ValueError):
                continue
        return 0

    return {"visits": num(total, "visits"),
            "downloads": num(total, "downloads", "app_clicks"),
            "guide": num(total, "guide", "guide_clicks"),
            "days": num(raw, "days"),
            "updated": raw.get("updated") or "",
            "has_today": bool(today),
            "today": {"visits": num(today, "visits"),
                      "downloads": num(today, "downloads", "app_clicks"),
                      "guide": num(today, "guide", "guide_clicks")}}
