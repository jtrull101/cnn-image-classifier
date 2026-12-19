#!/usr/bin/env bash
# Build the versioned SDKs on Linux amd64. Compare fresh output so stale files fail CI.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export BUF_CACHE_DIR="$work/buf"
buf lint proto
if [[ $1 == check ]]; then
    base=${GRPC_BASE:-origin/main}
    git rev-parse --verify "$base^{commit}" >/dev/null
    if [[ -n $(git ls-tree "$base" -- proto) ]]; then
        git archive "$base" proto | tar -x -C "$work"
        buf breaking proto --against "$work/proto"
    fi
fi

# Verify both Maven Central binaries before executing either one.
fetch_tool() {
    curl --fail --silent --show-error --max-time 60 \
        "https://repo.maven.apache.org/maven2/$1" -o "$work/$2"
    echo "$3  $work/$2" | sha256sum --check
    chmod +x "$work/$2"
}
fetch_tool com/google/protobuf/protoc/4.31.1/protoc-4.31.1-linux-x86_64.exe protoc \
    caaf8517e57c57d34a7d6f0544172d9051abf58556aa35c70d3fb0d824b8cfbb
fetch_tool io/grpc/protoc-gen-grpc-java/1.76.0/protoc-gen-grpc-java-1.76.0-linux-x86_64.exe grpc-java \
    01926d84912cb0073abd9b3104675416d30f2b1757376b526fa0dfbb94272218

mkdir "$work/python" "$work/java"
sources=(proto/classifier/v1/*.proto)
python -m grpc_tools.protoc -Iproto --python_out="$work/python" --pyi_out="$work/python" \
    --grpc_python_out="$work/python" "${sources[@]}"
"$work/protoc" -Iproto --plugin=protoc-gen-grpc-java="$work/grpc-java" \
    --java_out="$work/java" --grpc-java_out="$work/java" "${sources[@]}"
# Normalize trailing spaces emitted by the Java generator before comparing or copying.
find "$work/java" -name "*.java" -exec sed -i 's/[[:blank:]]*$//; ${/^$/d;}' {} +
if [[ $1 == generate ]]; then
    mkdir -p sdk/java
    cp -R "$work/java/com" sdk/java/
fi
uv build --directory proto --out-dir "$work/dist"
python -m zipfile -e "$work"/dist/*.whl "$work/wheel"
diff -ru "$work/python/classifier" "$work/wheel/classifier"
diff -ru sdk/java "$work/java"
