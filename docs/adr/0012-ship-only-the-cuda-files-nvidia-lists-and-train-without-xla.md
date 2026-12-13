# 12. Ship only the CUDA files NVIDIA lists, and train without XLA

Date: 2026-12-13

## Status

Accepted. Builds on [11](0011-run-on-the-gpu-by-default-in-a-distroless-image.md).

## Context

The image carries NVIDIA's CUDA libraries, and publishing the image distributes them. NVIDIA
licenses them under its own terms, not an open source license. The CUDA Toolkit EULA and the cuDNN
license allow redistribution of the files named in Attachment A and the cuDNN distribution
section, and treat every other tool as "for your internal use only". They also forbid putting the
SDK under an open source license. Releasing this application's source code as open source is fine,
because the repository holds no NVIDIA code and the wheels come from PyPI under NVIDIA's terms.

The wheels hold more than the listed files: `ptxas`, the compiler library, CUPTI's helper
libraries, cuSOLVER's multi-GPU library, NCCL, NVSHMEM, the headers and static libraries.

`ptxas` is the one the application used without knowing it. Keras turns on XLA for GPU training by
default, and XLA's autotuner runs `ptxas`. Without it every real architecture failed with an
`InternalError`, including models saved earlier with XLA on. TensorFlow's own generated GPU
kernels also load `libdevice.10.bc`, which is on NVIDIA's list.

## Decision

- The Dockerfile deletes everything that is not on NVIDIA's lists or that nothing loads.
- `libdevice.10.bc` stays. `libnvJitLink` stays (listed, and loaded by cuSOLVER and cuSPARSE).
- Every model is compiled with `jit_compile=False`, and every loaded model has it set to `False`
  (`XLA_COMPILATION` in `img_classifier_models`). No XLA means no `ptxas`.
- `test_image_contents.py` lists every file under `nvidia/` in the built image and fails on any
  that matches no pattern from the licenses, so a CUDA upgrade cannot add one unnoticed.

## Consequences

- The image is about 1.5 GB smaller than with all the wheels' files.
- Training does not use XLA, which costs time on the deepest architecture. Measured on an RTX 2060
  with the project's real architectures (128x128 images, 512 samples, batch 32), median of three
  runs, on the image that still had `ptxas`:

  | Architecture | Steady epoch, XLA on | XLA off | Predict 512, XLA on | XLA off |
  |---|---|---|---|---|
  | simple | 0.30 s | 0.37 s (+24%) | 0.26 s | 0.23 s |
  | medium | 0.43 s | 0.57 s (+32%) | 0.24 s | 0.27 s |
  | deep | 0.62 s | 1.26 s (+104%) | 0.28 s | 0.37 s (+33%) |

  XLA pays a compile cost in the first epoch (deep: 9.1 s with, 6.1 s without), so short runs come
  out even: 6 epochs of `deep` took 12.2 s with XLA and 12.4 s without. A 30-epoch run takes
  27.0 s with XLA and 42.7 s without for `deep` (+58%), and +6% (`simple`) and +9% (`medium`).
  If that matters, the way back is to ship `ptxas` once NVIDIA lists it as redistributable.
- A future NVIDIA license change, or a package in the list that moves, shows up as a failing test,
  not as a published image that breaks the terms.
- NVIDIA's libraries stay under NVIDIA's license (see `docs/GPU.md`); they are not relicensed.
