#!/usr/bin/env bash
# Keep PEP 517 isolation while enforcing the workspace hashes for every backend dependency.
set -euo pipefail
constraints=$(mktemp)
trap 'rm -f "$constraints"' EXIT
uv export --locked --only-group grpc --format requirements-txt > "$constraints"
uv build --directory proto --build-constraints "$constraints" --require-hashes --out-dir "$1"
