"""Isolated engine runner: one job per process (used on low-memory hosts).

The bot spawns this as a subprocess so a heavy engine that exceeds the host's
memory limit is killed WITHOUT taking the bot (and every user session) down
with it. Usage: python -m bot.jobrunner <tool_key> <payload.json>
payload: {"uploads": [paths], "options": {...}, "workdir": str}
Writes <workdir>/result.json: {"ok": bool, "result"|"error": ...}
"""
from __future__ import annotations

import json
import os
import sys

# No address-space rlimit here: RLIMIT_AS counts virtual memory, which
# numpy/opencv legitimately map gigabytes of. Containment comes from process
# isolation: if the host OOM-kills this subprocess (it has the biggest RSS),
# the parent bot survives and reports the failure to the user.


def main() -> int:
    key, payload_path = sys.argv[1], sys.argv[2]
    payload = json.load(open(payload_path))
    workdir = payload["workdir"]
    out = os.path.join(workdir, "result.json")
    try:
        from engines import get as get_tool
        spec = get_tool(key)
        if spec is None:
            raise ValueError(f"unknown tool {key}")
        res = spec.run(payload["uploads"], payload["options"], workdir)
        # make JSON-safe: keep only primitive report + file/preview paths
        clean = {
            "report": res.get("report", {}),
            "files": res.get("files", []),
            "preview": res.get("preview"),
        }
        json.dump({"ok": True, "result": clean}, open(out, "w"), default=str)
        return 0
    except MemoryError:
        json.dump({"ok": False, "error": "memory"}, open(out, "w"))
        return 3
    except Exception as exc:  # noqa: BLE001
        json.dump({"ok": False, "error": str(exc)[:300]}, open(out, "w"))
        return 2


if __name__ == "__main__":
    sys.exit(main())
