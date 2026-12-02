"""Session-scoped fixtures for container-based integration tests.

Builds the API Docker image once per test session, starts a container,
waits for the app to log that it finished starting, checks the health endpoint once, then yields
pre-configured httpx clients.
Tests that use these fixtures require a running Docker daemon. Without one they are
skipped on a developer machine and fail in CI. A broken image or container always fails.
"""

import io
import os
import subprocess
import threading
from collections.abc import Generator
from pathlib import Path

import httpx
import numpy as np
import pytest
from PIL import Image
from testcontainers.core.container import DockerContainer

# ---------------------------------------------------------------------------
# Database Isolation for Integration Tests
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session", autouse=True)
def _isolate_integration_database(tmp_path_factory, worker_id):
    """
    Ensure each pytest-xdist worker uses a separate database file.

    This prevents race conditions when parallel workers try to initialize
    the same database file simultaneously. For non-parallel runs (worker_id == 'master'),
    uses the default database location.
    """
    if worker_id == "master":
        # Not running with xdist, use default database
        yield
        return

    # Create a unique database file for this worker
    tmp_dir = tmp_path_factory.mktemp("db")
    db_file = tmp_dir / f"predictions_worker_{worker_id}.db"
    db_url = f"sqlite:///{db_file}"

    # Set DATABASE_URL environment variable for this worker
    os.environ["DATABASE_URL"] = db_url

    # Reset database initialization state to allow re-initialization with new URL
    from img_classifier_api.database import reset_db_state

    reset_db_state()

    yield

    # Cleanup: remove worker-specific database
    if db_file.exists():
        db_file.unlink()


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_REPO_ROOT = Path(__file__).parents[4]  # …/alz-mri-neural-network
_DOCKERFILE = "apps/api/Dockerfile"
_IMAGE_TAG = "img-classifier-api:test"
_CONTAINER_PORT = 8000
_TEST_API_KEY = "test-secret-key-for-integration"
_STARTUP_TIMEOUT = 150  # seconds — TF + Keras model load can take 30–90 s
_HEALTH_REQUEST_TIMEOUT = 5  # seconds
_STARTUP_MESSAGE = b"Application startup complete"  # uvicorn logs it once the lifespan finished


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _wait_for_startup(container: DockerContainer, timeout: float = _STARTUP_TIMEOUT) -> None:
    """Block until the app logs that it finished starting, which includes loading the model.

    This reads the container's log stream, so it wakes on the event itself instead of polling.
    A timer closes the stream at the deadline, and a container that exits ends it at once.
    """
    stream = container.get_wrapped_container().logs(stream=True, follow=True)
    expired = threading.Event()

    def expire() -> None:
        expired.set()
        stream.close()

    deadline = threading.Timer(timeout, expire)
    deadline.start()
    seen = b""
    try:
        for chunk in stream:
            seen += chunk
            if _STARTUP_MESSAGE in seen:
                return
            # Keep only what a message split across two chunks could still need.
            seen = seen[-len(_STARTUP_MESSAGE) :]
    finally:
        deadline.cancel()
        stream.close()
        # close() shuts the socket but leaves the HTTP response open, which would later warn
        # of a leaked socket. Docker offers no public way to reach the response, and its type
        # stubs do not declare the attribute.
        vars(stream)["_response"].close()
    if expired.is_set():
        raise RuntimeError(f"Container did not finish starting within {timeout}s")
    raise RuntimeError("Container exited before it finished starting")


def _assert_healthy(base_url: str) -> None:
    """Fail unless GET /health answers 200 through the mapped port."""
    response = httpx.get(f"{base_url}/health", timeout=_HEALTH_REQUEST_TIMEOUT)
    if response.status_code != httpx.codes.OK:
        raise RuntimeError(f"GET /health answered {response.status_code}")


def _make_test_jpeg(width: int = 64, height: int = 64, seed: int = 42) -> bytes:
    """Return valid JPEG bytes generated via PIL (accepted by cv2.imdecode)."""
    rng = np.random.default_rng(seed)
    pixel_data = (rng.random((height, width, 3)) * 255).astype(np.uint8)
    img = Image.fromarray(pixel_data, mode="RGB")
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def built_image() -> Generator[str]:
    """Build the Docker image once for the entire test session.

    Skips when Docker is not available, except in CI, where a skip would pass
    without testing the image. A failed build always fails.
    """
    try:
        subprocess.run(
            ["docker", "info"],
            check=True,
            capture_output=True,
            timeout=15,
        )
    except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired) as exc:
        unavailable = pytest.fail if os.environ.get("CI") else pytest.skip
        unavailable(f"Docker not available: {exc}")

    build_result = subprocess.run(
        [
            "docker",
            "build",
            "-f",
            _DOCKERFILE,
            "-t",
            _IMAGE_TAG,
            ".",
        ],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,  # a failed build is handled below
        timeout=600,  # image build can take a few minutes on first run
    )
    if build_result.returncode != 0:
        pytest.fail(
            f"Docker build failed (exit {build_result.returncode}):\n{build_result.stderr[-2000:]}"
        )

    yield _IMAGE_TAG

    # Teardown: remove the test image to keep the Docker daemon tidy.
    subprocess.run(
        ["docker", "rmi", "--force", _IMAGE_TAG],
        capture_output=True,
        check=False,  # best-effort cleanup
        timeout=30,
    )


@pytest.fixture(scope="session")
def api_server(
    built_image: str,
) -> Generator[tuple[str, str]]:
    """Start the API container and wait until it is healthy.

    Yields ``(base_url, api_key)`` so tests can construct their own clients
    or use the pre-configured helpers below.
    """
    from testcontainers.core.container import DockerContainer

    container: DockerContainer = (
        DockerContainer(built_image)
        .with_env("IMG_CLASSIFIER_API_KEY", _TEST_API_KEY)
        .with_env("IMG_CLASSIFIER_MODEL_DIR", "/app/apps/api/img_classifier_api/static")
        .with_exposed_ports(_CONTAINER_PORT)
    )

    container.start()
    try:
        host = container.get_container_host_ip()
        port = container.get_exposed_port(_CONTAINER_PORT)
        base_url = f"http://{host}:{port}"
        try:
            _wait_for_startup(container)
            _assert_healthy(base_url)
        except RuntimeError as exc:
            stdout, stderr = container.get_logs()
            logs = (stdout + stderr).decode("utf-8", errors="replace")[-3000:]
            pytest.fail(f"{exc}\n\n--- container logs ---\n{logs}")
        yield base_url, _TEST_API_KEY
    finally:
        container.stop()


@pytest.fixture(scope="session")
def authed(api_server: tuple[str, str]) -> Generator[httpx.Client]:
    """httpx.Client with correct API key header."""
    base_url, api_key = api_server
    with httpx.Client(
        base_url=base_url,
        headers={"X-API-Key": api_key},
        timeout=30,
    ) as client:
        yield client


@pytest.fixture(scope="session")
def anon(api_server: tuple[str, str]) -> Generator[httpx.Client]:
    """httpx.Client with no authentication headers."""
    base_url, _ = api_server
    with httpx.Client(base_url=base_url, timeout=30) as client:
        yield client


@pytest.fixture(scope="session")
def wrong_key(api_server: tuple[str, str]) -> Generator[httpx.Client]:
    """httpx.Client with a deliberately incorrect API key."""
    base_url, _ = api_server
    with httpx.Client(
        base_url=base_url,
        headers={"X-API-Key": "totally-wrong-key"},
        timeout=30,
    ) as client:
        yield client


@pytest.fixture(scope="module")
def test_jpeg() -> bytes:
    """A real 64×64 JPEG image accepted by OpenCV."""
    return _make_test_jpeg()
