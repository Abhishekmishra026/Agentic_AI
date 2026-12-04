import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from claims.evaluate import evaluate, load_cases
from claims.workflow import load_policies

ROOT = Path(__file__).resolve().parents[1]


class TestEvaluation(unittest.TestCase):
    def setUp(self):
        self.cases = load_cases(ROOT / "evals/claims.json")
        self.policies = load_policies(ROOT / "examples/policies.json")

    def test_baseline_reports_semantic_mismatch(self):
        result = evaluate(self.cases, self.policies)
        scores = result["metrics"]
        self.assertEqual(scores["end_to_end"]["passed"], 10)
        self.assertEqual(scores["classification"]["passed"], 7)
        self.assertEqual(scores["evidence"]["passed"], 40)
        failed = [case for case in result["cases"] if not case["passed"]]
        self.assertEqual([case["id"] for case in failed], ["semantic-orthopedic"])
        self.assertEqual(failed[0]["failures"][0]["actual"], "general")

    def test_ground_truth_change_is_detected(self):
        case = copy.deepcopy(self.cases[0])
        case["expected"]["amount_inr"] += 1
        result = evaluate([case], self.policies)
        self.assertEqual(result["metrics"]["extraction"]["passed"], 3)
        self.assertEqual(result["metrics"]["end_to_end"]["score"], 0)

    def test_model_fallback_fails_model_eval_even_if_queue_matches(self):
        with patch("claims.agents.ollama_queue", side_effect=TimeoutError):
            result = evaluate(self.cases[:1], self.policies, "demo")
        self.assertEqual(result["metrics"]["classification"]["score"], 1)
        self.assertEqual(result["metrics"]["end_to_end"]["score"], 0)

    def test_cli_gate_and_report(self):
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "eval-report.json"
            for threshold, code in (("0.90", 0), ("1.0", 1)):
                with self.subTest(threshold=threshold):
                    process = subprocess.run(
                        [sys.executable, "-m", "claims.evaluate", "--report", str(report),
                         "--min-pass-rate", threshold],
                        cwd=ROOT, capture_output=True, text=True, timeout=10,
                    )
                    self.assertEqual(process.returncode, code, process.stderr)
                    self.assertEqual(json.loads(report.read_text())["gate_passed"], code == 0)
