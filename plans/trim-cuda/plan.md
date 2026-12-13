# Leave unused CUDA libraries out of the image

Measured in the built image (`/app/site-packages/nvidia`, 5.3 GB): `nvshmem` 953 MB and `nccl` 437 MB.
Both are for multi-GPU and multi-node training. No shared library in the image references either one
(checked by scanning every `.so`), and TensorFlow loads the other nine CUDA libraries.

- [x] Test first: `test_image_contents.py` failed for `nccl` and `nvshmem`; the nine loaded libraries passed
- [x] Delete both directories in the builder stage, so the runtime copy never has them
- [x] GPU training and prediction in the trimmed image still pass (`test_compute_device_image.py`, RTX 2060)
- [ ] `cuda_nvcc` (99 MB) stays: XLA looks for its `ptxas` and `libdevice`; a smaller trim is not worth the risk

Saves about 1.4 GB of the layers to pull and scan.
