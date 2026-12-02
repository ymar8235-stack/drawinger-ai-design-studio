"""Bot API client interface + real client (urllib, no dependencies).

The real client reads the token from the BOT_TOKEN environment variable at
runtime. It is never stored in code or files. MockBotClient (mock_client.py)
implements the same interface for full end-to-end tests without a token.
"""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request


class BotClient:
    def get_updates(self, offset=None, timeout=30):
        raise NotImplementedError

    def send_message(self, chat_id, text, reply_markup=None, parse_mode="Markdown"):
        raise NotImplementedError

    def edit_message_text(self, chat_id, message_id, text, reply_markup=None):
        raise NotImplementedError

    def edit_message_reply_markup(self, chat_id, message_id, reply_markup=None):
        raise NotImplementedError

    def answer_callback_query(self, callback_query_id, text=None):
        raise NotImplementedError

    def send_photo(self, chat_id, photo_path, caption=None, reply_markup=None):
        raise NotImplementedError

    def send_document(self, chat_id, doc_path, caption=None, reply_markup=None):
        raise NotImplementedError

    def download_file(self, file_id, dest_path):
        raise NotImplementedError


class RealBotClient(BotClient):
    def __init__(self, token: str = None):
        token = token or os.environ.get("BOT_TOKEN", "")
        if not token:
            raise RuntimeError("BOT_TOKEN environment variable is not set")
        self.base = f"https://api.telegram.org/bot{token}"
        self.file_base = f"https://api.telegram.org/file/bot{token}"

    def _call(self, method, **params):
        data = {}
        for k, v in params.items():
            if v is None:
                continue
            if isinstance(v, (dict, list)):
                v = json.dumps(v, ensure_ascii=False)
            data[k] = v
        body = urllib.parse.urlencode(data).encode("utf-8")
        req = urllib.request.Request(f"{self.base}/{method}", data=body)
        with urllib.request.urlopen(req, timeout=params.get("timeout", 35) + 10) as resp:
            out = json.loads(resp.read().decode("utf-8"))
        if not out.get("ok"):
            raise RuntimeError(f"Bot API error on {method}: {out.get('description')}")
        return out["result"]

    def _upload(self, method, field, path, **params):
        boundary = "----drawingerboundary"
        with open(path, "rb") as fh:
            payload = fh.read()
        parts = []
        for k, v in params.items():
            if v is None:
                continue
            if isinstance(v, (dict, list)):
                v = json.dumps(v, ensure_ascii=False)
            parts.append(
                f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'
                .encode("utf-8"))
        fname = os.path.basename(path)
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; '
            f'filename="{fname}"\r\nContent-Type: application/octet-stream\r\n\r\n'
            .encode("utf-8"))
        parts.append(payload)
        parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
        body = b"".join(parts)
        req = urllib.request.Request(
            f"{self.base}/{method}", data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        with urllib.request.urlopen(req, timeout=120) as resp:
            out = json.loads(resp.read().decode("utf-8"))
        if not out.get("ok"):
            raise RuntimeError(f"Bot API error on {method}: {out.get('description')}")
        return out["result"]

    def get_updates(self, offset=None, timeout=30):
        return self._call("getUpdates", offset=offset, timeout=timeout,
                          allowed_updates=["message", "callback_query"])

    def send_message(self, chat_id, text, reply_markup=None, parse_mode="Markdown"):
        try:
            return self._call("sendMessage", chat_id=chat_id, text=text,
                              reply_markup=reply_markup, parse_mode=parse_mode)
        except RuntimeError:
            return self._call("sendMessage", chat_id=chat_id, text=text,
                              reply_markup=reply_markup)

    def edit_message_text(self, chat_id, message_id, text, reply_markup=None):
        return self._call("editMessageText", chat_id=chat_id, message_id=message_id,
                          text=text, reply_markup=reply_markup)

    def edit_message_reply_markup(self, chat_id, message_id, reply_markup=None):
        return self._call("editMessageReplyMarkup", chat_id=chat_id,
                          message_id=message_id, reply_markup=reply_markup)

    def answer_callback_query(self, callback_query_id, text=None):
        # An invalid/expired query id (real users' taps older than ~15s, or
        # replayed updates) must never abort the callback's actual work.
        try:
            return self._call("answerCallbackQuery", callback_query_id=callback_query_id,
                              text=text)
        except Exception as exc:  # noqa: BLE001
            print(f"answer_callback_query ignored: {exc}", flush=True)
            return None

    def send_photo(self, chat_id, photo_path, caption=None, reply_markup=None):
        return self._upload("sendPhoto", "photo", photo_path, chat_id=chat_id,
                            caption=caption, reply_markup=reply_markup)

    def send_document(self, chat_id, doc_path, caption=None, reply_markup=None):
        return self._upload("sendDocument", "document", doc_path, chat_id=chat_id,
                            caption=caption, reply_markup=reply_markup)

    def download_file(self, file_id, dest_path):
        info = self._call("getFile", file_id=file_id)
        url = f"{self.file_base}/{info['file_path']}"
        with urllib.request.urlopen(url, timeout=120) as resp, open(dest_path, "wb") as out:
            out.write(resp.read())
        return dest_path
