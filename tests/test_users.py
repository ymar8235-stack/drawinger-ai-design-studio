"""Tests for bot/users.py and the user commands in bot/app.py.
Offline tests always run. The emulator test runs when FIREBASE_AUTH_EMULATOR is set
(e.g. http://127.0.0.1:9099) and exercises the real Auth emulator."""
import base64, http.server, json, os, sys, threading, unittest, urllib.parse, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("ADMIN_CHAT_ID", "111")
from bot import users as U
from bot.app import BotApp
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PEM = KEY.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                        serialization.NoEncryption()).decode()
def make_sa(url="http://x/token"):
    return {"type": "service_account", "project_id": "demo-proj", "client_email": "bot@demo-proj.iam.gserviceaccount.com",
            "private_key": PEM, "token_uri": url}

class FakeTG:
    def __init__(self): self.sent = []; self.edits = []
    def send_message(self, chat_id, text, reply_markup=None, parse_mode="Markdown"): self.sent.append((chat_id, text, reply_markup))
    def edit_message_text(self, chat_id, mid, text, reply_markup=None): self.edits.append((chat_id, mid, text, reply_markup))
    def answer_callback_query(self, *a, **k): pass

class FakeFB:
    project_id = "p"
    def __init__(self, users): self.u = {x["uid"]: dict(x) for x in users}; self.calls = []
    def configured(self): return True
    def list_users(self): return sorted(self.u.values(), key=lambda x: -x["created"])
    def find(self, who): return next((x for x in self.u.values() if who in (x["uid"], x["email"])), None)
    def set_disabled(self, uid, d): self.calls.append(("dis", uid, d)); self.u[uid]["disabled"] = d
    def delete(self, uid): self.calls.append(("del", uid)); self.u.pop(uid)
    def mark_notified(self, uid): self.calls.append(("mark", uid)); self.u[uid]["notified"] = True
def usr(uid, email, created, notified=False, kind="Email"):
    return {"uid": uid, "email": email, "name": "", "kind": kind, "disabled": False, "created": created, "last": created, "notified": notified}

class TokenServer:
    def __init__(self):
        outer = self; self.assertions = []
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(s, *a): pass
            def do_POST(s):
                body = urllib.parse.parse_qs(s.rfile.read(int(s.headers["Content-Length"])).decode())
                outer.assertions.append(body)
                s.send_response(200); s.send_header("Content-Type", "application/json"); s.end_headers()
                s.wfile.write(json.dumps({"access_token": "tok123", "expires_in": 3600}).encode())
        self.srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d/token" % self.srv.server_port

class T(unittest.TestCase):
    def test_config_absent_means_idle(self):
        self.assertIsNone(U.FirebaseUsers.from_env({}))
        self.assertIsNone(U.load_service_account({}))
    def test_sa_via_b64_and_missing_fields(self):
        sa = make_sa()
        self.assertEqual(U.load_service_account({"FIREBASE_SA_B64": base64.b64encode(json.dumps(sa).encode()).decode()})["project_id"], "demo-proj")
        with self.assertRaises(U.UsersError): U.load_service_account({"FIREBASE_SA_JSON": "{}"})
        with self.assertRaises(U.UsersError): U.load_service_account({"FIREBASE_SA_JSON": "nope"})
        self.assertEqual(U.FirebaseUsers.from_env({"FIREBASE_SA_JSON": json.dumps(sa), "FIREBASE_PROJECT_ID": "other"}).project_id, "other")
    def test_sa_via_service_account_env(self):
        sa = make_sa()
        self.assertEqual(U.load_service_account({"FIREBASE_SERVICE_ACCOUNT": json.dumps(sa)})["project_id"], "demo-proj")
    def test_jwt_is_valid_rs256_with_right_claims(self):
        j = U.sign_jwt(make_sa(), 1000, "http://x/token"); h, c, s = j.split(".")
        pad = lambda x: x + "=" * (-len(x) % 4)
        claims = json.loads(base64.urlsafe_b64decode(pad(c)))
        self.assertEqual((claims["iss"], claims["scope"], claims["aud"], claims["exp"] - claims["iat"]),
                         ("bot@demo-proj.iam.gserviceaccount.com", U.SCOPE, "http://x/token", 3600))
        KEY.public_key().verify(base64.urlsafe_b64decode(pad(s)), (h + "." + c).encode(), padding.PKCS1v15(), hashes.SHA256())
    def test_token_exchange_and_cache(self):
        ts = TokenServer(); fb = U.FirebaseUsers(make_sa(ts.url))
        self.assertEqual(fb._token(), "tok123"); self.assertEqual(fb._token(), "tok123")
        self.assertEqual(len(ts.assertions), 1, "cached")
        self.assertEqual(ts.assertions[0]["grant_type"], ["urn:ietf:params:oauth:grant-type:jwt-bearer"])
    def test_normalize(self):
        g = U.normalize({"localId": "a", "email": "g@x.com", "createdAt": "5", "providerUserInfo": [{"providerId": "google.com"}], "customAttributes": '{"n":1}'})
        self.assertEqual((g["kind"], g["created"], g["notified"]), ("Google", 5, True))
        self.assertEqual(U.normalize({"localId": "b", "providerUserInfo": [{"providerId": "password"}]})["kind"], "Email")
    def test_notifier_alerts_new_oldest_first_marks_and_is_idempotent(self):
        fb = FakeFB([usr("a", "a@x", 3), usr("b", "b@x", 1), usr("c", "c@x", 2, notified=True)])
        got = []; n = U.Notifier(fb, lambda u: got.append(u["uid"]))
        self.assertEqual(n.poll_once(), 2); self.assertEqual(got, ["b", "a"])
        self.assertEqual(n.poll_once(), 0); self.assertEqual(got, ["b", "a"])
    def test_failed_alert_not_marked_and_retried(self):
        fb = FakeFB([usr("a", "a@x", 1)]); ok = {"v": False}
        def send(u):
            if not ok["v"]: raise RuntimeError("telegram down")
        n = U.Notifier(fb, send)
        self.assertEqual(n.poll_once(), 0); self.assertNotIn(("mark", "a"), fb.calls)
        ok["v"] = True; self.assertEqual(n.poll_once(), 1); self.assertIn(("mark", "a"), fb.calls)
    def test_bot_commands(self):
        tg = FakeTG(); fb = FakeFB([usr("u1", "one@x.com", 2), usr("u2", "two@x.com", 1)]); app = BotApp(tg, users=fb)
        msg = lambda t, c=111: app.handle_update({"message": {"chat": {"id": c}, "text": t}})
        msg("/users"); self.assertIn("المستخدمون: 2", tg.sent[-1][1])
        msg("/disable one@x.com"); self.assertEqual(fb.calls[-1], ("dis", "u1", True))
        msg("/enable one@x.com"); self.assertEqual(fb.calls[-1], ("dis", "u1", False))
        n = len(fb.calls); msg("/delete two@x.com")
        self.assertEqual(len(fb.calls), n, "delete needs a confirm tap"); self.assertIn("نهائيًا", tg.sent[-1][1])
        cb = lambda d: app.handle_update({"callback_query": {"id": "1", "data": d, "message": {"chat": {"id": 111}, "message_id": 9}}})
        cb("dc:u2"); self.assertEqual(fb.calls[-1], ("del", "u2")); self.assertNotIn("u2", fb.u)
        msg("/delete nobody@x.com"); self.assertIn("مفيش", tg.sent[-1][1])
    def test_only_admin_can_control(self):
        tg = FakeTG(); fb = FakeFB([usr("u1", "one@x.com", 1)]); app = BotApp(tg, users=fb)
        app.handle_update({"message": {"chat": {"id": 999}, "text": "/delete one@x.com"}})
        app.handle_update({"callback_query": {"id": "1", "data": "dc:u1", "message": {"chat": {"id": 999}, "message_id": 1}}})
        self.assertEqual(fb.calls, []); self.assertIn("u1", fb.u)
    def test_unconfigured_is_polite(self):
        tg = FakeTG(); app = BotApp(tg, users=None); app.users = None
        app.handle_update({"message": {"chat": {"id": 111}, "text": "/users"}})
        self.assertIn("لسه متوصلش", tg.sent[-1][1])
    def test_alert_text_and_buttons(self):
        tg = FakeTG(); app = BotApp(tg, users=FakeFB([])); app.alert_user(usr("u1", "new@x.com", 1700000000000, kind="Google"))
        chat, text, kb = tg.sent[0]; self.assertEqual(chat, 111)
        self.assertIn("new@x.com", text); self.assertIn("Google", text)
        datas = [b["callback_data"] for row in kb["inline_keyboard"] for b in row]
        self.assertIn("ud:u1", datas); self.assertIn("dx:u1", datas)
        self.assertTrue(all(len(d.encode()) <= 64 for d in datas))

EMU = os.environ.get("FIREBASE_AUTH_EMULATOR")
@unittest.skipUnless(EMU, "set FIREBASE_AUTH_EMULATOR to run")
class Emulator(unittest.TestCase):
    def test_full_cycle(self):
        pid = "demo-drawinger"; key = "k"
        def signup(email):
            r = urllib.request.Request("%s/identitytoolkit.googleapis.com/v1/accounts:signUp?key=%s" % (EMU, key),
                data=json.dumps({"email": email, "password": "secret123", "returnSecureToken": True}).encode(), headers={"Content-Type": "application/json"})
            return json.loads(urllib.request.urlopen(r).read())["localId"]
        # clear
        urllib.request.urlopen(urllib.request.Request("%s/emulator/v1/projects/%s/accounts" % (EMU, pid), method="DELETE"))
        fb = U.FirebaseUsers.from_env({"FIREBASE_AUTH_BASE": EMU + "/identitytoolkit.googleapis.com", "FIREBASE_PROJECT_ID": pid})
        self.assertEqual(fb.list_users(), [])
        a = signup("a@test.com"); b = signup("b@test.com")
        alerts = []; n = U.Notifier(fb, lambda u: alerts.append(u["email"]))
        self.assertEqual(n.poll_once(), 2); self.assertEqual(sorted(alerts), ["a@test.com", "b@test.com"])
        self.assertEqual(n.poll_once(), 0, "marks persisted inside Firebase")
        c = signup("c@test.com"); self.assertEqual(n.poll_once(), 1); self.assertEqual(alerts[-1], "c@test.com")
        self.assertEqual(len(fb.list_users()), 3)
        fb.set_disabled(a, True); self.assertTrue(fb.find("a@test.com")["disabled"])
        # disabled user can no longer sign in
        try:
            urllib.request.urlopen(urllib.request.Request("%s/identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=k" % EMU,
                data=json.dumps({"email": "a@test.com", "password": "secret123", "returnSecureToken": True}).encode(), headers={"Content-Type": "application/json"}))
            self.fail("disabled user signed in")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 400)
        fb.set_disabled(a, False); self.assertFalse(fb.find(a)["disabled"])
        fb.delete(b); self.assertIsNone(fb.find("b@test.com")); self.assertEqual(len(fb.list_users()), 2)

if __name__ == "__main__":
    unittest.main(verbosity=2)
