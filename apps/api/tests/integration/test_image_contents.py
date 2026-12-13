"""The image ships only the NVIDIA files NVIDIA's licenses name as redistributable.

The lists are Attachment A of the CUDA Toolkit EULA (docs.nvidia.com/cuda/eula) and the
distribution section of the cuDNN license. Each wheel carries the license text it follows. A file
that is not on them is "for internal use only", so it must not be in a published image.
"""

import fnmatch
import subprocess

import pytest

# Building the image can take as long as the shared fixture's budget (see conftest.py).
_IMAGE_BUILD_SECONDS = 1500
_RUN_TIMEOUT_SECONDS = 120

pytestmark = [
    pytest.mark.integration,
    pytest.mark.image,
    pytest.mark.slow,
    pytest.mark.serial,
    pytest.mark.xdist_group("live_api"),
    pytest.mark.timeout(_IMAGE_BUILD_SECONDS),
]

_LIST_NVIDIA_FILES = """
import os
root = "/app/site-packages/nvidia"
for directory, _, names in os.walk(root):
    for name in names:
        print(os.path.relpath(os.path.join(directory, name), root))
"""

# Each pattern is one file family from the licenses above.
_REDISTRIBUTABLE = [
    "cublas/lib/libcublas.so.*",  # CUDA BLAS
    "cublas/lib/libcublasLt.so.*",  # CUDA BLAS
    "cublas/lib/libnvblas.so.*",  # "Drop-in" BLAS
    "cuda_nvcc/nvvm/libdevice/libdevice.10.bc",  # Common Device Math Functions
    "cuda_nvrtc/lib/libnvrtc.so.*",  # Runtime Compilation
    "cuda_nvrtc/lib/libnvrtc-builtins.so.*",  # Runtime Compilation
    "cuda_runtime/lib/libcudart.so.*",  # CUDA Runtime
    "cudnn/lib/libcudnn*.so.*",  # cuDNN license: the runtime .so files
    "cufft/lib/libcufft.so.*",  # CUDA FFT
    "cufft/lib/libcufftw.so.*",  # CUDA FFT
    "curand/lib/libcurand.so.*",  # CUDA Random Number Generation
    "cusolver/lib/libcusolver.so.*",  # CUDA Linear Solver
    "cusparse/lib/libcusparse.so.*",  # CUDA Sparse Matrix
    "nvjitlink/lib/libnvJitLink.so.*",  # JIT Linking
    "__init__.py",  # Python package markers written by the wheels, no NVIDIA code
    "*/__init__.py",
]
# The libraries TensorFlow maps while it trains and predicts on one GPU (read from
# /proc/self/maps), so removing any of them would break the GPU path.
_LOADED_AT_RUNTIME = [
    "cublas/lib/libcublas.so.12",
    "cublas/lib/libcublasLt.so.12",
    "cuda_nvcc/nvvm/libdevice/libdevice.10.bc",
    "cuda_runtime/lib/libcudart.so.12",
    "cudnn/lib/libcudnn.so.9",
    "cudnn/lib/libcudnn_graph.so.9",
    "cufft/lib/libcufft.so.11",
    "cusolver/lib/libcusolver.so.11",
    "cusparse/lib/libcusparse.so.12",
    "nvjitlink/lib/libnvJitLink.so.12",
]


def _nvidia_files(image: str) -> set[str]:
    """Every file under the image's `nvidia` package, relative to it."""
    result = subprocess.run(
        ["docker", "run", "--rm", "--entrypoint", "python", image, "-c", _LIST_NVIDIA_FILES],
        check=True,
        capture_output=True,
        text=True,
        timeout=_RUN_TIMEOUT_SECONDS,
    )
    return set(result.stdout.split())


def test_the_image_ships_only_files_nvidia_lists_as_redistributable(built_image: str) -> None:
    """Anything else is for NVIDIA's internal use only: ptxas, headers, CUPTI's helpers, NCCL..."""
    unlisted = sorted(
        path
        for path in _nvidia_files(built_image)
        if not any(fnmatch.fnmatch(path, pattern) for pattern in _REDISTRIBUTABLE)
    )

    assert unlisted == []


@pytest.mark.parametrize("path", _LOADED_AT_RUNTIME)
def test_the_image_keeps_what_tensorflow_loads_on_the_gpu(built_image: str, path: str) -> None:
    """Trimming to the license's list must not take out anything the GPU path needs."""
    assert path in _nvidia_files(built_image)
