import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from claims.agents import ClaimInputError, Queue
from claims.workflow import load_policies, run

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


class TestWorkflow(unittest.TestCase):
    def setUp(self):
        self.policies = load_policies(EXAMPLES / "policies.json")
        self.document = (EXAMPLES / "claim.txt").read_text(encoding="utf-8")

    def test_positive_cli(self):
        process = subprocess.run(
            [sys.executable, "-m", "claims", "examples/claim.txt",
             "--policies", "examples/policies.json"],
            cwd=ROOT, capture_output=True, text=True, check=True, timeout=10,
        )
        self.assertEqual(json.loads(process.stdout), {
            "claim_id": "CLAIM-101", "policy_id": "DEMO-001",
            "incident_date": "2026-09-10", "amount_inr": 25000,
            "review_queue": "orthopedic", "classification_method": "keyword",
            "status": "checks_passed", "issues": [],
            "evidence_lines": {"claim_id": 1, "policy_id": 2, "incident_date": 3,
                               "amount_inr": 4, "description": 5},
        })

    def test_policy_issues_aggregate(self):
        document = (EXAMPLES / "review.txt").read_text(encoding="utf-8")
        result = run(document, self.policies)
        self.assertEqual(result["status"], "needs_review")
        self.assertEqual(result["review_queue"], "psychological")
        self.assertEqual(result["issues"], ["OUTSIDE_POLICY_PERIOD", "LIMIT_EXCEEDED"])

    def test_boundaries_are_inclusive(self):
        for boundary in ("2026-01-01", "2026-12-31"):
            with self.subTest(boundary=boundary):
                document = self.document.replace("2026-09-10", boundary).replace("25000", "50000")
                self.assertEqual(run(document, self.policies)["status"], "checks_passed")

    def test_unknown_policy(self):
        self.assertEqual(run(self.document, {})["issues"], ["UNKNOWN_POLICY"])

    def test_missing_field_stops_before_classification(self):
        with patch("claims.agents.classify") as classify:
            with self.assertRaisesRegex(ClaimInputError, "description"):
                run(self.document.split("description:")[0], self.policies)
            classify.assert_not_called()

    def test_duplicate_field_is_rejected(self):
        with self.assertRaisesRegex(ClaimInputError, "Duplicate field: amount_inr"):
            run(self.document + "amount_inr: 1\n", self.policies)

    def test_ollama_queue_cannot_override_policy_result(self):
        with patch("claims.agents.ollama_queue", return_value=Queue.GENERAL) as model:
            result = run(self.document, {}, "qwen2.5:1.5b")
        model.assert_called_once_with("Follow-up visit for a wrist fracture.", "qwen2.5:1.5b")
        self.assertEqual(result["classification_method"], "ollama")
        self.assertEqual(result["review_queue"], "general")
        self.assertEqual(result["status"], "needs_review")

    def test_model_error_falls_back(self):
        for error in (TimeoutError(), ValueError("Invalid queue")):
            with self.subTest(error=type(error).__name__):
                with patch("claims.agents.ollama_queue", side_effect=error):
                    result = run(self.document, self.policies, "qwen2.5:1.5b")
                self.assertEqual(result["classification_method"], "keyword_fallback")
                self.assertEqual(result["review_queue"], "orthopedic")
