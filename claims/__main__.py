"""Entry point for python -m claims."""

import argparse
import json
import sys
from pathlib import Path

from .workflow import load_policies, run


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the synthetic claim review workflow")
    parser.add_argument("claim", type=Path, help="UTF-8 claim text document")
    parser.add_argument("--policies", type=Path, required=True, help="Policy JSON file")
    parser.add_argument("--ollama-model", help="Optional installed local Ollama model")
    args = parser.parse_args()
    try:
        result = run(
            args.claim.read_text(encoding="utf-8-sig"),
            load_policies(args.policies),
            args.ollama_model,
        )
    except (OSError, ValueError) as error:
        print(f"Claim processing failed: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
