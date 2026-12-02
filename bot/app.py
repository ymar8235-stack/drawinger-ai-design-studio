"""Drawinger control panel bot (admin only).

Only Ahmed's Telegram chat can use it. Features:
  - live users + total installs from the monitor server
  - GitHub release download counts
  - kill switch: close the app for everyone (block mode, with the default
    "this version is unavailable" message or a custom one) and reopen it

No design tools remain in this bot.
"""
from __future__ import annotations

import logging
import os
import threading

from . import monitor

log = logging.getLogger("drawinger.app")

ADMIN_CHAT_ID = int(os.environ.get("ADMIN_CHAT_ID", "6401869951"))

PANEL_TEXT = "لوحة تحكم Drawinger 🛠\nاختار من تحت:"

# Ahmed 16:37: default close message, no link.
DEFAULT_KILL_MESSAGE = ("هذه النسخة لم تعد متاحة. حمّل النسخة الجديدة.\n"
                        "This version is unavailable. Please download the new version.")

CONFIRM_KILL = ("🔴 قفل التطبيق للكل؟\n\nالرسالة اللي هتظهر للمستخدمين:\n"
                + DEFAULT_KILL_MESSAGE)
AWAIT_KILL_MSG = ("اكتب الرسالة اللي هتظهر للمستخدمين.\nأو ابعت: إلغاء")


def _kb(rows):
    return {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row]
                                for row in rows]}


def panel_kb():
    return _kb([
        [("📊 الإحصائيات", "stats")],
        [("⬇️ تحميلات GitHub", "gh")],
        [("🔴 قفل التطبيق للكل", "kill"), ("🟢 فتح التطبيق", "reopen")],
    ])


def confirm_kill_kb():
    return _kb([
        [("✅ تأكيد القفل بالرسالة دي", "kill_confirm")],
        [("✏️ رسالة مختلفة", "kill_custom")],
        [("❌ إلغاء", "panel")],
    ])


def back_kb():
    return _kb([[("⬅️ رجوع للوحة", "panel")]])


class BotApp:
    def __init__(self, client):
        self.client = client
        self._state = {}  # chat_id -> {"awaiting": "kill_msg"}
        self._lock = threading.Lock()

    # ---------------------------------------------------------- helpers
    def _is_admin(self, chat_id) -> bool:
        try:
            return int(chat_id) == ADMIN_CHAT_ID
        except (TypeError, ValueError):
            return False

    def _edit(self, chat_id, message_id, text, kb=None):
        try:
            self.client.edit_message_text(chat_id, message_id, text,
                                          reply_markup=kb or back_kb())
        except Exception:  # noqa: BLE001
            log.exception("edit failed; sending new message")
            self.client.send_message(chat_id, text, reply_markup=kb or back_kb())

    # ---------------------------------------------------------- updates
    def handle_update(self, up: dict):
        cb = up.get("callback_query")
        if cb:
            self._handle_cb(cb)
            return
        msg = up.get("message")
        if msg:
            self._handle_msg(msg)

    def _handle_msg(self, msg: dict):
        chat_id = msg.get("chat", {}).get("id")
        text = (msg.get("text") or "").strip()
        if not self._is_admin(chat_id):
            if text:
                self.client.send_message(chat_id, "ده بوت خاص بالمطوّر.")
            return
        with self._lock:
            st = self._state.get(chat_id, {})
        if st.get("awaiting") == "kill_msg" and text:
            if text in ("إلغاء", "الغاء", "/cancel"):
                with self._lock:
                    self._state.pop(chat_id, None)
                self.client.send_message(chat_id, "اتلغى. التطبيق لسه شغال ✅",
                                         reply_markup=panel_kb())
                return
            with self._lock:
                self._state.pop(chat_id, None)
            self._do_kill(chat_id, text)
            return
        # any other message from admin -> show the panel
        self.client.send_message(chat_id, PANEL_TEXT, reply_markup=panel_kb())

    def _handle_cb(self, cb: dict):
        chat_id = cb.get("message", {}).get("chat", {}).get("id")
        message_id = cb.get("message", {}).get("message_id")
        data = cb.get("data", "")
        if not self._is_admin(chat_id):
            try:
                self.client.answer_callback_query(cb.get("id"), "بوت خاص.")
            except Exception:  # noqa: BLE001
                pass
            return
        try:
            self.client.answer_callback_query(cb.get("id"))
        except Exception:  # noqa: BLE001
            pass
        if data == "panel":
            with self._lock:
                self._state.pop(chat_id, None)
            self._edit(chat_id, message_id, PANEL_TEXT, panel_kb())
        elif data == "stats":
            self._do_stats(chat_id, message_id)
        elif data == "gh":
            self._do_gh(chat_id, message_id)
        elif data == "kill":
            self._edit(chat_id, message_id, CONFIRM_KILL, confirm_kill_kb())
        elif data == "kill_confirm":
            self._do_kill(chat_id, DEFAULT_KILL_MESSAGE, edit_id=message_id)
        elif data == "kill_custom":
            with self._lock:
                self._state[chat_id] = {"awaiting": "kill_msg"}
            self._edit(chat_id, message_id, AWAIT_KILL_MSG,
                       _kb([[("❌ إلغاء", "panel")]]))
        elif data == "reopen":
            self._do_reopen(chat_id, message_id)

    # ---------------------------------------------------------- actions
    def _do_stats(self, chat_id, message_id):
        if not monitor.monitor_configured():
            self._edit(chat_id, message_id,
                       "⚠️ سيرفر المراقبة لسه متظبطش عندي (MONITOR_BASE_URL).",
                       back_kb())
            return
        try:
            s = monitor.get_stats()
        except Exception as e:  # noqa: BLE001
            log.exception("stats failed")
            self._edit(chat_id, message_id,
                       f"⚠️ معرفتش أجيب الإحصائيات: {type(e).__name__}",
                       back_kb())
            return
        live = s.get("live", "؟")
        total = s.get("total", "؟")
        kill = s.get("kill") or {}
        status = "🔴 مقفول" if kill.get("active") else "🟢 شغال"
        lines = ["📊 الإحصائيات دلوقتي:",
                 f"👥 المستخدمون المتصلون (آخر ١٥ دقيقة): {live}",
                 f"📥 إجمالي التثبيتات: {total}",
                 f"حالة التطبيق: {status}"]
        versions = s.get("versions") or {}
        if versions:
            lines.append("النسخ:")
            for v, n in sorted(versions.items()):
                lines.append(f"• {v}: {n}")
        lines += self._site_lines()
        self._edit(chat_id, message_id, "\n".join(lines), back_kb())

    @staticmethod
    def _site_lines() -> list:
        """Website numbers (visits, button clicks). Never breaks the stats screen."""
        try:
            w = monitor.site_stats()
            t, d = w.get("total") or {}, w.get("today") or {}

            def n(x, k):
                return int(x.get(k, 0))

            lines = ["", "🌐 الموقع (drawinger.pages.dev):",
                     f"👁 الزيارات: النهاردة {n(d, 'visits')} | الإجمالي {n(t, 'visits')}",
                     f"🖱 ضغطات زر تحميل التطبيق: النهاردة {n(d, 'app_clicks')} | الإجمالي {n(t, 'app_clicks')}",
                     f"📘 ضغطات زر الدليل: النهاردة {n(d, 'guide_clicks')} | الإجمالي {n(t, 'guide_clicks')}",
                     "(الضغطات مش تحميلات كاملة. التحميلات الحقيقية من GitHub تحت.)"]
        except Exception:  # noqa: BLE001
            log.exception("site stats failed")
            lines = ["", "🌐 الموقع: معرفتش أجيب أرقامه دلوقتي."]
        try:
            gh = sum(c for _, _, c in monitor.github_downloads())
            lines.append(f"⬇️ تحميلات التطبيق الفعلية (GitHub): {gh}")
        except Exception:  # noqa: BLE001
            log.exception("github total failed")
        return lines

    def _do_gh(self, chat_id, message_id):
        try:
            rows = monitor.github_downloads()
        except Exception as e:  # noqa: BLE001
            log.exception("github downloads failed")
            self._edit(chat_id, message_id,
                       f"⚠️ معرفتش أجيب تحميلات GitHub: {type(e).__name__}",
                       back_kb())
            return
        if not rows:
            self._edit(chat_id, message_id, "مفيش إصدارات على GitHub لسه.",
                       back_kb())
            return
        total = sum(c for _, _, c in rows)
        lines = [f"⬇️ تحميلات GitHub (الإجمالي: {total}):"]
        for tag, name, c in rows:
            lines.append(f"• {name} ({tag}): {c}")
        self._edit(chat_id, message_id, "\n".join(lines), back_kb())

    def _do_kill(self, chat_id, message, edit_id=None):
        try:
            monitor.kill_app(message)
        except Exception as e:  # noqa: BLE001
            log.exception("kill failed")
            self.client.send_message(
                chat_id,
                f"⚠️ القفل ما تمش: {type(e).__name__}. التطبيق لسه شغال غالبًا.",
                reply_markup=panel_kb())
            return
        out = (f"🔴 التطبيق اتقفل للكل.\nالرسالة اللي بتظهر للمستخدمين:\n{message}")
        if edit_id:
            self._edit(chat_id, edit_id, out, back_kb())
        else:
            self.client.send_message(chat_id, out, reply_markup=panel_kb())

    def _do_reopen(self, chat_id, message_id):
        try:
            monitor.reopen_app()
        except Exception as e:  # noqa: BLE001
            log.exception("reopen failed")
            self._edit(chat_id, message_id,
                       f"⚠️ الفتح ما تمش: {type(e).__name__}.", back_kb())
            return
        self._edit(chat_id, message_id, "🟢 التطبيق اتفتح تاني للكل ✅",
                   back_kb())
