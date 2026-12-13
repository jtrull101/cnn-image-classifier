#!/usr/bin/env bash
# Prints the Compose file arguments for this machine: the GPU file is added when Docker can give
# containers an NVIDIA GPU, so the API trains and predicts on it with no setup.
# IMG_CLASSIFIER_GPU=off forces the CPU; auto (the default) detects.
set -euo pipefail

BASE="-f docker-compose.yml"
WITH_GPU="$BASE -f docker-compose.gpu.yml"

setting="$(printf '%s' "${IMG_CLASSIFIER_GPU:-auto}" | tr '[:upper:]' '[:lower:]')"
[ -n "$setting" ] || setting=auto
case "$setting" in
  auto | off) ;;
  *)
    echo "IMG_CLASSIFIER_GPU must be auto or off, not '$setting'" >&2
    exit 1
    ;;
esac

# Either the NVIDIA runtime is registered, or the NVIDIA container toolkit published a CDI device.
docker_can_provide_a_gpu() {
  local runtimes devices
  runtimes="$(docker info --format '{{json .Runtimes}}' 2>/dev/null)" || return 1
  devices="$(docker info --format '{{json .DiscoveredDevices}}' 2>/dev/null)" || devices=""
  printf '%s\n%s\n' "$runtimes" "$devices" | grep -Eq 'nvidia(\.com/gpu)?'
}

# `make cuda-tools` fetches ptxas here; with it, XLA can be on (NVIDIA's license keeps it out of the image).
TOOLS="${IMG_CLASSIFIER_CUDA_TOOLS:-./cuda-tools}"

if [ "$setting" = auto ] && docker_can_provide_a_gpu; then
  if [ -f "$TOOLS/bin/ptxas" ]; then
    echo "$WITH_GPU -f docker-compose.xla.yml"
  else
    echo "$WITH_GPU"
  fi
else
  echo "$BASE"
fi
