"""Score the real claim workflow against a human-authored evaluation dataset."""

import argparse
import json
import sys
from pathlib import Path

from .agents import ClaimInputError
from .workflow import load_policies, run

EXTRACTION_FIELDS = ("claim_id", "policy_id", "incident_date", "amount_inr")


def load_cases(path):
    cases = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(cases, list) or not cases:
        raise ValueError("The dataset must contain at least one case")
    seen = set()
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("Each case must be an object")
        case_id = case.get("id")
        if not isinstance(case_id, str) or not case_id.strip() or case_id in seen:
            raise ValueError("Case IDs must be non-empty and unique")
        seen.add(case_id)
        if not isinstance(case.get("document"), str):
            raise ValueError(f"{case_id}: document must be text")
        expected = case.get("expected")
        if not isinstance(expected, dict):
            raise ValueError(f"{case_id}: expected must be an object")
        if "input_error" in expected:
            if set(expected) != {"input_error"} or not isinstance(expected["input_error"], str) or not expected["input_error"]:
                raise ValueError(f"{case_id}: provide one non-empty input_error substring")
            continue
        required = {*EXTRACTION_FIELDS, "review_queue", "evidence_lines", "status", "issues"}
        if set(expected) != required:
            raise ValueError(f"{case_id}: expected keys must be {', '.join(sorted(required))}")
        lines = expected["evidence_lines"]
        if (
            not isinstance(lines, dict)
            or set(lines) != {*EXTRACTION_FIELDS, "description"}
            or any(type(line) is not int or line < 1 for line in lines.values())
        ):
            raise ValueError(f"{case_id}: provide a positive source line for every extracted field")
        if (
            any(not isinstance(expected[field], str) for field in ("claim_id", "policy_id", "incident_date"))
            or type(expected["amount_inr"]) is not int
            or expected["review_queue"] not in ("orthopedic", "psychological", "general")
            or expected["status"] not in ("checks_passed", "needs_review")
            or not isinstance(expected["issues"], list)
            or any(not isinstance(issue, str) for issue in expected["issues"])
        ):
            raise ValueError(f"{case_id}: invalid expected field value")
    return cases


def evaluate(cases, policies, model=None):
    groups = ("extraction", "evidence", "classification", "policy", "reporting", "input_handling")
    counts = {group: {"passed": 0, "total": 0} for group in groups}
    results = []
    for case in cases:
        expected = case["expected"]
        failures = []

        def check(group, field, target, actual):
            counts[group]["total"] += 1
            if target == actual:
                counts[group]["passed"] += 1
            else:
                failures.append({"metric": group, "field": field, "expected": target, "actual": actual})

        try:
            output = run(case["document"], policies, model)
        except ClaimInputError as error:
            output = {"input_error": str(error)}

        error = output.get("input_error")
        if "input_error" in expected:
            check("input_handling", "input_error", expected["input_error"],
                  expected["input_error"] if error and expected["input_error"] in error else error)
        else:
            check("input_handling", "input_error", None, error)
            for field in EXTRACTION_FIELDS:
                check("extraction", field, expected[field], output.get(field))
            actual_lines = output.get("evidence_lines", {})
            for field, line in expected["evidence_lines"].items():
                check("evidence", field, line, actual_lines.get(field))
            check("classification", "review_queue", expected["review_queue"], output.get("review_queue"))
            actual_issues = output.get("issues")
            check("policy", "issues", sorted(expected["issues"]),
                  sorted(actual_issues) if actual_issues is not None else None)
            check("reporting", "status", expected["status"], output.get("status"))

        if model and output.get("classification_method") == "keyword_fallback":
            failures.append({"metric": "model_availability", "field": "classification_method",
                             "expected": "ollama", "actual": "keyword_fallback"})
        results.append({"id": case["id"], "passed": not failures, "failures": failures, "output": output})

    counts["end_to_end"] = {"passed": sum(result["passed"] for result in results), "total": len(results)}
    for metric in counts.values():
        metric["score"] = metric["passed"] / metric["total"] if metric["total"] else None
    return {"model": model, "metrics": counts, "cases": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path("evals/claims.json"))
    parser.add_argument("--policies", type=Path, default=Path("examples/policies.json"))
    parser.add_argument("--report", type=Path, default=Path("eval-report.json"))
    parser.add_argument("--ollama-model")
    parser.add_argument("--min-pass-rate", type=float, default=1.0)
    args = parser.parse_args()
    if not 0 <= args.min_pass_rate <= 1:
        parser.error("--min-pass-rate must be between 0 and 1")
    try:
        if args.report.resolve() in {args.dataset.resolve(), args.policies.resolve()}:
            raise ValueError("--report must be different from the dataset and policy paths")
        result = evaluate(load_cases(args.dataset), load_policies(args.policies), args.ollama_model)
        result["min_pass_rate"] = args.min_pass_rate
        gate = result["metrics"]["end_to_end"]["score"] >= args.min_pass_rate
        result["gate_passed"] = gate
        args.report.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except (OSError, ValueError) as error:
        print(f"Evaluation failed: {error}", file=sys.stderr)
        return 2

    for name, metric in result["metrics"].items():
        score = "n/a" if metric["score"] is None else f"{metric['score']:.1%}"
        print(f"{name:16} {metric['passed']:>3}/{metric['total']:<3} {score}")
    for case in result["cases"]:
        for failure in case["failures"]:
            print(f"FAIL {case['id']} / {failure['metric']}.{failure['field']}: "
                  f"expected {failure['expected']!r}, got {failure['actual']!r}")
    print(f"Report: {args.report}")
    return 0 if gate else 1


if __name__ == "__main__":
    raise SystemExit(main())
