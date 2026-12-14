#!/usr/bin/env bash
# Fail if a locked dependency has a licence that is not allowed (scripts/check_licences.py).
# Needs network access: licences are read from PyPI. Used by `make licenses` and `make security`.

set -euo pipefail

# Run in an isolated environment with the one library the script needs, so no install is required.
HTTPX="httpx==0.29.0"

cd "$(dirname "$0")/.."
uv run --no-project --with "$HTTPX" python scripts/check_licences.py
