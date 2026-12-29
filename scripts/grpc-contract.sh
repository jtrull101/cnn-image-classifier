#!/usr/bin/env bash
# Build the classifier packages on Linux amd64 and verify their contents.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export BUF_CACHE_DIR="$work/buf"
buf lint proto
if [[ $1 == check ]]; then
    tracked=$(git ls-files -- 'sdk/java/*.java' 'proto/*_pb2*.py' 'proto/*_pb2*.pyi')
    if [[ -n $tracked ]]; then
        echo "Generated classifier bindings belong in build artifacts:" >&2
        printf '%s\n' "$tracked" >&2
        exit 1
    fi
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
bash scripts/build-rpc.sh "$work/dist"
python -m zipfile -e "$work"/dist/*.whl "$work/wheel"
diff -ru "$work/python/classifier" "$work/wheel/classifier"

# Package the same schema that ships in the Python source distribution.
mkdir "$work/source"
tar -xzf "$work"/dist/*.tar.gz --strip-components=1 -C "$work/source"
jar="$work/dist/classifier-v1-sources.jar"
plugin="--plugin=protoc-gen-grpc-java=$work/grpc-java"
"$work/protoc" -I"$work/source" "$plugin" --java_out="$jar" --grpc-java_out="$jar" \
    "$work"/source/classifier/v1/*.proto
python -m zipfile -e "$jar" "$work/packaged"

# Compare both Java generators against the checkout, independently of the archive.
"$work/protoc" -Iproto "$plugin" --java_out="$work/java" --grpc-java_out="$work/java" \
    "${sources[@]}"
java_package="$work/packaged/com/canyouhearme/healthscan/classifier/v1"
test -s "$java_package/Classifier.java"
test -s "$java_package/ClassifierServiceGrpc.java"
diff -ru "$work/java/com" "$work/packaged/com"
if [[ $1 == generate || -n ${GRPC_DIST:-} ]]; then
    output=${GRPC_DIST:-dist}
    mkdir -p "$output"
    cp "$work"/dist/*.whl "$work"/dist/*.tar.gz "$jar" "$output/"
fi
