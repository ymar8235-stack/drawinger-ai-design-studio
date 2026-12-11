"""Drawinger control panel bot (admin only).

Only Ahmed's Telegram chat can use it. Features:
  - live users + total installs from the monitor server
  - GitHub release download counts
  - kill switch: close the app for everyone (block mode, with the default
    "this version is unavailable" message or a custom one) and reopen it

No design tools remain in this bot.
"""
from __future__ import annotations

import datetime as _dt
import logging
import os
import threading
import time

try:  # Cairo time, with DST, whatever the server's own clock is set to
    from zoneinfo import ZoneInfo
    CAIRO = ZoneInfo("Africa/Cairo")
except Exception:  # noqa: BLE001 - no tz database on the box
    CAIRO = _dt.timezone(_dt.timedelta(hours=2))

from . import monitor
from . import users as fbusers

log = logging.getLogger("drawinger.app")

ADMIN_CHAT_ID = int(os.environ.get("ADMIN_CHAT_ID", "6401869951"))

PANEL_TEXT = "لوحة تحكم Drawinger 🛠\nاختار من تحت:"

# Ahmed 16:37: default close message, no link.
DEFAULT_KILL_MESSAGE = (
    "الإصدار اللي معاك وقف خلاص. نزّل النسخة الجديدة 1.0.2 من دراوينجر وكمّل شغلك عادي، وملفاتك المحفوظة مش هتتأثر.\n"
    "الموقع: drawinger.pages.dev\n"
    "لينك التحميل المباشر:\n"
    "https://github.com/ymar8235-stack/drawinger-ai-design-studio/releases/download/v1.0.2/Drawinger-Setup-1.0.2.exe")

CONFIRM_KILL = ("🔴 قفل النسخ القديمة؟\n\nهيقفل كل نسخة أقدم من 1.0.2، والنسخ الأحدث هتفضل شغالة.\n"
                "الرسالة اللي هتظهر للمستخدمين:\n"
                + DEFAULT_KILL_MESSAGE)
AWAIT_KILL_MSG = ("اكتب الرسالة اللي هتظهر للمستخدمين.\nأو ابعت: إلغاء")

# The panel keeps itself current: the stats screen re-renders in place on a timer
# while it is the last thing the admin saw, and stops once the chat goes quiet.
REFRESH_SECONDS = int(os.environ.get("PANEL_REFRESH_SECONDS", "300"))
PANEL_ACTIVE_SECONDS = int(os.environ.get("PANEL_ACTIVE_SECONDS", "1800"))
_AR_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def _ar(n) -> str:
    return str(n).translate(_AR_DIGITS)


def _now():
    """Real current time in Cairo, never the server's UTC clock."""
    return _dt.datetime.now(CAIRO)


def _clock(dt=None) -> str:
    return (dt or _now()).strftime("%I:%M %p").lstrip("0").replace("AM", "ص").replace("PM", "م")


def _vkey(v: str):
    import re
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", v or "")
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)


def _kb(rows):
    return {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row]
                                for row in rows]}


def panel_kb():
    return _kb([
        [("📊 الإحصائيات", "stats")],
        [("⬇️ تحميلات GitHub", "gh")],
        [("👤 المستخدمون", "users")],
        [("🔴 قفل النسخ القديمة", "kill"), ("🟢 فتح التطبيق", "reopen")],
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
    def __init__(self, client, users=None):
        self.client = client
        self.users = users if users is not None else fbusers.FirebaseUsers.from_env()
        self._state = {}  # chat_id -> {"awaiting": "kill_msg"}
        self._lock = threading.Lock()
        # chat_id -> {screen, message_id, rendered, fetched, seen}: the message the
        # admin is looking at, so the stats screen can refresh itself in place
        self._panel = {}
        threading.Thread(target=self._refresh_loop, daemon=True).start()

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

    # ---------------------------------------------------------- auto refresh
    def _refresh_loop(self):
        while True:
            time.sleep(15)
            try:
                now = time.time()
                with self._lock:
                    items = list(self._panel.items())
                for chat_id, st in items:
                    if st.get("screen") != "stats":
                        continue
                    if now - st.get("seen", 0) > PANEL_ACTIVE_SECONDS:
                        with self._lock:
                            self._panel.pop(chat_id, None)  # chat went quiet: stop
                        continue
                    if now - st.get("rendered", 0) < REFRESH_SECONDS:
                        continue
                    self._do_stats(chat_id, st.get("message_id"), auto=True)
            except Exception:  # noqa: BLE001
                log.exception("panel refresh failed")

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
        if text.startswith("/users"):
            self._users_screen(chat_id, None)
            return
        for cmd in ("/disable", "/enable", "/delete"):
            if text == cmd or text.startswith(cmd + " ") or text.startswith(cmd + "@"):
                self._user_cmd(chat_id, cmd[1:], text.split(None, 1)[1].strip() if " " in text else "")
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
        with self._lock:
            self._panel.pop(chat_id, None)  # a press always wins over the timer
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
        elif data == "users":
            self._users_screen(chat_id, message_id)
        elif data[:3] in ("ud:", "ue:", "dx:", "dc:"):
            self._user_cb(chat_id, message_id, data[:2], data[3:])

    # ---------------------------------------------------------- actions
    def _do_stats(self, chat_id, message_id, auto=False):
        if not monitor.monitor_configured():
            self._edit(chat_id, message_id,
                       "⚠️ سيرفر المراقبة لسه متظبطش عندي (MONITOR_BASE_URL).",
                       back_kb())
            return
        if not auto:
            self._edit(chat_id, message_id, "⏳ بجيب الأرقام… (السيرفر بيصحى لو كان نايم)", back_kb())
        try:
            s = monitor.get_stats()  # fetched now, on every press and every refresh
            fetched = time.time()
        except Exception as e:  # noqa: BLE001
            log.exception("stats failed")
            with self._lock:
                last = (self._panel.get(chat_id) or {}).get("fetched")
            warn = ""
            if last:
                warn = ("\nآخر أرقام وصلت كانت الساعة %s — دي مش أرقام لايف."
                        % _clock(_dt.datetime.fromtimestamp(last, CAIRO)))
            self._edit(chat_id, message_id,
                       f"⚠️ معرفتش أجيب الإحصائيات دلوقتي: {type(e).__name__}{warn}",
                       back_kb())
            with self._lock:
                prev = self._panel.get(chat_id) or {}
                self._panel[chat_id] = {"screen": "stats", "message_id": message_id,
                                        "rendered": time.time(), "fetched": last,
                                        "seen": prev.get("seen") or time.time()}
            return

        stamp = _clock(_dt.datetime.fromtimestamp(fetched, CAIRO))
        age = time.time() - fetched

        live = s.get("live", 0)
        total = s.get("total", 0)
        today = s.get("today", 0)
        versions = s.get("versions") or {}
        kill = s.get("kill") or {}
        only = kill.get("only_below") or ""

        if not kill.get("active"):
            state = "🟢 شغال لكل النسخ"
        elif only:
            state = f"🔴 مقفول للنسخ الأقدم من {only}\n   (النسخ الأحدث شغالة عادي)"
        else:
            state = "🔴 مقفول للكل"

        store = (s.get("store") or {})
        durable = bool(store.get("durable")) and store.get("ok") is not False
        if durable:
            install_line = f"📱 أجهزة فتحت البرنامج (محفوظة على جيت هب): {total}"
            note = "(الأرقام دي محفوظة، مش بتتمسح لو السيرفر عمل ريستارت)"
        else:
            install_line = f"📱 أجهزة فتحت البرنامج من آخر ريستارت للسيرفر: {total}"
            note = "(العداد بيبدأ من أول ما السيرفر يشتغل، والريستارت بيمسحه)"
        lines = ["📊 دراوينجر — الأرقام",
                 f"🕒 آخر تحديث: {stamp} (القاهرة)"]
        if age > 60:
            lines.append("⚠️ الأرقام دي أقدم من دقيقة — مش لايف.")
        lines += ["",
                 f"👥 فاتحين البرنامج دلوقتي (آخر ١٥ دقيقة): {live}",
                 install_line,
                 f"🆕 منها النهاردة: {today}",
                 "",
                 note,
                 "",
                 "📦 النسخ اللي بتفتح:"]
        if versions:
            tot = sum(versions.values()) or 1
            for v, n in sorted(versions.items(), key=lambda kv: _vkey(kv[0]), reverse=True):
                lines.append(f"• {v}: {n} ({round(n * 100 / tot)}٪)")
        else:
            lines.append("• لسه مفيش نسخة سجلت")

        lines.append("")
        lines += self._site_lines()

        rej = (s.get("rejects") or {})
        counts = rej.get("counts") or {}
        bad = (counts.get("badId") or 0) + (counts.get("badVersion") or 0) + (counts.get("badJson") or 0)
        if bad:
            lines += ["", f"⚠️ محاولات اتصال مرفوضة من أول تشغيل السيرفر: {bad}",
                      "   يعني أجهزة حاولت تسجل والسيرفر رفض صيغة الطلب — دي أجهزة شغالة ومش محسوبة."]

        lines += ["", f"الحالة: {state}", "",
                  f"🔄 بيتحدث لوحده كل {_ar(max(1, REFRESH_SECONDS // 60))} دقايق، "
                  "أو لما تدوس على أي زرار."]
        self._edit(chat_id, message_id, "\n".join(lines), back_kb())
        with self._lock:
            prev = self._panel.get(chat_id) or {}
            self._panel[chat_id] = {"screen": "stats", "message_id": message_id,
                                    "rendered": time.time(), "fetched": fetched,
                                    # only a real press counts as activity; the timer must
                                    # not keep itself alive for ever
                                    "seen": prev.get("seen") or time.time()}

    @staticmethod
    def _site_lines() -> list:
        """Website numbers plus GitHub's count for the current release."""
        lines = []
        try:
            w = monitor.site_numbers()

            def today(k):
                return f" (النهاردة {w['today'][k]})" if w["has_today"] else ""

            lines += ["🌐 الموقع:",
                      f"• زيارات: {w['visits']}{today('visits')}",
                      f"• ضغطات زر التحميل: {w['downloads']}{today('downloads')}",
                      f"• ضغطات الدليل: {w['guide']}{today('guide')}"]
        except Exception:  # noqa: BLE001
            log.exception("site stats failed")
            lines.append("🌐 الموقع: معرفتش أجيب أرقامه دلوقتي.")
        try:
            d = monitor.download_summary()
            if d["current_tag"]:
                lines += ["",
                          f"⬇️ تحميلات {d['current_tag'].lstrip('v')} من جيت هب: {d['current']}",
                          f"   (إجمالي تحميلات كل النسخ: {d['total']})"]
            else:
                lines.append("⬇️ جيت هب: مفيش إصدارات لسه.")
        except Exception:  # noqa: BLE001
            log.exception("github total failed")
            lines.append("⬇️ جيت هب: معرفتش أجيب التحميلات دلوقتي.")
        return lines

    def _do_gh(self, chat_id, message_id):
        try:
            d = monitor.download_summary()
        except Exception as e:  # noqa: BLE001
            log.exception("github downloads failed")
            self._edit(chat_id, message_id,
                       f"⚠️ معرفتش أجيب تحميلات GitHub: {type(e).__name__}",
                       back_kb())
            return
        if not d["rows"]:
            self._edit(chat_id, message_id, "مفيش إصدارات على GitHub لسه.",
                       back_kb())
            return
        lines = [f"⬇️ تحميلات GitHub (الإجمالي: {d['total']}):"]
        for tag, assets, n, _installer in d["rows"]:
            mark = " ⭐ النسخة الحالية" if tag == d["current_tag"] else ""
            lines.append(f"• {tag}{mark}: {n}")
            for name, c in assets:
                lines.append(f"   – {name}: {c}")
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

    # ---------------------------------------------------------- user system
    def _users_ready(self, chat_id, message_id=None) -> bool:
        if self.users is not None and self.users.configured():
            return True
        text = "⚠️ نظام المستخدمين لسه متوصلش بمشروع Firebase."
        if message_id:
            self._edit(chat_id, message_id, text, back_kb())
        else:
            self.client.send_message(chat_id, text, parse_mode=None)
        return False

    @staticmethod
    def _fmt_ms(ms) -> str:
        if not ms:
            return "؟"
        import datetime
        return datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone(
            datetime.timedelta(hours=2))).strftime("%Y-%m-%d %H:%M")

    def _user_line(self, u) -> str:
        flag = "⛔" if u["disabled"] else "•"
        return "%s %s (%s) %s" % (flag, u["email"] or u["uid"], u["kind"], self._fmt_ms(u["created"]))

    def _user_kb(self, u):
        first = ("✅ تفعيل", "ue:" + u["uid"]) if u["disabled"] else ("🚫 تعطيل", "ud:" + u["uid"])
        return _kb([[first, ("🗑 حذف", "dx:" + u["uid"])], [("⬅️ رجوع للوحة", "panel")]])

    def alert_user(self, u):
        """Called by the notifier for each new sign-up. Raises on failure so it is retried."""
        text = ("🆕 مستخدم جديد سجّل في Drawinger\n"
                "الإيميل: %s\nالطريقة: %s\nالوقت: %s\n\n/users لعرض الكل" % (
                    u["email"] or "(بدون إيميل)", u["kind"], self._fmt_ms(u["created"])))
        self.client.send_message(ADMIN_CHAT_ID, text, reply_markup=self._user_kb(u), parse_mode=None)

    def _users_screen(self, chat_id, message_id):
        if not self._users_ready(chat_id, message_id):
            return
        if message_id:
            self._edit(chat_id, message_id, "⏳ بجيب المستخدمين…", back_kb())
        try:
            us = self.users.list_users()
        except Exception as e:  # noqa: BLE001
            log.exception("list users failed")
            text, kb = "⚠️ معرفتش أجيب المستخدمين: %s" % type(e).__name__, back_kb()
        else:
            off = sum(1 for u in us if u["disabled"])
            lines = ["👤 المستخدمون: %d (معطّل: %d)" % (len(us), off)]
            lines += [self._user_line(u) for u in us[:20]]
            if len(us) > 20:
                lines.append("… و%d كمان" % (len(us) - 20))
            lines.append("\nللتحكم: /disable إيميل  |  /enable إيميل  |  /delete إيميل")
            text, kb = "\n".join(lines), back_kb()
        if message_id:
            self._edit(chat_id, message_id, text, kb)
        else:
            self.client.send_message(chat_id, text, reply_markup=kb, parse_mode=None)

    def _user_cmd(self, chat_id, cmd, who):
        if not self._users_ready(chat_id):
            return
        if not who:
            self.client.send_message(chat_id, "اكتب الإيميل بعد الأمر. مثال: /%s name@mail.com" % cmd,
                                     parse_mode=None)
            return
        try:
            u = self.users.find(who)
        except Exception as e:  # noqa: BLE001
            log.exception("find failed")
            self.client.send_message(chat_id, "⚠️ فشل البحث: %s" % type(e).__name__, parse_mode=None)
            return
        if not u:
            self.client.send_message(chat_id, "مفيش مستخدم بالاسم ده.", parse_mode=None)
            return
        if cmd == "delete":
            self._confirm_delete(chat_id, None, u)
        else:
            self._apply(chat_id, None, u, "disable" if cmd == "disable" else "enable")

    def _confirm_delete(self, chat_id, message_id, u):
        text = ("🗑 حذف الحساب نهائيًا؟\n%s\nمش هيقدر يتسجّل بنفس الحساب تاني إلا لو سجّل من جديد. "
                "ولا يمكن التراجع." % (u["email"] or u["uid"]))
        kb = _kb([[("✅ احذف نهائيًا", "dc:" + u["uid"])], [("❌ إلغاء", "panel")]])
        if message_id:
            self._edit(chat_id, message_id, text, kb)
        else:
            self.client.send_message(chat_id, text, reply_markup=kb, parse_mode=None)

    def _apply(self, chat_id, message_id, u, action):
        try:
            if action == "delete":
                self.users.delete(u["uid"])
            else:
                self.users.set_disabled(u["uid"], action == "disable")
        except Exception as e:  # noqa: BLE001
            log.exception("%s failed", action)
            out, kb = "⚠️ ما تمش: %s" % type(e).__name__, back_kb()
        else:
            label = {"disable": "⛔ اتعطّل", "enable": "✅ اتفعّل", "delete": "🗑 اتحذف"}[action]
            out, kb = "%s: %s" % (label, u["email"] or u["uid"]), back_kb()
        if message_id:
            self._edit(chat_id, message_id, out, kb)
        else:
            self.client.send_message(chat_id, out, reply_markup=kb, parse_mode=None)

    def _user_cb(self, chat_id, message_id, kind, uid):
        if not self._users_ready(chat_id, message_id):
            return
        try:
            u = self.users.find(uid)
        except Exception as e:  # noqa: BLE001
            self._edit(chat_id, message_id, "⚠️ فشل البحث: %s" % type(e).__name__, back_kb())
            return
        if not u:
            self._edit(chat_id, message_id, "الحساب ده مش موجود (اتحذف قبل كده؟).", back_kb())
            return
        if kind == "ud":
            self._apply(chat_id, message_id, u, "disable")
        elif kind == "ue":
            self._apply(chat_id, message_id, u, "enable")
        elif kind == "dx":
            self._confirm_delete(chat_id, message_id, u)
        elif kind == "dc":
            self._apply(chat_id, message_id, u, "delete")
