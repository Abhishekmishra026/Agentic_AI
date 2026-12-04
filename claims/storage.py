"""Persist workflow reports using SQLite."""

import json
import sqlite3
from threading import Lock


class ReportStore:
    def __init__(self, path):
        self._lock = Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        try:
            with self._db:
                self._db.execute("""
                    CREATE TABLE IF NOT EXISTS claim_reports (
                        report_id TEXT PRIMARY KEY NOT NULL,
                        report_json TEXT NOT NULL
                    )
                """)
                self._db.execute("""
                    CREATE TABLE IF NOT EXISTS claim_report_owners (
                        report_id TEXT PRIMARY KEY NOT NULL,
                        subject TEXT NOT NULL
                    )
                """)
        except sqlite3.Error:
            self._db.close()
            raise

    def save(self, report, owner=None):
        self.save_many((report,), owner)

    def save_many(self, reports, owner=None):
        reports = list(reports)
        with self._lock, self._db:
            self._db.executemany(
                "INSERT INTO claim_reports (report_id, report_json) VALUES (?, ?)",
                ((report["report_id"], json.dumps(report)) for report in reports),
            )

            if owner is not None:
                self._db.executemany(
                    "INSERT INTO claim_report_owners (report_id, subject) VALUES (?, ?)",
                    ((report["report_id"], owner) for report in reports),
                )

    def get(self, report_id, owner=None):
        with self._lock:
            row = self._db.execute(
                """
                SELECT r.report_json FROM claim_reports AS r
                LEFT JOIN claim_report_owners AS o ON r.report_id = o.report_id
                WHERE r.report_id = ? AND o.subject IS ?
                """, (report_id, owner)
            ).fetchone()
        return json.loads(row[0]) if row is not None else None

    def close(self):
        with self._lock:
            self._db.close()
