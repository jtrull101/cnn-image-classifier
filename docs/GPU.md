# GPU

The API trains and predicts on an NVIDIA GPU when it can see one, and on the CPU when it cannot.
Nothing needs configuring.

## Running with the GPU

The host needs an NVIDIA driver and the
[NVIDIA container toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html),
which registers the `nvidia` runtime with Docker. Then:

```fish
make up
```

`make up` (and `make up-local`) asks Docker whether it can provide a GPU
(`scripts/compose-files.sh`). If so, it adds `docker-compose.gpu.yml`, which reserves every GPU for
the `api` service. If not, the stack runs on the CPU. Set `IMG_CLASSIFIER_GPU=off` to force that.

## What the API does

At startup it lets TensorFlow allocate GPU memory as needed instead of reserving the whole card, so
several processes can share it, and logs the device. `GET /health` reports it:

```json
{"status": "healthy", "compute_device": "gpu", "gpu_count": 1}
```

`IMG_CLASSIFIER_DEVICE` is `auto` (the default) or `cpu`, which hides the GPUs from TensorFlow.
Any other value stops the server at startup.

## Running the image without Compose

```fish
docker run --gpus all -p 8000:8000 img-classifier-api
```

## Tests

The image tests request the GPU only when the host has one, and assert the matching result, so they
pass on both kinds of machine. Parallel test workers share one card, so `conftest.py` turns on
memory growth for them.

## Image size

The CUDA libraries add about 5 GB to the image, which is why it is far larger than a CPU-only one.

## NVIDIA's libraries and their license

The image contains NVIDIA's CUDA and cuDNN runtime libraries. They stay under NVIDIA's own license,
the [CUDA Toolkit EULA](https://docs.nvidia.com/cuda/eula/index.html) and the cuDNN license, whose
texts are in each package's `licenses` folder inside the image (`/app/site-packages/nvidia`). They
are not covered by this project's license.

- This project's source can be open source: it contains no NVIDIA code, and `pip` fetches the
  libraries from PyPI under NVIDIA's terms.
- The image holds only the files NVIDIA lists as redistributable, and `ptxas` is not one of them.
  That is why training runs with XLA off. `test_image_contents.py` fails if the image gains any other
  NVIDIA file.
- XLA is opt-in: `make cuda-tools` downloads `ptxas` from NVIDIA's wheel on PyPI, with the
  checksum `uv.lock` pins, into `./cuda-tools`. `make up` then mounts it into the API container
  and training turns XLA on. Fetching it is your acceptance of NVIDIA's license, not ours to give.
  See [ADR 13](adr/0013-opt-in-xla-with-a-user-fetched-ptxas.md) for the timings.
- Anyone who republishes the image must keep NVIDIA's libraries under NVIDIA's license, and may not
  offer them under another one.

