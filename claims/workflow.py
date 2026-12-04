"""Orchestrate extraction, parallel assessment, and report generation."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from . import agents


def load_policies(path: Path) -> dict[str, agents.Policy]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("Policy file must be a JSON object keyed by policy ID")
    policies = {}
    for policy_id, item in data.items():
        try:
            start = date.fromisoformat(item["starts_on"])
            end = date.fromisoformat(item["ends_on"])
            limit = item["limit_inr"]
            if start > end or type(limit) is not int or limit <= 0:
                raise ValueError("Invalid date range or limit")
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"Invalid configuration for policy {policy_id}") from error
        policies[policy_id] = agents.Policy(start, end, limit)
    return policies


def run(document: str, policies: dict[str, agents.Policy], model: str | None = None) -> dict:
    claim = agents.extract(document)
    with ThreadPoolExecutor(max_workers=2) as workers:
        classification = workers.submit(agents.classify, claim, model)
        policy_check = workers.submit(agents.validate_policy, claim, policies)
        result = agents.report(claim, classification.result(), policy_check.result())
    return result
