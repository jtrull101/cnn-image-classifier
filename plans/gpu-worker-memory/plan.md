# Share one CUDA device across parallel test workers

- [x] Reproduce cuBLAS failures on the 6 GiB GPU under eight workers.
- [x] Verify the CUDA asynchronous allocator with the original model and training tests.
- [x] Add a repeatable stress target that requires a GPU and preserves the worker count.
- [x] Check the target, CPU rejection, repeated GPU runs and full suite separately.

Use an explicit target because the allocator requires CUDA memory pool support.
Keep production and ordinary pytest configuration unchanged.

## Local verification on the 6 GiB RTX 2060

The default allocator left one worker holding 2,148 MiB at a failed training
checkpoint. Two of 113 cases failed with unavailable cuBLAS backends.
With the asynchronous allocator the largest observed worker at that checkpoint
used 902 MiB. Use `make test-gpu-stress` on CUDA memory pool capable hosts.
For broader verification, set `TF_GPU_ALLOCATOR=cuda_malloc_async` in the
test process environment before TensorFlow loads.

| Coverage | Evidence |
| --- | --- |
| Unit | 209 Makefile cases passed. |
| Integration and positive | The target ran all 113 model and training tests on eight workers. |
| Negative and chaos | With GPU visibility removed, the preflight rejected the run before pytest. Restoring visibility ran the target successfully. |
| Stress and load | Ten consecutive eight-worker runs passed 113 cases each. The slowest took 40.96 seconds. No service latency budget applies to a test command. |
| Mutation | The Makefile test rejected five temporary mutations covering export, device type, concurrency and loss of either workload. |

Before adding the target, the broader eight-worker Python run on 83ba3f02
passed 2,641 tests with 97.05% coverage, excluding browser and image suites
run separately. This is not a full-suite streak. The Pillow audit still
blocks make check.
