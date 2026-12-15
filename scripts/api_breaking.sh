#!/usr/bin/env bash
# Fail if apps/api/openapi.json breaks clients of the spec on the base branch (default origin/main).
#   bash scripts/api_breaking.sh [base-ref]
# A breaking change belongs in a new version prefix (/api/v2), not in /api/v1. Needs Docker, and the
# base ref fetched (git fetch origin main).

set -euo pipefail

IMAGE="tufin/oasdiff:v1.42.0@sha256:e40b7fc48900e9d25da18a3dfe0d81b6df2ffa15f3e118b93ee75292ce3b7f6e"

cd "$(dirname "$0")/.."
base="${1:-origin/main}"
specs="$(mktemp -d)"
trap 'rm -rf "$specs"' EXIT

if ! git show "$base:apps/api/openapi.json" >"$specs/base.json" 2>/dev/null; then
  echo "No spec on $base to compare with; nothing to check." >&2
  exit 0
fi
cp apps/api/openapi.json "$specs/revision.json"

docker run --rm --volume "$specs:/specs:ro" "$IMAGE" \
  breaking /specs/base.json /specs/revision.json --fail-on ERR
