import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from claims.pdf_review import parse_claim_records, process_pdf, select_pdf
from claims.storage import ReportStore

SAMPLE_TEXT = """\
ACC-QA-001 | Clinical finding recorded
Claimant name
Ada Sample
Age (years)
32
Claimant address
Synthetic Test Road
Date of accident
2026-09-03
Clinical finding
Left wrist fracture
Treating doctor
Dr. Example
Doctor specialty
Orthopedics
Hospital
Example Hospital
Claim amount
INR 42,000
Approved amount
INR 38,000
Expected outcome
Partial approval
Mock decision reason
Sample label only.
ACC-QA-002 | No clinical finding
Claimant name
Ben Sample
Age (years)
41
Claimant address
Another Synthetic Road
Date of accident
2026-09-06
Clinical finding
No injury recorded
Treating doctor
Dr. Example
Doctor specialty
Orthopedics
Hospital
Example Hospital
Claim amount
INR 18,500
Approved amount
INR 0
Expected outcome
Rejected
Mock decision reason
Sample label only.
"""


class TestPdfReview(unittest.TestCase):
    def test_parse_extracts_all_records_and_normalizes_amounts(self):
        records = parse_claim_records(SAMPLE_TEXT)

        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["case_id"], "ACC-QA-001")
        self.assertEqual(records[0]["claim_amount_inr"], 42000)
        self.assertEqual(records[0]["approved_amount_inr"], 38000)
        self.assertEqual(records[1]["clinical_finding_status"], "No clinical finding")
        self.assertEqual(records[1]["provided_expected_outcome"], "Rejected")

    def test_parse_rejects_incomplete_record(self):
        with self.assertRaisesRegex(ValueError, "missing PDF fields"):
            parse_claim_records("ACC-QA-001 | Clinical finding recorded\nClaimant name\nAda")

    def test_selector_returns_only_the_chosen_pdf(self):
        files = [Path("first.pdf"), Path("second.pdf")]
        choices = iter(("invalid", "2"))

        with patch("builtins.print"):
            selected = select_pdf(files, input_fn=lambda _: next(choices))

        self.assertEqual(selected, files[1])

    def test_process_pdf_saves_a_report_for_each_record(self):
        with tempfile.TemporaryDirectory() as directory:
            pdf_path = Path(directory) / "sample.pdf"
            db_path = Path(directory) / "reports.db"
            pdf_path.write_bytes(b"synthetic test PDF")

            with patch("claims.pdf_review.extract_pdf_text", return_value=SAMPLE_TEXT):
                reports = process_pdf(pdf_path, db_path)

            self.assertEqual(len(reports), 2)
            self.assertTrue(all(not report["independently_validated"] for report in reports))
            store = ReportStore(db_path)
            try:
                self.assertEqual(store.get(reports[0]["report_id"]), reports[0])
                self.assertEqual(store.get(reports[1]["report_id"]), reports[1])
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
