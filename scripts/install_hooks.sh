#!/usr/bin/env bash
# Point Git at the committed hooks in .githooks. core.hooksPath is shared by every worktree.

set -euo pipefail

cd "$(dirname "$0")/.."

git config core.hooksPath .githooks
echo "Git hooks installed: .githooks/pre-commit checks formatting, lint and staged secrets."
