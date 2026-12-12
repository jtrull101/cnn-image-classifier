# GPU by default in a distroless image

Goal: GPU training and prediction are a required feature of the image, on by default, with a CPU
fallback; the image drops from 63 HIGH/CRITICAL findings to a handful. Decision: ADR 11.

## Findings from the investigation (2026-12-12)

- Before this work nothing used the GPU: plain `tensorflow==2.22.0`, no `gpus:` in compose, no
  NVIDIA container toolkit, no `requires_gpu` test.
- With the CUDA wheels, TensorFlow trains, saves, reloads and predicts on the RTX 2060 (1.5 GiB of
  GPU memory, same results as CPU), natively and in the hardened container.
- Parallel test workers on a GPU host crash unless memory growth is on
  (`TF_FORCE_GPU_ALLOW_GROWTH=true`); with it the full suite (1504 tests) passes.
- Without the toolkit, a container needs the device nodes and the host's `libcuda`, `libnvidia-ml`
  and `libnvidia-ptxjitcompiler` mounted by hand. A missing `libnvidia-ml.so.1` makes TensorFlow
  silently report no GPU.

## Steps

- [x] `compute_device` module: auto GPU, memory growth, `IMG_CLASSIFIER_DEVICE=cpu`, fail fast on
  anything else; `/health` reports `compute_device` and `gpu_count`
- [x] Lock `tensorflow[and-cuda]==2.22.0` for the API
- [x] Distroless `cc-debian13` runtime Dockerfile (official Python copied in, no pip, no shell,
  data directories owned by UID 10001)
- [x] `docker-compose.gpu.yml` plus `scripts/compose-files.sh`; `make up` adds the file when Docker
  can provide a GPU; `IMG_CLASSIFIER_GPU=off` forces the CPU
- [x] Tests: unit (device logic, detection script, compose files), image integration (device in
  `/health`, CPU override, bad setting, train and predict inside the image)
- [x] Docs (`docs/GPU.md`), ADR 11, `.env.example`, mutation scope
- [ ] Prove the GPU leg through Compose and `--gpus all`: needs `nvidia-container-toolkit` on the
  host (not installed here). Proved so far by passing the devices and libraries by hand.
- [ ] Scan the final image with Trivy and confirm the findings
- [ ] Decide whether Image Scan (#154) becomes a required check

## Open questions

- CI cost: every `uv sync` now downloads about 5 GB of CUDA wheels, and the image is about 5 GB
  larger. Watch the job times and runner disk.
