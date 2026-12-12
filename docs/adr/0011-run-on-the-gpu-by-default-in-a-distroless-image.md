# 11. Run on the GPU by default in a distroless image

Date: 2026-12-12

## Status

Accepted.

## Context

The image ran only on the CPU: the locked TensorFlow had no CUDA libraries, Compose passed no GPU
and nothing told operators which device was in use. Training is the slow part, so GPU training
should be a feature of the image. Separately, the Debian slim base left 63 HIGH or CRITICAL
findings that have no fix yet, almost all in system packages the API never uses.

## Decision

- Lock `tensorflow[and-cuda]`, so the CUDA libraries ship in the image.
- The API picks the GPU on its own and falls back to the CPU. `IMG_CLASSIFIER_DEVICE=cpu` forces
  the CPU, and `/health` reports the device.
- `make up` adds `docker-compose.gpu.yml` when Docker can provide a GPU.
- The runtime image is distroless (`cc-debian13`) with the official Python copied in: no shell,
  package manager or system Python.

## Consequences

- The image is about 5 GB larger, and every `uv sync` downloads the CUDA wheels.
- Using the GPU needs the NVIDIA container toolkit on the host. Without it the stack runs on the CPU.
- There is no shell in the container; debugging uses `docker exec <name> python`.
- The findings in the image fall from 63 to a handful of fixable Python ones.
