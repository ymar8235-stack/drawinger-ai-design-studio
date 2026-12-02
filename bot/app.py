"""Drawinger bot application: navigation, sessions, engine execution.

Menu structure is registry-driven: any engine present under engines/ that
matches the contract appears automatically (tools 11-20 plug in with zero
changes here). Categories with no engines yet are hidden — no fake buttons.
"""
from __future__ import annotations

import collections
import logging
import os
import sys
import time

# Ring buffer of recent job outcomes, exposed at GET /jobs for live verification.
JOBLOG = collections.deque(maxlen=300)


def _joblog(tool, status, **kw):
    JOBLOG.append({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "tool": tool, "status": status, **kw})

from engines import discover, by_category, get as get_tool
from . import storage
from .i18n import t
from .queue import JobQueue

log = logging.getLogger("drawinger.app")

BOT_NAME = "Drawinger"
PRODUCT = "AI DESIGN STUDIO"


def kb(rows):
    return {"inline_keyboard": [
        [{"text": label, "callback_data": data} for label, data in row]
        for row in rows]}


class BotApp:
    JOB_TIMEOUT_S = int(os.environ.get("DRAWINGER_JOB_TIMEOUT_S", "480"))

    def __init__(self, client, workers: int = 1):
        self.client = client
        self.jobs = JobQueue(workers=workers)

    # ------------------------------------------------------------- polling
    def poll_once(self, offset=None):
        updates = self.client.get_updates(offset=offset, timeout=0)
        next_offset = offset
        for up in updates:
            next_offset = max(next_offset or 0, up["update_id"] + 1)
            try:
                self.handle_update(up)
            except Exception:  # noqa: BLE001
                log.exception("update handling failed")
        return next_offset

    def run_forever(self):
        offset = None
        storage.start_sweeper()
        log.info("%s (%s) polling started", BOT_NAME, PRODUCT)
        while True:
            try:
                updates = self.client.get_updates(offset=offset, timeout=30)
            except Exception as exc:  # noqa: BLE001
                log.warning("get_updates failed: %s", exc)
                continue
            for up in updates:
                offset = up["update_id"] + 1
                try:
                    self.handle_update(up)
                except Exception:  # noqa: BLE001
                    log.exception("update handling failed")

    # ------------------------------------------------------------- routing
    def handle_update(self, up: dict):
        if "callback_query" in up:
            self.handle_callback(up["callback_query"])
        elif "message" in up:
            self.handle_message(up["message"])

    def lang(self, chat_id) -> str:
        return storage.load_session(chat_id).get("lang", "ar")

    # ------------------------------------------------------------- screens
    def show_home(self, chat_id, lang):
        discover(force=True)
        rows = []
        if by_category(1):
            rows.append([(t(lang, "cat1"), "cat:1")])
        if by_category(2):
            rows.append([(t(lang, "cat2"), "cat:2")])
        rows.append([(t(lang, "switch_lang"), "lang")])
        self.client.send_message(chat_id, t(lang, "welcome"), reply_markup=kb(rows))

    def show_category(self, chat_id, lang, cat: int, message_id=None):
        tools = by_category(cat)
        if not tools:
            self.client.send_message(chat_id, t(lang, "no_tools_yet"),
                                     reply_markup=kb([[(t(lang, "home"), "home")]]))
            return
        rows = []
        for spec in tools:
            name = spec.name_ar if lang == "ar" else spec.name_en
            rows.append([(f"{spec.number:02d} · {name}", f"tool:{spec.key}")])
        rows.append([(t(lang, "home"), "home")])
        text = (t(lang, "cat1") if cat == 1 else t(lang, "cat2")) + "\n" + t(lang, "choose_tool")
        self.client.send_message(chat_id, text, reply_markup=kb(rows))

    def show_tool(self, chat_id, lang, key):
        spec = get_tool(key)
        if spec is None:
            self.show_home(chat_id, lang)
            return
        desc = spec.desc_ar if lang == "ar" else spec.desc_en
        name = spec.name_ar if lang == "ar" else spec.name_en
        accepts_svg = "svg" in spec.accepts
        instr = t(lang, "send_file_svg" if accepts_svg else "send_file_image")
        meta = getattr(spec.module, "TOOL", {})
        note = meta.get("note_ar" if lang == "ar" else "note_en")
        if note:
            instr = note + "\n\n" + instr
        sess = storage.load_session(chat_id)
        sess.update({"state": "await_upload", "tool": key, "uploads": [],
                     "options": {}})
        if spec.wizard:
            sess.update({"state": "wizard", "wstep": 0,
                         "workdir": storage.new_workdir(chat_id, key)})
            storage.save_session(chat_id, sess)
            self.client.send_message(chat_id, f"*{name}*\n{desc}")
            self.wizard_ask(chat_id, lang, spec, sess)
            return
        storage.save_session(chat_id, sess)
        rows = [[(t(lang, "back"), f"cat:{spec.category}")], [(t(lang, "home"), "home")]]
        self.client.send_message(chat_id, f"*{name}*\n{desc}\n\n{instr}",
                                 reply_markup=kb(rows))

    # ------------------------------------------------------------- wizard
    def wizard_ask(self, chat_id, lang, spec, sess):
        steps = spec.wizard
        i = sess.get("wstep", 0)
        if i >= len(steps):
            sess["state"] = "confirm"
            storage.save_session(chat_id, sess)
            opts = sess.get("options", {})
            lines = [f"• {k}: {v}" for k, v in opts.items() if v]
            self.client.send_message(
                chat_id, ("جاهز؟\n" if lang == "ar" else "Ready?\n") + "\n".join(lines),
                reply_markup=kb(self.confirm_rows(lang, spec, sess)))
            return
        st = steps[i]
        prompt = st["prompt_ar"] if lang == "ar" else st["prompt_en"]
        rows = []
        if st["kind"] == "choice":
            row = []
            for val, en, ar in st["choices"]:
                row.append((ar if lang == "ar" else en, f"wz:{st['key']}:{val}"))
                if len(row) == 2:
                    rows.append(row); row = []
            if row:
                rows.append(row)
        elif st.get("optional"):
            rows.append([("تخطي" if lang == "ar" else "Skip", f"wz:{st['key']}:")])
        rows.append([(t(lang, "home"), "home")])
        self.client.send_message(chat_id, prompt, reply_markup=kb(rows))

    def wizard_answer(self, chat_id, sess, key, value):
        spec = get_tool(sess.get("tool"))
        lang = sess.get("lang", "ar")
        steps = spec.wizard
        i = sess.get("wstep", 0)
        if i >= len(steps) or steps[i]["key"] != key:
            return
        sess.setdefault("options", {})[key] = value
        sess["wstep"] = i + 1
        storage.save_session(chat_id, sess)
        self.wizard_ask(chat_id, lang, spec, sess)

    # ------------------------------------------------------------- input
    def handle_message(self, msg: dict):
        chat_id = msg["chat"]["id"]
        user_id = msg["from"]["id"]
        log.info("msg chat=%s kind=%s", chat_id,
                 "photo" if msg.get("photo") else "doc" if msg.get("document") else "text")
        sess = storage.load_session(chat_id)
        lang = sess.get("lang", "ar")

        text = msg.get("text", "") or ""
        if sess.get("state") == "processing":
            # a job is running: never drop the user back to the home menu
            self.client.send_message(chat_id, t(lang, "still_processing"))
            return
        if text.startswith("/start"):
            sess["state"] = "home"
            storage.save_session(chat_id, sess)
            self.show_home(chat_id, lang)
            return
        if text.startswith("/help"):
            self.client.send_message(chat_id, t(lang, "help"))
            return
        if text.startswith("/lang"):
            sess["lang"] = "en" if lang == "ar" else "ar"
            storage.save_session(chat_id, sess)
            self.show_home(chat_id, sess["lang"])
            return

        state = sess.get("state", "home")
        if state == "wizard" and sess.get("tool") and text:
            spec = get_tool(sess["tool"])
            st = spec.wizard[min(sess.get("wstep", 0), len(spec.wizard) - 1)]
            if st["kind"] == "text":
                self.wizard_answer(chat_id, sess, st["key"], text.strip()[:80])
            else:
                self.wizard_ask(chat_id, lang, spec, sess)
            return
        if sess.get("tool") and (state == "await_upload" or (
                state == "confirm" and (get_tool(sess["tool"]) or object).__dict__.get("multi_file"))):
            file_id = None
            if msg.get("document"):
                file_id = msg["document"]["file_id"]
            elif msg.get("photo"):
                file_id = msg["photo"][-1]["file_id"]
            if file_id:
                self.receive_upload(chat_id, user_id, sess, file_id)
                return
            if text:
                self.client.send_message(chat_id, t(lang, "send_file_image"))
                return
        self.show_home(chat_id, lang)

    def receive_upload(self, chat_id, user_id, sess, file_id):
        lang = sess.get("lang", "ar")
        key = sess["tool"]
        spec = get_tool(key)
        if not storage.rate_check(user_id):
            self.client.send_message(
                chat_id, t(lang, "rate_limited",
                           limit=storage.RATE_LIMIT_JOBS,
                           window=storage.RATE_LIMIT_JOBS and storage.RATE_WINDOW_S // 60))
            return
        workdir = storage.new_workdir(chat_id, key)
        dest = os.path.join(workdir, "input_" + file_id.replace("/", "_"))
        try:
            self.client.download_file(file_id, dest)
        except Exception as exc:  # noqa: BLE001
            self.client.send_message(chat_id, t(lang, "failed", reason=str(exc)[:200]))
            return
        # validate now so the user gets instant feedback
        from engines.common import validation
        try:
            info = validation.sniff(dest)
            detail = f"{info.kind.upper()}"
            if info.width:
                detail += f" · {info.width}×{info.height}"
        except validation.ValidationError as exc:
            self.client.send_message(chat_id, t(lang, "bad_file", reason=str(exc)))
            return
        # normalise the file name: engines key behaviour off the extension
        ext = {"jpg": ".jpg", "jpeg": ".jpg", "png": ".png", "webp": ".webp",
               "svg": ".svg"}[info.kind]
        final = dest + ext
        os.replace(dest, final)
        if spec.multi_file:
            cap = int(getattr(spec.module, "TOOL", {}).get("max_files", 3))
            prev = list(sess.get("uploads") or [])
            if len(prev) >= cap:
                self.client.send_message(chat_id, ("وصلت للحد الأقصى من الملفات (%d). اضغط ابدأ." if lang == "ar"
                                                   else "File limit reached (%d). Press Start.") % cap,
                                         reply_markup=kb(self.confirm_rows(lang, spec, sess)))
                return
            sess["uploads"] = prev + [final]
            detail += (f"  ({len(sess['uploads'])}/{cap})")
        else:
            sess["uploads"] = [final]
        sess["workdir"] = workdir
        sess["state"] = "confirm"
        storage.save_session(chat_id, sess)
        self.client.send_message(chat_id, t(lang, "file_received", detail=detail),
                                 reply_markup=kb(self.confirm_rows(lang, spec, sess)))

    def confirm_rows(self, lang, spec, sess):
        opts = sess.get("options") or {}
        rows = []
        for o in getattr(spec, "options", []):
            cur = opts.get(o["key"], o["default"])
            row = []
            for val, en, ar in o["choices"]:
                mark = "● " if val == cur else "○ "
                row.append((mark + (ar if lang == "ar" else en), f"opt:{o['key']}:{val}"))
            rows.append(row)
        rows.append([("▶ " + ("ابدأ" if lang == "ar" else "Start"), "run")])
        rows.append([(t(lang, "cancel"), f"tool:{spec.key}")])
        return rows

    # ------------------------------------------------------------- callbacks
    def handle_callback(self, cb: dict):
        chat_id = cb["message"]["chat"]["id"]
        data = cb.get("data", "")
        sess = storage.load_session(chat_id)
        lang = sess.get("lang", "ar")
        self.client.answer_callback_query(cb["id"])

        if data == "home":
            sess["state"] = "home"
            storage.save_session(chat_id, sess)
            self.show_home(chat_id, lang)
        elif data == "lang":
            sess["lang"] = "en" if lang == "ar" else "ar"
            storage.save_session(chat_id, sess)
            self.show_home(chat_id, sess["lang"])
        elif data.startswith("cat:"):
            self.show_category(chat_id, lang, int(data.split(":")[1]))
        elif data.startswith("tool:"):
            self.show_tool(chat_id, lang, data.split(":", 1)[1])
        elif data.startswith("wz:"):
            _, wkey, wval = data.split(":", 2)
            if sess.get("state") == "wizard":
                self.wizard_answer(chat_id, sess, wkey, wval)
        elif data.startswith("opt:"):
            _, okey, oval = data.split(":", 2)
            spec = get_tool(sess.get("tool"))
            if spec is not None and sess.get("state") == "confirm":
                for o in spec.options:
                    if o["key"] == okey:
                        for val, _, _ in o["choices"]:
                            if str(val) == oval:
                                sess.setdefault("options", {})[okey] = val
                storage.save_session(chat_id, sess)
                mid = cb["message"].get("message_id")
                self.client.edit_message_reply_markup(
                    chat_id, mid, reply_markup=kb(self.confirm_rows(lang, spec, sess)))
        elif data == "run":
            spec0 = get_tool(sess.get("tool"))
            if sess.get("state") != "confirm" or not (sess.get("uploads") or (spec0 and spec0.wizard)):
                self.show_home(chat_id, lang)
                return
            self.start_job(chat_id, sess)
        elif data == "another":
            key = sess.get("tool")
            if key:
                self.show_tool(chat_id, lang, key)
            else:
                self.show_home(chat_id, lang)

    # ------------------------------------------------------------- execution
    def start_job(self, chat_id, sess):
        lang = sess.get("lang", "ar")
        key = sess["tool"]
        spec = get_tool(key)
        sess["state"] = "processing"
        storage.save_session(chat_id, sess)
        progress = self.client.send_message(chat_id, t(lang, "processing"))
        progress_id = progress.get("message_id") if isinstance(progress, dict) else None
        uploads = list(sess["uploads"])
        workdir = sess["workdir"]
        options = dict(sess.get("options") or {})

        low_mem = os.environ.get("DRAWINGER_LOW_MEM") == "1"

        def _children_of(pid):
            try:
                with open(f"/proc/{pid}/task/{pid}/children") as fh:
                    return fh.read().split()
            except Exception:  # noqa: BLE001
                return []

        def work():
            if low_mem:
                # isolated subprocess with an RSS watchdog: an engine that
                # swells past the cap is killed BEFORE the host's cgroup OOM
                # can take the whole service down. The user gets an honest
                # failure message and every other session survives.
                import json as _json
                import subprocess as _sp
                payload = os.path.join(workdir, "payload.json")
                _json.dump({"uploads": uploads, "options": options,
                            "workdir": workdir}, open(payload, "w"))
                # kill the child when child tree + our own live RSS approach
                # the host's 512MB cgroup limit — never let the service die.
                cap_mb = int(os.environ.get("DRAWINGER_TOTAL_CAP_MB", "508"))
                poll_s = float(os.environ.get("DRAWINGER_RSS_POLL_S", "0.15"))

                def _self_rss_mb():
                    try:
                        with open("/proc/self/status") as fh:
                            return next((int(l.split()[1]) for l in fh
                                         if l.startswith("VmRSS")), 0) // 1024
                    except Exception:  # noqa: BLE001
                        return 0

                proc = _sp.Popen(
                    [sys.executable, "-m", "bot.jobrunner", key, payload],
                    stdout=_sp.DEVNULL, stderr=_sp.PIPE, text=True)
                t0 = time.time()
                killed = None

                def _tree_rss_mb(pid):
                    total = 0
                    for p in (pid, *_children_of(pid)):
                        try:
                            with open(f"/proc/{p}/status") as fh:
                                total += next((int(l.split()[1]) for l in fh
                                               if l.startswith("VmRSS")), 0)
                        except Exception:  # noqa: BLE001
                            pass
                    return total // 1024

                while True:
                    rc = proc.poll()
                    if rc is not None:
                        break
                    if time.time() - t0 > self.JOB_TIMEOUT_S + 60:
                        killed = "timeout"
                        proc.kill()
                        break
                    rss = _tree_rss_mb(proc.pid)
                    if rss and rss + _self_rss_mb() > cap_mb:
                        killed = "oom"
                        proc.kill()
                        break
                    time.sleep(poll_s)
                try:
                    _, err_out = proc.communicate(timeout=10)
                except Exception:  # noqa: BLE001
                    err_out = ""
                if killed:
                    raise RuntimeError(killed)
                rpath = os.path.join(workdir, "result.json")
                if os.path.isfile(rpath):
                    data = _json.load(open(rpath))
                    if data.get("ok"):
                        return data["result"]
                    if data.get("error") == "memory":
                        raise RuntimeError("oom")
                    raise RuntimeError(str(data.get("error"))[:200])
                if proc.returncode in (-9, 137, 3):
                    raise RuntimeError("oom")
                tail = (err_out or "").strip().splitlines()
                raise RuntimeError((tail[-1] if tail else f"exit {proc.returncode}")[:200])
            try:
                return spec.run(uploads, options, workdir)
            finally:
                pass

        def done(result):
            try:
                self.deliver(chat_id, lang, key, result)
                log.info("job done chat=%s tool=%s files=%d", chat_id, key,
                         len(result.get("files", [])))
                _joblog(key, "done", files=len(result.get("files", [])))
            except Exception as exc:
                log.exception("deliver failed chat=%s tool=%s", chat_id, key)
                _joblog(key, "deliver_failed", err=str(exc)[:160])
                raise

        def failed(exc):
            log.warning("job failed chat=%s tool=%s err=%s", chat_id, key, str(exc)[:160])
            _joblog(key, "failed", err=str(exc)[:160])
            reason = str(exc)
            if reason == "oom":
                self.client.send_message(chat_id, t(lang, "failed_oom"))
            else:
                self.client.send_message(chat_id, t(lang, "failed", reason=reason[:200]))
            s = storage.load_session(chat_id)
            s["state"] = "await_upload"
            storage.save_session(chat_id, s)

        def timeout():
            # job is still churning past the limit: tell the user, free the
            # session. (The worker thread itself cannot be killed; if the job
            # later finishes, its result is still delivered.)
            s = storage.load_session(chat_id)
            # only fire if the session is still processing THIS job — a stale
            # timer must never interrupt a newer job's slot
            if s.get("state") == "processing" and s.get("workdir") == workdir:
                log.warning("job timeout for chat %s tool %s", chat_id, key)
                _joblog(key, "timeout")
                self.client.send_message(chat_id, t(lang, "job_timeout"))
                s["state"] = "await_upload"
                storage.save_session(chat_id, s)

        import threading
        threading.Timer(self.JOB_TIMEOUT_S, timeout).start()
        self.jobs.submit(work, on_done=done, on_error=failed)

    def deliver(self, chat_id, lang, key, result: dict):
        spec = get_tool(key)
        report = result.get("report", {})
        status = report.get("status", "ok")
        if status.startswith("fail"):
            self.client.send_message(
                chat_id, t(lang, "failed",
                           reason="; ".join(report.get("warnings", ["QA failed"]))[:200]))
        preview = result.get("preview")
        if preview and os.path.isfile(preview):
            self.client.send_photo(chat_id, preview,
                                   caption=t(lang, "done"))
        warnings = [w for w in report.get("warnings", []) if w]
        if warnings:
            self.client.send_message(
                chat_id, t(lang, "warnings_note",
                           warnings="\n".join("• " + w for w in warnings[:4])))
        for f in result.get("files", []):
            p = f.get("path")
            if p and os.path.isfile(p) and p != preview:
                self.client.send_document(chat_id, p, caption=f.get("label"))
        name = (spec.name_ar if lang == "ar" else spec.name_en) if spec else key
        self.client.send_message(
            chat_id, f"✅ {name}",
            reply_markup=kb([[(t(lang, "another"), "another")],
                             [(t(lang, "main_menu"), "home")]]))
        s = storage.load_session(chat_id)
        s["state"] = "await_upload"
        storage.save_session(chat_id, s)
