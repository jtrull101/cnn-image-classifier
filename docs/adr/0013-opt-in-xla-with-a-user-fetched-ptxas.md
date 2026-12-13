# 13. Opt-in XLA with a user-fetched ptxas

Date: 2026-12-13

## Status

Accepted. Refines [12](0012-ship-only-the-cuda-files-nvidia-lists-and-train-without-xla.md): the
published image still ships only the files NVIDIA lists, but XLA is no longer off for everyone.

## Context

XLA compiles faster training steps, and its autotuner runs NVIDIA's `ptxas`. NVIDIA does not list
`ptxas` as redistributable, so the published image cannot contain it, and training there runs
without XLA. Measured on an RTX 2060 (128x128, batch 32, median of 3), XLA on against off, per
steady epoch: `simple` 0.30 s against 0.37 s, `medium` 0.43 s against 0.57 s, `deep` 0.62 s
against 1.26 s.

Alternatives tried against the real image, none of which worked: the driver's PTX compiler
(`--xla_gpu_unsafe_fallback_to_driver_on_ptxas_not_found`) still fails in XLA's compile step; XLA
without autotuning fails with "no PTX compilation provider"; nvJitLink and the built-in PTX
compiler, both on NVIDIA's list, are compiled out of the TensorFlow 2.22 wheel. A custom
TensorFlow build would fix that and costs hours per build for ever after.

## Decision

- The image stays as ADR 12 left it. `xla_compilation()` in `img_classifier_models` is true only
  when `nvidia/cuda_nvcc/bin/ptxas` exists beside TensorFlow, and `compile`, `BaseModel.load` and
  the API's model loader use it.
- `make cuda-tools` (`scripts/fetch_cuda_tools.py`) downloads the `nvidia-cuda-nvcc-cu12` wheel
  that `uv.lock` pins, checks its SHA-256, keeps only `ptxas` in `./cuda-tools` and prints
  NVIDIA's license URL first. Each user fetches it themselves, so this project distributes nothing.
- `scripts/compose-files.sh` adds `docker-compose.xla.yml` when a GPU is available and
  `./cuda-tools/bin/ptxas` exists; it mounts the folder read-only where TensorFlow looks.

## Consequences

- Users who want full speed run one command. Everyone else gets a working GPU image, a little
  slower, with the same results.
- The pin moves with TensorFlow's CUDA dependencies in `uv.lock`, so Renovate upgrades it.
- Mixed precision was measured too and is not part of this: it changes numerics, and needs its own
  accuracy evidence first.
