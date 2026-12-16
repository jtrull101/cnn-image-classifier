# Ship only the CUDA files NVIDIA lists as redistributable

The image is published, so it distributes NVIDIA's libraries. The CUDA EULA (Attachment A) and the
cuDNN license name what may be redistributed; everything else is for internal use. See ADR 12.

- [x] Read the licenses in the wheels and NVIDIA's current EULA; list what the image holds
- [x] Find what TensorFlow loads on the GPU (`/proc/self/maps`): cuBLAS(+Lt), cudart, cuDNN, cuFFT,
  cuSOLVER, cuSPARSE, nvJitLink; plus `libdevice.10.bc` for its generated kernels
- [x] Found that removing `ptxas` breaks every architecture while XLA is on (Keras default), including
  models saved with XLA on
- [x] Tests first: `jit_compile` is False after `compile` and after both load paths (3 failed)
- [x] `XLA_COMPILATION = False` in `img_classifier_models`, used by `compile`, `BaseModel.load` and the
  API's `load_model`
- [x] Dockerfile deletes unlisted and unused files
- [x] `test_image_contents.py`: every file under `nvidia/` matches the licenses' lists; the libraries
  TensorFlow loads are present
- [x] The GPU image test trains through the project's `compile` step
- [x] ADR 12, `docs/GPU.md`
- [x] Image tests pass on the GPU host (RTX 2060): 11 contents tests, 4 GPU tests
- [x] CI green (#164)
