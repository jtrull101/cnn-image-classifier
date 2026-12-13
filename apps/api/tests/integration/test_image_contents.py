"""The built image carries only the CUDA libraries TensorFlow loads on one GPU."""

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

_LIST_CUDA_LIBRARIES = (
    "import os; print(*sorted(os.listdir('/app/site-packages/nvidia')), sep=chr(10))"
)

# Multi-GPU and multi-node libraries: nothing in the image loads them, and together they are
# about 1.4 GB. The libraries TensorFlow does load are named in the next test.
_UNUSED_CUDA_LIBRARIES = ["nccl", "nvshmem"]
_LOADED_CUDA_LIBRARIES = [
    "cublas",
    "cuda_nvrtc",
    "cuda_runtime",
    "cudnn",
    "cufft",
    "curand",
    "cusolver",
    "cusparse",
    "nvjitlink",
]


def _cuda_libraries(image: str) -> set[str]:
    """The directory names under the image's `nvidia` package."""
    result = subprocess.run(
        ["docker", "run", "--rm", "--entrypoint", "python", image, "-c", _LIST_CUDA_LIBRARIES],
        check=True,
        capture_output=True,
        text=True,
        timeout=_RUN_TIMEOUT_SECONDS,
    )
    return set(result.stdout.split())


@pytest.mark.parametrize("library", _UNUSED_CUDA_LIBRARIES)
def test_the_image_leaves_out_cuda_libraries_nothing_loads(built_image: str, library: str) -> None:
    """Each one saves hundreds of megabytes of image to pull and scan."""
    assert library not in _cuda_libraries(built_image)


@pytest.mark.parametrize("library", _LOADED_CUDA_LIBRARIES)
def test_the_image_keeps_the_cuda_libraries_tensorflow_loads(
    built_image: str, library: str
) -> None:
    """Trimming must not take out anything the GPU path needs."""
    assert library in _cuda_libraries(built_image)
