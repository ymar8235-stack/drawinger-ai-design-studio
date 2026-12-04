"""Drawinger user system: Firebase Auth admin side (server only, free Spark tier).

What it does
  - lists the people who registered in the app (email/password or Google)
  - sends Ahmed a Telegram alert for every NEW sign-up (stateless, see below)
  - disables / deletes an account on his command

Why this shape
  - It talks to the Identity Toolkit admin REST API with a service account, using
    only the standard library plus `cryptography` (to sign the RS256 token request).
    No Cloud Functions, no Blaze plan, no card: the free Spark tier covers Auth.
  - The app itself holds no admin credential. Only this server does, and only as an
    environment variable (FIREBASE_SA_JSON or FIREBASE_SA_B64), never in the repo.
  - Stateless "already told him" memory: after an alert is sent, the user gets the
    custom attribute {"n":1} inside Firebase itself. Render's free disk is wiped on
    restart, so nothing local is trusted. A user is alerted again only if the mark
    failed to save (at-least-once, never silently lost).
  - Not tied to one project: the project id comes from the service-account file
    (or FIREBASE_PROJECT_ID). Point it at a new project by swapping the env var.

Env vars (all optional; unset = feature idle, bot unchanged)
  FIREBASE_SA_JSON | FIREBASE_SA_B64   service-account key (JSON text, or base64 of it)
  FIREBASE_SERVICE_ACCOUNT             same key, accepted as a fallback name (what Render holds)
  FIREBASE_PROJECT_ID                  override; default = project_id in the key
  FIREBASE_AUTH_BASE                   test only: emulator base URL. Skips OAuth.
  USERS_POLL_SECONDS                   default 60 (minimum 20)
"""
from __future__ import annotations

import base64
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger("drawinger.users")

SCOPE = "https://www.googleapis.com/auth/identitytoolkit"
DEFAULT_TOKEN_URL = "https://oauth2.googleapis.com/token"
DEFAULT_API = "https://identitytoolkit.googleapis.com"
MARK = json.dumps({"n": 1}, separators=(",", ":"))
TIMEOUT = 30


class UsersError(RuntimeError):
    pass


def _b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def load_service_account(env=None):
    """Returns the key dict or None when not configured. Never logs the key."""
    env = os.environ if env is None else env
    raw = env.get("FIREBASE_SA_JSON", "").strip()
    if not raw:
        raw = env.get("FIREBASE_SERVICE_ACCOUNT", "").strip()
    if not raw and env.get("FIREBASE_SA_B64", "").strip():
        try:
            raw = base64.b64decode(env["FIREBASE_SA_B64"].strip()).decode("utf-8")
        except Exception as exc:  # noqa: BLE001
            raise UsersError("FIREBASE_SA_B64 is not valid base64") from exc
    if not raw:
        return None
    try:
        sa = json.loads(raw)
    except ValueError as exc:
        raise UsersError("service account is not valid JSON") from exc
    for k in ("client_email", "private_key"):
        if not isinstance(sa.get(k), str) or not sa[k]:
            raise UsersError("service account is missing " + k)
    return sa


def sign_jwt(sa: dict, now: int, token_url: str = DEFAULT_TOKEN_URL) -> str:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    head = _b64u(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
    claims = _b64u(json.dumps({"iss": sa["client_email"], "scope": SCOPE, "aud": token_url,
                               "iat": now, "exp": now + 3600}, separators=(",", ":")).encode())
    key = serialization.load_pem_private_key(sa["private_key"].encode(), password=None)
    sig = key.sign((head + "." + claims).encode(), padding.PKCS1v15(), hashes.SHA256())
    return head + "." + claims + "." + _b64u(sig)


class FirebaseUsers:
    def __init__(self, sa=None, project_id=None, api_base=None, token_url=None, emulator=False):
        self.sa = sa
        self.project_id = project_id or (sa or {}).get("project_id") or ""
        self.emulator = emulator
        self.api = (api_base or DEFAULT_API).rstrip("/")
        self.token_url = token_url or (sa or {}).get("token_uri") or DEFAULT_TOKEN_URL
        self._tok = None
        self._exp = 0.0
        self._lock = threading.Lock()

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        emu = env.get("FIREBASE_AUTH_BASE", "").strip()
        sa = load_service_account(env)
        pid = env.get("FIREBASE_PROJECT_ID", "").strip()
        if emu:
            if not pid:
                return None
            return cls(None, pid, emu, None, emulator=True)
        if not sa:
            return None
        return cls(sa, pid or sa.get("project_id"))

    def configured(self) -> bool:
        return bool(self.project_id)

    # ------------------------------------------------------------- transport
    def _token(self) -> str:
        if self.emulator:
            return "owner"
        with self._lock:
            now = time.time()
            if self._tok and now < self._exp - 120:
                return self._tok
            body = urllib.parse.urlencode({
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": sign_jwt(self.sa, int(now), self.token_url)}).encode()
            try:
                with urllib.request.urlopen(urllib.request.Request(self.token_url, data=body),
                                            timeout=TIMEOUT) as r:
                    out = json.loads(r.read().decode())
            except urllib.error.HTTPError as exc:
                raise UsersError("token request refused (%s)" % exc.code) from None
            self._tok = out["access_token"]
            self._exp = now + int(out.get("expires_in", 3600))
            return self._tok

    def _call(self, method, path, body=None, query=None):
        url = "%s/v1/projects/%s/%s" % (self.api, self.project_id, path)
        if query:
            url += "?" + urllib.parse.urlencode(query)
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": "Bearer " + self._token(), "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                raw = r.read().decode() or "{}"
        except urllib.error.HTTPError as exc:
            # Never include the response body: it can echo request details.
            raise UsersError("%s %s -> HTTP %s" % (method, path.split("?")[0], exc.code)) from None
        return json.loads(raw)

    # ------------------------------------------------------------- operations
    def list_users(self) -> list:
        out, token = [], None
        while True:
            q = {"maxResults": 1000}
            if token:
                q["nextPageToken"] = token
            res = self._call("GET", "accounts:batchGet", query=q)
            out += [normalize(u) for u in res.get("users", [])]
            token = res.get("nextPageToken")
            if not token:
                break
        out.sort(key=lambda u: u["created"], reverse=True)
        return out

    def find(self, who: str):
        """Look up by uid or email. Returns normalized user or None."""
        who = who.strip()
        key = "email" if "@" in who else "localId"
        res = self._call("POST", "accounts:lookup", {key: [who]})
        us = res.get("users") or []
        return normalize(us[0]) if us else None

    def set_disabled(self, uid: str, disabled: bool):
        self._call("POST", "accounts:update", {"localId": uid, "disableUser": bool(disabled)})

    def delete(self, uid: str):
        self._call("POST", "accounts:delete", {"localId": uid})

    def mark_notified(self, uid: str):
        self._call("POST", "accounts:update", {"localId": uid, "customAttributes": MARK})


def normalize(u: dict) -> dict:
    prov = [p.get("providerId", "") for p in u.get("providerUserInfo", [])]
    kind = "Google" if "google.com" in prov else ("Email" if "password" in prov or not prov else ",".join(prov))
    try:
        ca = json.loads(u.get("customAttributes") or "{}")
    except ValueError:
        ca = {}
    return {"uid": u.get("localId", ""), "email": u.get("email", ""), "name": u.get("displayName", ""),
            "kind": kind, "disabled": bool(u.get("disabled")),
            "created": int(u.get("createdAt") or 0), "last": int(u.get("lastLoginAt") or 0),
            "notified": bool(ca.get("n"))}


def new_users(users: list) -> list:
    """Oldest first, so alerts arrive in sign-up order."""
    return sorted([u for u in users if not u["notified"]], key=lambda u: u["created"])


class Notifier(threading.Thread):
    """Polls Firebase and tells the admin chat about each new account."""

    def __init__(self, fb: FirebaseUsers, send, interval=60):
        super().__init__(daemon=True)
        self.fb, self.send = fb, send  # send(user) -> None, raises on failure
        self.interval = max(20, int(interval))
        self.stop = threading.Event()
        self.last_error = None

    def poll_once(self) -> int:
        sent = 0
        for u in new_users(self.fb.list_users()):
            try:
                self.send(u)
            except Exception:  # noqa: BLE001
                log.exception("alert failed; will retry next poll")
                break
            try:
                self.fb.mark_notified(u["uid"])
            except Exception:  # noqa: BLE001
                log.exception("could not mark %s as notified; may alert again", u["uid"])
            sent += 1
        return sent

    def run(self):
        while not self.stop.is_set():
            try:
                self.poll_once()
                self.last_error = None
            except Exception as exc:  # noqa: BLE001
                self.last_error = type(exc).__name__
                log.error("poll failed: %s", exc)
            self.stop.wait(self.interval)
