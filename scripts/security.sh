#!/usr/bin/env bash
# Scan for committed secrets, vulnerable dependencies and insecure code. Any finding fails.
# Needs network access: pip-audit reads the advisory database and semgrep fetches its rules.

set -euo pipefail

# Run as isolated tools, so neither tool's own dependencies end up in the project's lock file.
PIP_AUDIT="pip-audit==2.10.1"
SEMGREP="semgrep==1.189.0"

cd "$(dirname "$0")/.."

if ! command -v gitleaks >/dev/null; then
  echo "gitleaks is not installed: https://github.com/gitleaks/gitleaks#installing" >&2
  exit 1
fi

echo "== Secrets (gitleaks)"
gitleaks detect --no-banner --redact

echo "== Dependencies (pip-audit)"
requirements="$(mktemp)"
trap 'rm -f "$requirements"' EXIT
uv export --frozen --all-groups --no-emit-workspace --no-header --quiet \
  --output-file "$requirements"
uvx --from "$PIP_AUDIT" pip-audit --requirement "$requirements" --require-hashes --disable-pip --strict

echo "== Code (semgrep)"
uvx --from "$SEMGREP" semgrep scan --config p/python --config p/security-audit --metrics=off --error --quiet .

echo "== Licences"
bash scripts/licences.sh
