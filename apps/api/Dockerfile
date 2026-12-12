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

# Stage 2: runtime
FROM python:3.13.18-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

# Security updates published since the base image was built, then the libraries that OpenCV and
# TensorFlow load at runtime. pip is removed: the app installs nothing at runtime, and pip's
# vendored copies of urllib3 and msgpack would otherwise be vulnerable code in the image.
RUN apt-get update && apt-get upgrade -y --no-install-recommends && python -m pip uninstall -y pip && apt-get install -y --no-install-recommends \
    libglib2.0-0t64 \
    libsm6 \
    libxext6 \
    libxrender1 \
    libgomp1 \
    libgl1 \
    && rm -rf /var/lib/apt/lists/*

# A home directory is needed: models, datasets and training output default to ~/.local/share.
RUN useradd --create-home --uid 10001 app

WORKDIR /app

COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/packages /app/packages
COPY --from=builder /app/apps/api /app/apps/api

# The SQLite database directory and the models/datasets/training directory are all the app writes to.
RUN mkdir -p apps/api/data /home/app/.local/share/img_classifier \
    && chown -R app:app apps/api/data /home/app/.local

ENV PATH="/app/.venv/bin:$PATH"
# Point to static/ so expected default models are auto-discovered
ENV IMG_CLASSIFIER_MODEL_DIR=/app/apps/api/img_classifier_api/static
ENV PYTHONUNBUFFERED=1
# The root filesystem may be read-only; matplotlib keeps its cache in /tmp
ENV MPLCONFIGDIR=/tmp/matplotlib

USER app
EXPOSE 8000
WORKDIR /app/apps/api

HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]

CMD ["uvicorn", "img_classifier_api.app:app", \
     "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
