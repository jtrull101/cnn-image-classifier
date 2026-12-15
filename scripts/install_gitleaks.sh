#!/usr/bin/env bash
# Install the pinned gitleaks release on a CI runner and put it on PATH.
# The checksum is the published SHA-256 of the release archive.

set -euo pipefail

VERSION="8.30.1"
SHA256="551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb"
archive="gitleaks_${VERSION}_linux_x64.tar.gz"

curl -sSfL "https://github.com/gitleaks/gitleaks/releases/download/v${VERSION}/${archive}" \
  -o "$RUNNER_TEMP/$archive"
echo "$SHA256  $RUNNER_TEMP/$archive" | sha256sum --check
mkdir -p "$RUNNER_TEMP/gitleaks"
tar -xzf "$RUNNER_TEMP/$archive" -C "$RUNNER_TEMP/gitleaks" gitleaks
echo "$RUNNER_TEMP/gitleaks" >> "$GITHUB_PATH"
