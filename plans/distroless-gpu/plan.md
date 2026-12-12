# Distroless image and GPU support

Goal: cut the image's HIGH/CRITICAL CVEs (63 on `python:3.13.18-slim-trixie`) by moving to a
distroless base, and make sure training and prediction still work, including on the GPU.

Everything under `experiment/` is scratch from the investigation, not production code. Dockerfiles
build from the repo root: `docker build -f plans/distroless-gpu/experiment/Dockerfile.cc -t x .`

## Findings (Trivy 0.77.0, HIGH+CRITICAL, 2026-12-12)

| Image | Findings | Runs |
|---|---|---|
| `python:3.13.18-slim-trixie` (current) | 63 (1 CRITICAL, libxml2) | yes |
| `Dockerfile.distroless` (distroless `python3-debian13`) | 38, all HIGH | yes, `/health` 200 |
| `Dockerfile.cc` (distroless `cc-debian13` + official Python copied in) | 5 (urllib3, msgpack x2, setuptools: Python's vendored `ensurepip` copies, fixable) | yes, `/health` 200, read-only root |

The 5 left should go by deleting `ensurepip` and the bundled `setuptools` from the copied Python.

## GPU findings

- The GPU is **not used anywhere today**. Locked deps are plain `tensorflow==2.22.0` (no CUDA wheels),
  compose has no `gpus:`, Docker has no NVIDIA runtime, `nvidia-container-toolkit` is not installed,
  no test is marked `requires_gpu` and no code references the GPU.
- Host: RTX 2060 (6 GiB), driver 620.73.04.
- Natively, with `uv pip install "tensorflow[and-cuda]==2.22.0"` in a scratch worktree, TensorFlow
  sees the GPU. `experiment/e2e.py` (real `Trainer`, `CnnClassifier`, save, reload, predict) used
  1534 MiB of GPU memory, test and predict accuracy 1.0; CPU run identical, 0 MiB.
- In the `Dockerfile.cuda` image (cc base + CUDA wheels) the same script trains and predicts on the GPU
  with a read-only root, non-root user and `--cap-drop ALL`. Without the toolkit the GPU needs these
  by hand: `--device /dev/nvidia0 /dev/nvidiactl /dev/nvidia-uvm /dev/nvidia-uvm-tools` and bind
  mounts of the host's `libcuda.so.1`, `libnvidia-ptxjitcompiler.so.1` and `libnvidia-ml.so.1`.
  Missing `libnvidia-ml.so.1` makes TensorFlow silently report no GPU.
- Without a GPU the same image trains and predicts on CPU.

- With the CUDA wheels installed and the GPU visible, the repo's parallel test run (`-n 4`, used by
  the pre-commit smoke tests) crashed its workers ("node down: Not properly terminated"). Cause not
  confirmed: each worker reserves the whole 6 GiB card. With `TF_FORCE_GPU_ALLOW_GROWTH=true` the full
  suite (`pytest -m "not e2e"`, 1504 tests, `-n 4`, GPU visible) passes in 140 s; without it the model
  and training tests crash 3 of 4 workers. A GPU test setup must set it (for example in `conftest.py`).

## Steps

- [x] Scan baseline, distroless and cc variants
- [x] Prove the cc variant runs (`/health`)
- [x] Prove training and prediction on GPU natively and in a container
- [x] Run the repo test suite with the GPU visible: 1504 passed with `TF_FORCE_GPU_ALLOW_GROWTH=true`
- [ ] Run the prediction API in the cc image against real Keycloak (compose stack tests)
- [ ] Decide: GPU in the image at all? CUDA wheels add about 3 GiB and a lock change; the host also
  needs `nvidia-container-toolkit` (system install) for `gpus: all` in compose
- [ ] Turn `Dockerfile.cc` into the real Dockerfile: pin the `cc-debian13` digest, no shell, fix the
  HEALTHCHECK and compose commands, drop `ensurepip`, add a test that the image has no shell
- [ ] Make `requires_gpu` tests real (skip only when no GPU) and add the GPU smoke test from `e2e.py`

## Open questions

- Is GPU training meant to be supported in the Docker image, or only natively?
- Should Image Scan (#154) become a required check once the findings are fixed?
