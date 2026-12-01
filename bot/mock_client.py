"""Mock Bot API client: same interface as RealBotClient, fully in-process.

Drives scripted updates (messages, photos, documents, callback queries) and
records every outgoing call so tests can assert on the exact UX: keyboards,
progress edits, previews and delivered files.
"""
from __future__ import annotations

import itertools
import os
import shutil


class MockBotClient:
    def __init__(self):
        self.sent = []            # list of dicts: {method, chat_id, text/path, reply_markup}
        self._updates = []
        self._msg_ids = itertools.count(1)
        self._file_registry = {}  # file_id -> local source path

    # -- scripting ---------------------------------------------------------
    def feed_text(self, text, chat_id=100, user_id=55, first_name="Tester"):
        self._updates.append({
            "update_id": len(self._updates) + 1,
            "message": {
                "message_id": next(self._msg_ids), "text": text,
                "chat": {"id": chat_id, "type": "private"},
                "from": {"id": user_id, "first_name": first_name},
            }})

    def feed_photo(self, src_path, chat_id=100, user_id=55):
        fid = f"photo-{len(self._file_registry)}"
        self._file_registry[fid] = src_path
        self._updates.append({
            "update_id": len(self._updates) + 1,
            "message": {
                "message_id": next(self._msg_ids),
                "chat": {"id": chat_id, "type": "private"},
                "from": {"id": user_id, "first_name": "Tester"},
                "photo": [{"file_id": fid, "width": 1, "height": 1,
                           "file_size": os.path.getsize(src_path)}],
            }})

    def feed_document(self, src_path, chat_id=100, user_id=55):
        fid = f"doc-{len(self._file_registry)}"
        self._file_registry[fid] = src_path
        self._updates.append({
            "update_id": len(self._updates) + 1,
            "message": {
                "message_id": next(self._msg_ids),
                "chat": {"id": chat_id, "type": "private"},
                "from": {"id": user_id, "first_name": "Tester"},
                "document": {"file_id": fid,
                             "file_name": os.path.basename(src_path),
                             "file_size": os.path.getsize(src_path)},
            }})

    def feed_callback(self, data, chat_id=100, user_id=55, message_id=None):
        self._updates.append({
            "update_id": len(self._updates) + 1,
            "callback_query": {
                "id": f"cb-{len(self._updates)}", "data": data,
                "from": {"id": user_id, "first_name": "Tester"},
                "message": {"message_id": message_id or 1,
                            "chat": {"id": chat_id, "type": "private"}},
            }})

    # -- BotClient interface ------------------------------------------------
    def get_updates(self, offset=None, timeout=30):
        ups = [u for u in self._updates if offset is None or u["update_id"] >= offset]
        self._updates = [u for u in self._updates if offset is not None and u["update_id"] < offset]
        out, self._updates = ups, []
        return out

    def send_message(self, chat_id, text, reply_markup=None, parse_mode="Markdown"):
        mid = next(self._msg_ids)
        self.sent.append({"method": "send_message", "chat_id": chat_id, "text": text,
                          "reply_markup": reply_markup, "message_id": mid})
        return {"message_id": mid}

    def edit_message_text(self, chat_id, message_id, text, reply_markup=None):
        self.sent.append({"method": "edit_message_text", "chat_id": chat_id,
                          "message_id": message_id, "text": text,
                          "reply_markup": reply_markup})
        return {"message_id": message_id}

    def edit_message_reply_markup(self, chat_id, message_id, reply_markup=None):
        self.sent.append({"method": "edit_message_reply_markup", "chat_id": chat_id,
                          "message_id": message_id, "reply_markup": reply_markup})
        return {"message_id": message_id}

    def answer_callback_query(self, callback_query_id, text=None):
        self.sent.append({"method": "answer_callback_query",
                          "callback_query_id": callback_query_id, "text": text})
        return True

    def send_photo(self, chat_id, photo_path, caption=None, reply_markup=None):
        mid = next(self._msg_ids)
        self.sent.append({"method": "send_photo", "chat_id": chat_id,
                          "path": photo_path, "caption": caption,
                          "reply_markup": reply_markup, "message_id": mid})
        return {"message_id": mid}

    def send_document(self, chat_id, doc_path, caption=None, reply_markup=None):
        mid = next(self._msg_ids)
        self.sent.append({"method": "send_document", "chat_id": chat_id,
                          "path": doc_path, "caption": caption,
                          "reply_markup": reply_markup, "message_id": mid})
        return {"message_id": mid}

    def download_file(self, file_id, dest_path):
        src = self._file_registry[file_id]
        shutil.copyfile(src, dest_path)
        return dest_path

    # -- assertions ----------------------------------------------------------
    def texts(self):
        return [s["text"] for s in self.sent if s.get("text")]

    def last(self, method=None):
        for s in reversed(self.sent):
            if method is None or s["method"] == method:
                return s
        return None
