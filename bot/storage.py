"""Storage: per-user dirs, retention sweeper, rate limiting, JSON session state.

Free-for-everyone bot: no accounts, no login. We only keep a lightweight
per-chat session (current position in menus, chosen language) and temp files
with a strict retention policy (default 6 hours), nothing else.
"""
from __future__ import annotations

import json
import os
import shutil
import threading
import time

DATA_DIR = os.environ.get("DRAWINGER_DATA", os.path.expanduser("~/.drawinger-bot"))
RETENTION_SECONDS = int(os.environ.get("DRAWINGER_RETENTION_H", "6")) * 3600
RATE_LIMIT_JOBS = int(os.environ.get("DRAWINGER_RATE_JOBS", "6"))
RATE_WINDOW_S = int(os.environ.get("DRAWINGER_RATE_WINDOW_M", "10")) * 60

_lock = threading.Lock()


def _ensure():
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(os.path.join(DATA_DIR, "work"), exist_ok=True)
    os.makedirs(os.path.join(DATA_DIR, "sessions"), exist_ok=True)


def session_path(chat_id) -> str:
    _ensure()
    return os.path.join(DATA_DIR, "sessions", f"{chat_id}.json")


def load_session(chat_id) -> dict:
    try:
        with open(session_path(chat_id), "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {"lang": "ar", "state": "home", "uploads": [], "tool": None}


def save_session(chat_id, data: dict):
    with _lock:
        tmp = session_path(chat_id) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
        os.replace(tmp, session_path(chat_id))


def new_workdir(chat_id, tool_key: str) -> str:
    _ensure()
    d = os.path.join(DATA_DIR, "work", f"{chat_id}-{tool_key}-{int(time.time()*1000)}")
    os.makedirs(d, exist_ok=True)
    return d


_job_times: dict = {}


def rate_check(user_id) -> bool:
    """True if the user may start another job."""
    now = time.time()
    with _lock:
        lst = [t for t in _job_times.get(user_id, []) if now - t < RATE_WINDOW_S]
        _job_times[user_id] = lst
        if len(lst) >= RATE_LIMIT_JOBS:
            return False
        lst.append(now)
        return True


def sweep_retention():
    """Delete work dirs and sessions older than RETENTION_SECONDS."""
    now = time.time()
    for sub in ("work", "sessions"):
        base = os.path.join(DATA_DIR, sub)
        if not os.path.isdir(base):
            continue
        for name in os.listdir(base):
            p = os.path.join(base, name)
            try:
                age = now - os.path.getmtime(p)
                if age > RETENTION_SECONDS:
                    if os.path.isdir(p):
                        shutil.rmtree(p, ignore_errors=True)
                    else:
                        os.remove(p)
            except OSError:
                pass


def start_sweeper(interval_s=1800):
    def loop():
        while True:
            time.sleep(interval_s)
            sweep_retention()
    th = threading.Thread(target=loop, daemon=True)
    th.start()
    return th
