"""Run a local HTTP API for the synthetic claim workflow."""

import argparse
import json
import logging
import os
import re
import sqlite3
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from .agents import ClaimInputError
from .auth import GoogleLogin, LOGIN_TTL, SESSION_TTL
from .storage import ReportStore
from .workflow import load_policies, run

MAX_BODY_BYTES = 65536
UI_ASSETS = {
    "/": ("index.html", "text/html"),
    "/login": ("login.html", "text/html"),
    "/architecture": ("architecture.html", "text/html"),
    "/ui/architecture.css": ("architecture.css", "text/css"),
    "/ui/architecture.js": ("architecture.js", "text/javascript"),
    "/ui/style.css": ("style.css", "text/css"),
    "/ui/app.js": ("app.js", "text/javascript"),
}


def make_server(host, port, policies, model=None, *, workflow=run, db_path=":memory:", auth=None):
    store = ReportStore(db_path)

    class ClaimServer(ThreadingHTTPServer):
        daemon_threads = False

        def server_close(self):
            super().server_close()
            store.close()

    class ClaimHandler(BaseHTTPRequestHandler):
        timeout = 10

        def send_json(self, status, payload, location=None):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            if location:
                self.send_header("Location", location)
            self.end_headers()
            self.wfile.write(body)

        def send_error_json(self, status, code, message):
            self.send_json(status, {"error": {"code": code, "message": message}})

        def log_request(self, code="-", size="-"):
            if urlsplit(self.path).path != "/auth/google/callback":
                super().log_request(code, size)

        def cookie(self, name):
            cookies = SimpleCookie()
            try:
                cookies.load(self.headers.get("Cookie", ""))
            except CookieError:
                return None
            return cookies[name].value if name in cookies else None

        def redirect(self, location, *cookies):
            self.send_response(303)
            self.send_header("Location", location)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            for name, value, age in cookies:
                secure = "; Secure" if auth.secure_cookie else ""
                self.send_header("Set-Cookie", f"{name}={value}; Path=/; Max-Age={age}; HttpOnly; SameSite=Lax{secure}")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def auth_page(self, path):
            if path == "/auth/google":
                state, url = auth.begin()
                self.redirect(url, ("claims_state", state, LOGIN_TTL))
            elif path == "/auth/google/callback":
                query = parse_qs(urlsplit(self.path).query)
                try:
                    session = auth.complete(
                        self.cookie("claims_state"), query.get("state", [None])[0],
                        query.get("code", [None])[0],
                    )
                except ValueError:
                    self.redirect("/login?failed=1", ("claims_state", "", 0))
                else:
                    auth.revoke(self.cookie("claims_session"))
                    self.redirect("/", ("claims_state", "", 0), ("claims_session", session, SESSION_TTL))
            else:
                return False
            return True

        def do_GET(self):
            path = urlsplit(self.path).path
            owner = auth.subject(self.cookie("claims_session")) if auth else None
            if auth and self.auth_page(path):
                return
            if path == "/login" and (not auth or owner):
                self.redirect("/")
                return
            if auth and not owner:
                if path in {"/", "/architecture"}:
                    self.redirect("/login")
                    return
                if path.startswith("/claims/"):
                    self.send_error_json(401, "SIGN_IN_REQUIRED", "Sign in to open a report")
                    return
            if path in UI_ASSETS:
                filename, content_type = UI_ASSETS[path]
                body = (Path(__file__).with_name("ui") / filename).read_bytes()
                if path == "/" and auth:
                    body = body.replace(b'</nav>', b'<form action="/logout" method="post"><button type="submit">Sign out</button></form></nav>', 1)
                if path == "/login" and urlsplit(self.path).query == "failed=1":
                    body = body.replace(b'</section>', b'<p role="alert">Sign-in failed or was canceled. Please try again.</p></section>', 1)
                self.send_response(200)
                self.send_header("Content-Type", f"{content_type}; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            prefix = "/claims/"
            if path.startswith(prefix):
                report_id = path[len(prefix):]
                try:
                    report = store.get(report_id, owner)
                except sqlite3.Error:
                    logging.exception("Could not read claim report")
                    self.send_error_json(500, "INTERNAL_ERROR", "Claim report could not be read")
                    return
                if report is not None:
                    self.send_json(200, report)
                    return
            self.send_error_json(404, "NOT_FOUND", "Claim report or route not found")

        def do_POST(self):
            path = urlsplit(self.path).path
            session = self.cookie("claims_session") if auth else None
            owner = auth.subject(session) if auth else None
            if auth and path == "/logout":
                if self.headers.get("Origin") != auth.origin:
                    self.send_error_json(403, "INVALID_ORIGIN", "Use the sign-out button")
                    return
                auth.revoke(session)
                self.redirect("/login", ("claims_session", "", 0))
                return
            if path != "/claims":
                self.send_error_json(404, "NOT_FOUND", "Route not found")
                return
            if auth and not owner:
                self.send_error_json(401, "SIGN_IN_REQUIRED", "Sign in to submit a claim")
                return
            if auth and self.headers.get_content_type() != "application/json":
                self.send_error_json(400, "INVALID_REQUEST", "Use application/json")
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= MAX_BODY_BYTES:
                    raise ValueError("Request body must be between 1 and 65536 bytes")
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload, dict) or not isinstance(payload.get("document"), str):
                    raise ValueError("document must be a string")
            except (ValueError, UnicodeError) as error:
                self.send_error_json(400, "INVALID_REQUEST", str(error))
                return
            try:
                result = workflow(payload["document"], policies, model)
            except ClaimInputError as error:
                self.send_error_json(400, "INVALID_CLAIM", str(error))
                return
            except Exception:
                logging.exception("Claim workflow failed")
                self.send_error_json(500, "INTERNAL_ERROR", "Claim processing failed")
                return
            report_id = uuid4().hex
            report = {**result, "report_id": report_id}
            try:
                store.save(report, owner)
            except sqlite3.Error:
                logging.exception("Could not save claim report")
                self.send_error_json(500, "INTERNAL_ERROR", "Claim report could not be saved")
                return
            self.send_json(201, report, location=f"/claims/{report_id}")

    try:
        return ClaimServer((host, port), ClaimHandler)
    except OSError:
        store.close()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--policies", type=Path, default=Path("examples/policies.json"))
    parser.add_argument("--ollama-model")
    parser.add_argument("--db", default="claims.db", help="SQLite path or :memory:")
    args = parser.parse_args()
    client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
    redirect_uri = os.getenv("GOOGLE_REDIRECT_URI", f"http://localhost:{args.port}/auth/google/callback")
    if bool(client_id) != bool(client_secret):
        parser.error("Set both GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET")
    if client_id and not re.fullmatch(r"[A-Za-z0-9_-]+\.apps\.googleusercontent\.com", client_id):
        parser.error("GOOGLE_CLIENT_ID must be the Client ID of a Google OAuth Web application")
    if client_secret.startswith("<") or client_secret.casefold() in {"your-client-secret", "client-secret"}:
        parser.error("Replace the GOOGLE_CLIENT_SECRET placeholder with the secret from the same OAuth client")
    try:
        policies = load_policies(args.policies)
        auth = GoogleLogin(client_id, client_secret, redirect_uri) if client_id else None
        if auth:
            import google.oauth2.id_token
            import google.auth.transport.requests
        server = make_server("127.0.0.1", args.port, policies, args.ollama_model, db_path=args.db, auth=auth)
    except ImportError:
        parser.error("Install the Google sign-in dependencies with python -m pip install -r requirements-auth.txt")
    except (OSError, ValueError, OverflowError, sqlite3.Error) as error:
        parser.error(str(error))
    with server:
        address = auth.origin if auth else f"http://127.0.0.1:{server.server_port}"
        print(f"Claims API listening on {address}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
