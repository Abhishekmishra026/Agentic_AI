import json
import sqlite3
import unittest
from contextlib import closing, contextmanager
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from claims.api import make_server
from claims.workflow import load_policies

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@contextmanager
def api(db_path):
    policies = load_policies(EXAMPLES / "policies.json")
    with make_server("127.0.0.1", 0, policies, db_path=db_path) as server:
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        worker.start()
        connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        try:
            yield connection
        finally:
            connection.close()
            server.shutdown()
            worker.join(5)


def send(connection, method, path, document=None):
    body = json.dumps({"document": document}) if document is not None else None
    connection.request(method, path, body, {"Content-Type": "application/json"})
    response = connection.getresponse()
    return response.status, response.getheader("Location"), json.loads(response.read())


class TestReportPersistence(unittest.TestCase):
    def test_created_report_is_stored_and_available_after_restart(self):
        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "claims.db"
            document = (EXAMPLES / "claim.txt").read_text(encoding="utf-8")
            with api(db_path) as connection:
                status, location, created = send(connection, "POST", "/claims", document)
                self.assertEqual(status, 201)

            with closing(sqlite3.connect(db_path)) as db:
                saved = db.execute(
                    "SELECT report_json FROM claim_reports WHERE report_id = ?",
                    (created["report_id"],),
                ).fetchone()
                self.assertEqual(json.loads(saved[0]), created)

            with api(db_path) as connection:
                status, _, retrieved = send(connection, "GET", location)
                self.assertEqual(status, 200)
                self.assertEqual(retrieved, created)

    def test_rejected_claim_creates_no_database_row(self):
        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "claims.db"
            with api(db_path) as connection:
                status, location, _ = send(connection, "POST", "/claims", "claim_id: INVALID")
                self.assertEqual(status, 400)
                self.assertIsNone(location)
            with closing(sqlite3.connect(db_path)) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM claim_reports").fetchone()[0], 0)

    def test_write_error_returns_500_without_creation(self):
        document = (EXAMPLES / "claim.txt").read_text(encoding="utf-8")
        with api(":memory:") as connection:
            with patch("claims.storage.ReportStore.save", side_effect=sqlite3.OperationalError):
                status, location, result = send(connection, "POST", "/claims", document)
        self.assertEqual(status, 500)
        self.assertIsNone(location)
        self.assertEqual(result["error"]["code"], "INTERNAL_ERROR")
