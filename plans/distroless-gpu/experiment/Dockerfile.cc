# Both stages use the same image, so the virtual environment built in the first runs in the second.
# System package versions are not pinned individually.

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
COPY packages/cli/pyproject.toml packages/cli/
COPY packages/config/pyproject.toml packages/config/
COPY packages/data/pyproject.toml packages/data/
COPY packages/models/pyproject.toml packages/models/
COPY packages/training/pyproject.toml packages/training/
COPY packages/utils/pyproject.toml packages/utils/
RUN uv sync --locked --no-dev --no-install-workspace --no-cache

COPY packages/ packages/
COPY apps/api/ apps/api/
RUN uv sync --locked --no-dev --no-cache

# Stage 2: collect the shared libraries OpenCV needs (the distroless image has none of them)
FROM python:3.13.18-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS libs
RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0t64 libsm6 libxext6 libxrender1 libgomp1 libgl1 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /usr/local /usr/local
RUN mkdir -p /deps/usr/lib/x86_64-linux-gnu && find /app/.venv /usr/local/lib/python3.13/lib-dynload /usr/local/lib -maxdepth 6 \( -name '*.so*' \) \( -path '*cv2*' -o -path '*lib-dynload*' -o -name 'libpython*' \) | xargs ldd 2>/dev/null \
    | awk '/=> \//{print $3}' | sort -u \
    | grep -vE '/(libc|libm|libdl|libpthread|librt|libgcc_s|libstdc\+\+)\.so' \
    | xargs -I{} cp -L {} /deps/usr/lib/x86_64-linux-gnu/

# Stage 3: runtime
FROM gcr.io/distroless/cc-debian13@sha256:d3060f1f46d2e4b2e11b5dfc1244df4402ec9f3e3cc2ecca5eae6bd1ee76890a
COPY --from=libs /deps/ /
COPY --from=builder /usr/local/bin/python3.13 /usr/local/bin/python3.13
COPY --from=builder /usr/local/lib/python3.13 /usr/local/lib/python3.13
COPY --from=builder /usr/local/lib/libpython3.13.so.1.0 /usr/local/lib/
ENV LD_LIBRARY_PATH=/usr/local/lib
COPY --from=builder /app/.venv/lib/python3.13/site-packages /app/site-packages
COPY --from=builder /app/packages /app/packages
COPY --from=builder /app/apps/api /app/apps/api
ENV PYTHONPATH=/app/site-packages:/app/packages/config:/app/packages/utils:/app/packages/data:/app/packages/models:/app/packages/training:/app/packages/cli:/app/apps/api \
    IMG_CLASSIFIER_MODEL_DIR=/app/apps/api/img_classifier_api/static PYTHONUNBUFFERED=1 MPLCONFIGDIR=/tmp/matplotlib
USER 10001
WORKDIR /app/apps/api
ENTRYPOINT ["/usr/local/bin/python3.13", "-m", "uvicorn", "img_classifier_api.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
