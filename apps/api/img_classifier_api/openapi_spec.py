"""Writes the API's OpenAPI spec to a committed file, the contract clients generate SDKs from.

Run through ``make openapi``. With ``--check`` it changes nothing and exits non-zero when the
committed file differs from what the app would write, so a route change can't ship unrecorded.
The ``/ws`` WebSocket isn't an OpenAPI operation, so the spec doesn't describe it.
"""

import argparse
import json
import sys
from pathlib import Path

from fastapi import FastAPI

SPEC_PATH = Path(__file__).resolve().parent.parent / "openapi.json"
"""The committed spec: ``apps/api/openapi.json``."""

_INDENT = 2
_DESCRIPTION = "Write the API's OpenAPI spec to a committed file, or check it is current."


def render(app: FastAPI) -> str:
    """The app's OpenAPI document as stable JSON: sorted keys, two-space indent, trailing newline."""
    return json.dumps(app.openapi(), indent=_INDENT, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    """Write the spec to the given path (default ``SPEC_PATH``), or check it; returns the exit code."""
    parser = argparse.ArgumentParser(description=_DESCRIPTION)
    parser.add_argument("path", nargs="?", type=Path, default=SPEC_PATH)
    parser.add_argument("--check", action="store_true", help="fail if the file is out of date")
    args = parser.parse_args(argv)

    # Imported here, not at module level, so tests and tooling can import this module cheaply.
    from img_classifier_api.app import app

    spec = render(app)
    path: Path = args.path
    if args.check:
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current != spec:
            print(f"{path} is out of date: run `make openapi`", file=sys.stderr)
            return 1
        return 0
    path.write_text(spec, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
