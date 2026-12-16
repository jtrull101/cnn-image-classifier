#!/usr/bin/env bash
# Fail unless the given release tag is `sdk-v<version>` and <version> is the one in
# sdk/typescript/package.json, so a tag can never publish a different version than it names.
#   bash scripts/check_sdk_tag.sh sdk-v0.2.0

set -euo pipefail

cd "$(dirname "$0")/.."
tag="${1:-}"
version="$(sed -n 's/^  "version": "\(.*\)",$/\1/p' sdk/typescript/package.json)"

if [[ "$tag" != "sdk-v${version}" ]]; then
  echo "Tag '$tag' does not match sdk/typescript/package.json: expected 'sdk-v${version}'." >&2
  exit 1
fi
