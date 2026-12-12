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
