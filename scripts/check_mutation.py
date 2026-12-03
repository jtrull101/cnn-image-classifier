"""Fail unless mutmut detected every mutant it generated (``make mutation``).

mutmut itself exits successfully when mutants survive, so its exported counts are checked here.
"""

import json
import sys
from pathlib import Path


_DEFAULT_STATS = Path(__file__).parents[1] / "apps" / "api" / "mutants" / "mutmut-cicd-stats.json"


def main(argv: list[str]) -> int:
    """Check the stats file named in ``argv`` (default: the API's); returns the exit code."""
    path = Path(argv[0]) if argv else _DEFAULT_STATS
    if not path.is_file():
        print(f"No mutation results at {path}", file=sys.stderr)
        return 1
    stats = json.loads(path.read_text(encoding="utf-8"))
    total = stats["total"]
    detected = stats["killed"] + stats["timeout"]
    passed = total > 0 and detected == total and not stats["check_was_interrupted_by_user"]
    print(f"Mutants detected: {detected} of {total}")
    if not passed:
        print(f"Mutation testing failed: {stats}", file=sys.stderr)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
