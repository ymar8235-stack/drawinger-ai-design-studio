"""Read a bot token from a file and call Telegram getMe. Prints ONLY pass/fail
plus public bot metadata (username). Never prints the token."""
import json
import sys
import urllib.request

def main(path: str) -> int:
    with open(path, "r", encoding="utf-8") as fh:
        token = fh.read().strip()
    if not token or ":" not in token:
        print("FAIL: token file empty or malformed")
        return 1
    url = f"https://api.telegram.org/bot{token}/getMe"
    try:
        with urllib.request.urlopen(url, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        print(f"FAIL: {type(exc).__name__}")
        return 1
    if data.get("ok"):
        r = data["result"]
        print(f"PASS: getMe ok — username=@{r.get('username')}, "
              f"id={r.get('id')}, name={r.get('first_name')}")
        return 0
    print("FAIL: api returned ok=false")
    return 1

if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
