#!/usr/bin/env bash
# Generate the TypeScript/Angular client in sdk/typescript/src from apps/api/openapi.json.
#   bash scripts/generate_sdk.sh           write the client
#   bash scripts/generate_sdk.sh --check   fail if the committed client differs (used in CI)
# The generator runs in a container pinned by tag and digest; Docker is the only requirement.

set -euo pipefail

IMAGE="openapitools/openapi-generator-cli:v7.28.0@sha256:249e571fca62e542534772bbc20a9f9f76bccedd3632c865a9c12a0450cbfb30"
NG_VERSION="22.3.2"
PACKAGE_NAME="@img-classifier/api-client"

cd "$(dirname "$0")/.."
SPEC="apps/api/openapi.json"
SDK="sdk/typescript"

mode="write"
if [[ "${1:-}" == "--check" ]]; then
  mode="check"
elif [[ $# -gt 0 ]]; then
  echo "usage: $0 [--check]" >&2
  exit 2
fi

out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT

docker run --rm --user "$(id -u):$(id -g)" \
  --volume "$PWD/$SPEC:/spec/openapi.json:ro" \
  --volume "$out:/out" \
  "$IMAGE" generate \
  --generator-name typescript-angular \
  --input-spec /spec/openapi.json \
  --output /out \
  --additional-properties "ngVersion=$NG_VERSION,npmName=$PACKAGE_NAME,providedIn=root,stringEnums=true" \
  >/dev/null

# The package manifests are written by hand (exact versions, see sdk/typescript), so the
# generator's own are dropped, with its bookkeeping.
(cd "$out" && rm -rf .openapi-generator package.json tsconfig.json ng-package.json README.md \
  git_push.sh .gitignore .npmignore .openapi-generator-ignore)

if [[ "$mode" == "check" ]]; then
  if ! diff --recursive --brief "$out" "$SDK/src"; then
    echo "The committed SDK is out of date: run 'make sdk' and commit the result." >&2
    exit 1
  fi
  exit 0
fi

rm -rf "$SDK/src"
mkdir -p "$SDK/src"
cp -R "$out/." "$SDK/src/"
