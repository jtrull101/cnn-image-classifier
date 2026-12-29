"""Security-focused tests for the FastAPI image classification application.

Covers:
- Path traversal prevention in model loading (item 2)
- File upload size limits (item 4)
"""

import io
import os
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_png_bytes(width: int = 4, height: int = 4) -> bytes:
    """Return a minimal valid PNG file as bytes."""
    import struct
    import zlib

    def chunk(name: bytes, data: bytes) -> bytes:
        c = name + data
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(c))

    signature = b"\x89PNG\r\n\x1a\n"
    ihdr = chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    # Build minimal IDAT (raw, unfiltered RGB rows)
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * width for _ in range(height))
    idat = chunk(b"IDAT", zlib.compress(raw))
    iend = chunk(b"IEND", b"")
    return signature + ihdr + idat + iend


def _large_bytes(size_mb: int = 11) -> bytes:
    """Return a byte string larger than the default upload limit."""
    return b"X" * (size_mb * 1024 * 1024)


# ---------------------------------------------------------------------------
# Path traversal prevention tests
# ---------------------------------------------------------------------------


class TestPathTraversal:
    """Model loading endpoint rejects paths outside allowed directories."""

    @pytest.fixture
    def client(self):
        from img_classifier_api.app import app

        return TestClient(app, raise_server_exceptions=False)

    @pytest.mark.parametrize(
        "malicious_path",
        [
            # Classic traversal sequences
            "../../etc/passwd",
            "/etc/shadow",
            "../../../../etc/hosts",
            "/root/.ssh/id_rsa",
            "/tmp/../etc/passwd",
            pytest.param("/outside/discover.keras", id="forbidden-reserved-stem"),
            pytest.param("/outside/  .keras", id="forbidden-blank-stem"),
            # URL-encoded variants (must be caught if path is decoded before the guard)
            "..%2Fetc%2Fpasswd",
            "%2e%2e%2fetc%2fpasswd",
            "..%2F..%2Fetc%2Fshadow",
        ],
    )
    def test_path_traversal_returns_403(self, client, malicious_path):
        response = client.post(
            "/api/v1/models/load",
            json={"model_path": malicious_path},
        )
        assert response.status_code == 403, (
            f"Expected 403 for path '{malicious_path}', got {response.status_code}"
        )

    def test_allowed_path_does_not_return_403(self, client, tmp_path):
        """A path inside an allowed dir returns 404 (not found) not 403 (forbidden)."""
        # Temporarily make tmp_path one of the allowed dirs via env var
        with patch.dict(os.environ, {"IMG_CLASSIFIER_MODEL_DIR": str(tmp_path)}):
            response = client.post(
                "/api/v1/models/load",
                json={"model_path": str(tmp_path / "model.keras")},
            )
        # 404 means the file was not there — traversal check passed
        assert response.status_code == 404


# ---------------------------------------------------------------------------
# File upload size limit tests
# ---------------------------------------------------------------------------


class TestFileUploadSizeLimit:
    """Oversized uploads are rejected before inference."""

    @pytest.fixture(autouse=True)
    def _small_upload_limit(self, monkeypatch):
        # A tiny limit keeps the tests fast
        monkeypatch.setenv("IMG_CLASSIFIER_MAX_UPLOAD_BYTES", "1024")

    @pytest.fixture
    def client(self):
        from img_classifier_api.app import app

        return TestClient(app, raise_server_exceptions=False)

    def test_oversized_file_returns_413(self, client):
        big_data = b"X" * (2 * 1024)  # 2 KB — above 1 KB limit
        response = client.post(
            "/api/v1/predict",
            files={"file": ("big.png", io.BytesIO(big_data), "image/png")},
        )
        assert response.status_code == 413

    def test_valid_size_is_accepted(self, client):
        """A small valid-sized PNG must pass the size gate (may fail for other reasons)."""
        png = _make_png_bytes()  # Tiny PNG well under 1 KB
        response = client.post(
            "/api/v1/predict",
            files={"file": ("small.png", io.BytesIO(png), "image/png")},
        )
        # 413 must not occur — other errors (no model, decode error) are acceptable
        assert response.status_code != 413

    def test_non_image_content_type_rejected(self, client):
        response = client.post(
            "/api/v1/predict",
            files={"file": ("payload.txt", io.BytesIO(b"malicious"), "text/plain")},
        )
        assert response.status_code == 400
