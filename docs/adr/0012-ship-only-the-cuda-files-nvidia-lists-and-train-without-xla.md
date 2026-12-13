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
- Training does not use XLA. It can be slower than with XLA on a model XLA would have fused well;
  nothing was measured.
- A future NVIDIA license change, or a package in the list that moves, shows up as a failing test,
  not as a published image that breaks the terms.
- NVIDIA's libraries stay under NVIDIA's license (see `docs/GPU.md`); they are not relicensed.
