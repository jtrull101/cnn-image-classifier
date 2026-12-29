# Three stages. The builder installs the locked dependencies, including the CUDA libraries that
# let TensorFlow use an NVIDIA GPU. The library stage gathers the system libraries OpenCV needs.
# UBI Micro supplies the patched C runtime. Remove its shell and bring the Python interpreter,
# native extensions and CA bundle from the same Debian stage.
# Refresh the verified Debian package set explicitly with make debian-lock.

# Stage 1: install dependencies
FROM python:3.13.18-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS builder

COPY --from=ghcr.io/astral-sh/uv:0.13.10@sha256:a3ea1357342c1a4bf9a0c53a3deb1b55379aefa037338d8113d5771efa01774f /uv /usr/local/bin/uv

# Use the image's interpreter; never another system Python or a downloaded one.
ENV UV_PYTHON=/usr/local/bin/python3 \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy

WORKDIR /app

# Third-party dependencies need only the project manifests, so this layer survives source changes.
COPY pyproject.toml uv.lock ./
COPY apps/api/pyproject.toml apps/api/
COPY proto/pyproject.toml proto/
COPY packages/cli/pyproject.toml packages/cli/
COPY packages/config/pyproject.toml packages/config/
COPY packages/data/pyproject.toml packages/data/
COPY packages/models/pyproject.toml packages/models/
COPY packages/training/pyproject.toml packages/training/
COPY packages/utils/pyproject.toml packages/utils/
RUN uv sync --locked --no-dev --group rpc-build --no-install-workspace --no-cache

COPY packages/ packages/
COPY proto/ proto/
COPY apps/api/ apps/api/
# Compile workspace bindings with only the backend packages verified by uv.lock.
# The second sync removes build tools before copying the runtime environment.
RUN --network=none uv sync --locked --no-dev --group rpc-build --no-build-isolation --offline --no-cache \
    && uv sync --locked --no-dev --offline --no-cache

# Ship only the NVIDIA files NVIDIA's licenses list as redistributable (Attachment A of the CUDA
# EULA, and the cuDNN license), and none that nothing loads. Everything else in the wheels is for
# internal use: ptxas (so XLA is off unless an operator mounts it, see xla_compilation), the compiler library, CUPTI's helper
# libraries, cuSOLVER's multi-GPU library, NCCL and NVSHMEM, the headers and static libraries.
# libdevice.10.bc stays because TensorFlow's own GPU kernels load it. The runtime stage copies the
# environment from here, so deleting in this stage keeps them out of the final image.
RUN cd /app/.venv/lib/python3.13/site-packages/nvidia \
    && rm -rf cuda_cupti cuda_cccl nccl nvshmem cuda_nvcc/bin cuda_nvcc/nvvm/lib64 \
    && rm -f cusolver/lib/libcusolverMg.so.* cuda_nvrtc/lib/*.alt.* \
    && find . -type d -name include -prune -exec rm -rf {} + \
    && find . -name '*.a' -delete

# The runtime stage creates the data directory with the app user as its owner; copying one over an
# existing directory would keep the old owner.
RUN rm -rf apps/api/data

# Stage 2: gather what UBI Micro lacks
FROM python:3.13.18-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS libs

# Verify each archive against the signed snapshot transaction before installing offline.
COPY apps/api/debian.lock /tmp/debian.lock
RUN set -eu; install -d -o _apt /debs; \
    while read -r digest file url; do \
        /usr/lib/apt/apt-helper download-file "$url" "/debs/$file" "SHA256:$digest"; \
    done < /tmp/debian.lock
RUN --network=none DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends /debs/*.deb

COPY --from=builder /app/.venv /app/.venv

# The app installs nothing at runtime, and pip's and setuptools' vendored copies of urllib3 and
# msgpack would otherwise be vulnerable code in the image.
RUN rm -rf /usr/local/lib/python3.13/ensurepip /usr/local/lib/python3.13/site-packages/* \
    /usr/local/bin/pip* /usr/local/bin/python3*-config /usr/local/bin/python-config

# Every shared library the OpenCV and Python extension modules load, except glibc and libgcc
# supplied by UBI. Include libstdc++ for TensorFlow even when OpenCV does not link it.
RUN mkdir -p /deps/usr/lib/x86_64-linux-gnu \
    && find /app/.venv /usr/local/lib/python3.13/lib-dynload /usr/local/lib \
        \( -name '*.so*' \) \( -path '*cv2*' -o -path '*lib-dynload*' -o -name 'libpython*' \) \
        | xargs ldd 2>/dev/null | awk '/=> \//{print $3}' | sort -u \
        | grep -vE '/(libc|libm|libdl|libpthread|librt|libgcc_s)\.so' \
        | xargs -I{} cp -L {} /deps/usr/lib/x86_64-linux-gnu/ \
    && cp -L /usr/lib/x86_64-linux-gnu/libstdc++.so.6 /deps/usr/lib/x86_64-linux-gnu/

# The directories the app writes to, owned by the app user (UID 10001). Named volumes copy this
# ownership on first use. Models, datasets and training output default to ~/.local/share.
RUN mkdir -p /skel/app/apps/api/data /skel/home/app/.local/share/img_classifier

# Stage 3: runtime
FROM registry.access.redhat.com/ubi10/ubi-micro:10.3-1797495513@sha256:1521ee33ad17174d49e378027232eaf0ca114288e4db3a1d9e6a1a73febfd805

RUN rm /usr/bin/sh /usr/bin/bash /usr/bin/bashbug /usr/bin/bashbug-64

COPY --from=libs /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt
ENV SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt
COPY --from=libs /deps/ /
COPY --from=libs /usr/local/bin/python3.13 /usr/local/bin/python3.13
COPY --from=libs /usr/local/lib/python3.13 /usr/local/lib/python3.13
COPY --from=libs /usr/local/lib/libpython3.13.so.1.0 /usr/local/lib/libpython3.13.so.1.0
# A symlink in the builder stage becomes a plain copy here, so name the interpreter explicitly.
COPY --from=libs /usr/local/bin/python3.13 /usr/local/bin/python3
COPY --from=libs /usr/local/bin/python3.13 /usr/local/bin/python

# The virtual environment's own interpreter is not used: its packages go straight on the path.
COPY --from=builder /app/.venv/lib/python3.13/site-packages /app/site-packages
COPY --from=builder /app/packages /app/packages
COPY --from=builder /app/apps/api /app/apps/api

# Only these directories belong to the app user (UID 10001); named volumes copy that ownership on
# first use. They come last so the copies above do not reset it.
COPY --from=libs --chown=10001:10001 /skel/app/apps/api/data /app/apps/api/data
COPY --from=libs --chown=10001:10001 /skel/home/app /home/app

ENV LD_LIBRARY_PATH=/usr/local/lib:/usr/lib/x86_64-linux-gnu
# The workspace packages are installed editable, which only a .pth file in the virtual
# environment knows about, so each one is named here.
ENV PYTHONPATH=/app/site-packages:/app/packages/config:/app/packages/utils:/app/packages/data:/app/packages/models:/app/packages/training:/app/packages/cli:/app/apps/api
# Point to static/ so expected default models are auto-discovered
ENV IMG_CLASSIFIER_MODEL_DIR=/app/apps/api/img_classifier_api/static
ENV PYTHONUNBUFFERED=1
# Scripts that run outside the API (training from a shell, say) share the GPU the same way.
ENV TF_FORCE_GPU_ALLOW_GROWTH=true
# TensorFlow's own CPU kernels, not oneDNN's: TensorFlow turns oneDNN on for CPUs with AVX-VNNI,
# and oneDNN runs these models' convolutions with its reference kernel there (5.1 s a prediction
# on a Core Ultra 7 155H, 0.05 s with it off). See tests/integration/test_onednn_off_image.py.
ENV TF_ENABLE_ONEDNN_OPTS=0
# The image has no passwd entry for the app user, so say where its home is.
ENV HOME=/home/app
# Index the runtime fonts once. Compose mounts a fresh /tmp on every launch.
ENV MPLCONFIGDIR=/app/apps/api/img_classifier_api/_font_cache
RUN ["python", "-B", "-c", "import matplotlib.font_manager"]
# Keep the runtime cache writable for plots even with a read-only root.
ENV MPLCONFIGDIR=/tmp/matplotlib

# The runtime UID cannot cache imported modules on a read-only filesystem.
RUN ["python", "-m", "compileall", "-q", "/app/site-packages/tensorflow", "/app/site-packages/keras"]

USER 10001
EXPOSE 8000
WORKDIR /app/apps/api

HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]

CMD ["python", "-m", "uvicorn", "img_classifier_api.app:app", \
     "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log"]
