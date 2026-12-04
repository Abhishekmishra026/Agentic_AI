import json
import unittest
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlencode, urlsplit

from claims.api import make_server
from claims.auth import GoogleLogin
from claims.workflow import load_policies

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class TestClaimsAPI(unittest.TestCase):
    def start_server(self, **kwargs):
        policies = load_policies(EXAMPLES / "policies.json")
        server = make_server("127.0.0.1", 0, policies, **kwargs)
        self.addCleanup(server.server_close)
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        worker.start()
        self.addCleanup(worker.join, 5)
        self.addCleanup(server.shutdown)
        self.port = server.server_port

    def request(self, method, path, body=None):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            connection.request(method, path, body=body, headers={"Content-Type": "application/json"})
            response = connection.getresponse()
            self.assertEqual(response.getheader("Content-Type"), "application/json")
            return response.status, response.getheader("Location"), json.loads(response.read())
        finally:
            connection.close()

    def test_post_201_then_get_200(self):
        self.start_server()
        document = (EXAMPLES / "claim.txt").read_text(encoding="utf-8")
        status, location, created = self.request("POST", "/claims", json.dumps({"document": document}))
        self.assertEqual(status, 201)
        self.assertEqual(location, f"/claims/{created['report_id']}")
        self.assertEqual(created["status"], "checks_passed")
        self.assertEqual(created["review_queue"], "orthopedic")
        status, _, retrieved = self.request("GET", location)
        self.assertEqual(status, 200)
        self.assertEqual(retrieved, created)

    def test_policy_review_creates_201_report(self):
        self.start_server()
        document = (EXAMPLES / "review.txt").read_text(encoding="utf-8")
        status, _, body = self.request("POST", "/claims", json.dumps({"document": document}))
        self.assertEqual(status, 201)
        self.assertEqual(body["status"], "needs_review")
        self.assertEqual(body["issues"], ["OUTSIDE_POLICY_PERIOD", "LIMIT_EXCEEDED"])

    def test_invalid_requests_return_400(self):
        self.start_server()
        for payload, code in (
            ("{", "INVALID_REQUEST"),
            ('{"document":22}', "INVALID_REQUEST"),
            ('{"document":"claim_id: DEMO"}', "INVALID_CLAIM"),
        ):
            with self.subTest(code=code, payload=payload):
                status, location, body = self.request("POST", "/claims", payload)
                self.assertEqual(status, 400)
                self.assertIsNone(location)
                self.assertEqual(body["error"]["code"], code)

    def test_unknown_report_returns_404(self):
        self.start_server()
        status, _, body = self.request("GET", "/claims/missing")
        self.assertEqual(status, 404)
        self.assertEqual(body["error"]["code"], "NOT_FOUND")

    def test_workflow_error_returns_500_without_internal_details(self):
        workflow = Mock(side_effect=RuntimeError("private internal error"))
        self.start_server(workflow=workflow)
        status, location, body = self.request("POST", "/claims", '{"document":"test input"}')
        workflow.assert_called_once()
        self.assertEqual(status, 500)
        self.assertIsNone(location)
        self.assertEqual(body, {"error": {"code": "INTERNAL_ERROR", "message": "Claim processing failed"}})


    def test_google_login_gates_home_and_scopes_reports_by_account(self):
        auth = GoogleLogin("client", "secret", "http://localhost:8000/auth/google/callback")
        self.start_server(auth=auth)
        connection = HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(connection.close)

        def send(method, path, cookie=None, body=None):
            headers = {"Origin": auth.origin, "Content-Type": "application/json"}
            if cookie:
                headers["Cookie"] = cookie
            connection.request(method, path, body, headers)
            response = connection.getresponse()
            return response.status, response.headers, response.read()

        def login(subject):
            status, headers, _ = send("GET", "/auth/google")
            self.assertEqual(status, 303)
            params = parse_qs(urlsplit(headers["Location"]).query)
            self.assertEqual(params["code_challenge_method"], ["S256"])
            state_cookie = headers["Set-Cookie"].split(";", 1)[0]
            callback = "/auth/google/callback?" + urlencode({"state": params["state"][0], "code": "fixture-code"})
            with patch.object(auth, "_verify_google", return_value=subject) as verify:
                status, headers, _ = send("GET", callback, state_cookie)
                self.assertEqual((status, headers["Location"]), (303, "/"))
                verify.assert_called_once()
                status, replay_headers, _ = send("GET", callback, state_cookie)
                self.assertEqual((status, replay_headers["Location"]), (303, "/login?failed=1"))
            session_cookie = next(value for value in headers.get_all("Set-Cookie") if value.startswith("claims_session="))
            self.assertIn("HttpOnly", session_cookie)
            return session_cookie.split(";", 1)[0]

        status, headers, _ = send("GET", "/")
        self.assertEqual((status, headers["Location"]), (303, "/login"))
        self.assertIn(b"Continue with Google", send("GET", "/login")[2])
        self.assertEqual(send("POST", "/claims")[0], 401)

        owner = login("account-one")
        status, _, home = send("GET", "/", owner)
        self.assertEqual(status, 200)
        self.assertIn(b"Sign out", home)
        document = (EXAMPLES / "claim.txt").read_text(encoding="utf-8")
        status, headers, _ = send("POST", "/claims", owner, json.dumps({"document": document}))
        self.assertEqual(status, 201)
        report_url = headers["Location"]
        self.assertEqual(send("GET", report_url, owner)[0], 200)
        self.assertEqual(send("GET", report_url, login("account-two"))[0], 404)
        self.assertEqual(send("POST", "/logout", owner)[0], 303)
        self.assertEqual(send("GET", report_url, owner)[0], 401)
