"""Google OpenID Connect for the local Claims UI."""

import base64
import hashlib
from secrets import compare_digest, token_urlsafe
from threading import Lock
from time import monotonic
from urllib.parse import urlencode, urlsplit

LOGIN_TTL = 600
SESSION_TTL = 28800


class GoogleLogin:
    def __init__(self, client_id, client_secret, redirect_uri):
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri
        parsed = urlsplit(redirect_uri)
        self.origin = f"{parsed.scheme}://{parsed.netloc}"
        self.secure_cookie = parsed.scheme == "https"
        if (
            parsed.path != "/auth/google/callback"
            or not parsed.hostname
            or parsed.username
            or parsed.query
            or parsed.fragment
            or not (self.secure_cookie or (parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}))
        ):
            raise ValueError("Google redirect URI must point to /auth/google/callback over HTTPS or local HTTP")
        self._pending = {}
        self._sessions = {}
        self._lock = Lock()

    def _save(self, records, key, value, ttl):
        now = monotonic()
        with self._lock:
            for expired in [key for key, (_, expiry) in records.items() if expiry <= now]:
                del records[expired]
            records[key] = (value, now + ttl)

    def begin(self):
        state, verifier, nonce = (token_urlsafe(32) for _ in range(3))
        self._save(self._pending, state, (verifier, nonce), LOGIN_TTL)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        query = urlencode({
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": "openid",
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        })
        return state, "https://accounts.google.com/o/oauth2/v2/auth?" + query

    def complete(self, cookie_state, state, code):
        if not (cookie_state and state and code and compare_digest(cookie_state.encode(), state.encode())):
            raise ValueError("Invalid sign-in state")
        with self._lock:
            pending = self._pending.pop(state, None)
        if not pending or pending[1] <= monotonic():
            raise ValueError("Sign-in expired")
        verifier, nonce = pending[0]
        subject = self._verify_google(code, verifier, nonce)
        session = token_urlsafe(32)
        self._save(self._sessions, session, subject, SESSION_TTL)
        return session

    def _verify_google(self, code, verifier, nonce):
        import requests
        from google.auth import exceptions
        from google.auth.transport.requests import Request
        from google.oauth2 import id_token

        try:
            response = requests.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "redirect_uri": self.redirect_uri,
                    "grant_type": "authorization_code",
                    "code": code,
                    "code_verifier": verifier,
                },
                timeout=10,
            )
            response.raise_for_status()
            claims = id_token.verify_oauth2_token(
                response.json()["id_token"], Request(), self.client_id
            )
            if claims.get("nonce") != nonce or not claims.get("sub"):
                raise ValueError("Invalid identity claims")
            return claims["sub"]
        except (requests.RequestException, exceptions.GoogleAuthError, KeyError, ValueError) as error:
            raise ValueError("Google sign-in could not be verified") from error

    def subject(self, session):
        with self._lock:
            entry = self._sessions.get(session)
            return entry[0] if entry and entry[1] > monotonic() else None

    def revoke(self, session):
        with self._lock:
            self._sessions.pop(session, None)
