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
import uuid
from collections.abc import Callable, Generator, Mapping
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path

import httpx
import numpy as np
import pytest
from docker.types import DeviceRequest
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
# A build with nothing cached took 622 s: the CUDA libraries are about 5 GB to download and copy.
_IMAGE_BUILD_SECONDS = 1200
_STARTUP_TIMEOUT = 150  # seconds — TF + Keras model load can take 30–90 s
_LOG_TIMEOUT = 30  # seconds — a line written just after a response
_HEALTH_REQUEST_TIMEOUT = 5  # seconds
# uvicorn logs "Application startup complete" while the lifespan runs, before it opens the socket, so
# a request sent on that line can be reset. "Uvicorn running on" is logged once it is listening.
_STARTUP_MESSAGE = b"Uvicorn running on"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _wait_for_log(container: DockerContainer, marker: bytes, timeout: float, what: str) -> None:
    """Block until the container logs ``marker``, and fail at the deadline or if it exits first.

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
            if marker in seen:
                return
            # Keep only what a message split across two chunks could still need.
            seen = seen[-len(marker) :]
    finally:
        deadline.cancel()
        stream.close()
        # close() shuts the socket but leaves the HTTP response open, which would later warn
        # of a leaked socket. Docker offers no public way to reach the response, and its type
        # stubs do not declare the attribute.
        vars(stream)["_response"].close()
    if expired.is_set():
        raise RuntimeError(f"Container did not {what} within {timeout}s")
    raise RuntimeError(f"Container exited before it could {what}")


def _wait_for_startup(container: DockerContainer, timeout: float = _STARTUP_TIMEOUT) -> None:
    """Block until the server logs that it is listening, which is after the model has loaded."""
    _wait_for_log(container, _STARTUP_MESSAGE, timeout, "finish starting")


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

    # The Make process owns this tag until all xdist workers have finished.
    if image := os.environ.get("CLASSIFIER_CHECK_IMAGE"):
        yield image
        return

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
        timeout=_IMAGE_BUILD_SECONDS,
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
def host_has_gpu() -> bool:
    """Whether Docker here can give containers an NVIDIA GPU, as `make up` decides it."""
    chosen = subprocess.run(
        ["bash", str(_REPO_ROOT / "scripts" / "compose-files.sh")],
        cwd=_REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    ).stdout
    return "docker-compose.gpu.yml" in chosen


@pytest.fixture(scope="session")
def run_api(
    built_image: str, host_has_gpu: bool
) -> Callable[[Mapping[str, str]], AbstractContextManager[DockerContainer]]:
    """A factory that runs the image with the given environment and yields the started container.

    The GPU is requested whenever the host has one, so the image itself must choose between it
    and the CPU.
    """

    @contextmanager
    def run(environment: Mapping[str, str]) -> Generator[DockerContainer]:
        container = DockerContainer(built_image).with_exposed_ports(_CONTAINER_PORT)
        container = container.with_env("IMG_CLASSIFIER_AUTH_DISABLED", "true")
        for name, value in environment.items():
            container = container.with_env(name, value)
        if host_has_gpu:
            container = container.with_kwargs(
                device_requests=[DeviceRequest(count=-1, capabilities=[["gpu"]])]
            )
        container.start()
        try:
            _wait_for_startup(container)
            yield container
        finally:
            container.stop()

    return run


@pytest.fixture(scope="session")
def wait_for_log() -> Callable[[DockerContainer, bytes], None]:
    """Block until the container logs the given bytes; some lines are written after a response."""

    def wait(container: DockerContainer, marker: bytes) -> None:
        _wait_for_log(container, marker, _LOG_TIMEOUT, "log the expected line")

    return wait


@pytest.fixture(scope="session")
def start_api(
    run_api: Callable[[Mapping[str, str]], AbstractContextManager[DockerContainer]],
) -> Callable[[Mapping[str, str]], AbstractContextManager[str]]:
    """A factory that runs the image with the given environment and yields its base URL."""

    @contextmanager
    def start(environment: Mapping[str, str]) -> Generator[str]:
        with run_api(environment) as container:
            host = container.get_container_host_ip()
            yield f"http://{host}:{container.get_exposed_port(_CONTAINER_PORT)}"

    return start


# h5py ships plain HDF5 data fixtures. Inspect dependency files for model metadata too.
_CHECK_MODEL_FILES = """
from pathlib import Path
import h5py

for path in Path("/app").rglob("*"):
    suffix = path.suffix.lower()
    if suffix == ".keras":
        raise SystemExit(f"Bundled model: {path}")
    if suffix in (".h5", ".hdf5"):
        with h5py.File(path, "r") as data:
            if ("site-packages" not in path.parts or "model_config" in data.attrs
                    or "layer_names" in data.attrs or "model_weights" in data):
                raise SystemExit(f"Bundled HDF5 model: {path}")
"""


@pytest.fixture
def weight_free_image(built_image: str) -> Generator[str]:
    """Share the regular build's cached dependencies and own only the new tag."""
    tag = f"{built_image}-empty-{uuid.uuid4().hex}"
    subprocess.run(
        ["make", "image-without-models", f"EMPTY_IMAGE={tag}"],
        cwd=_REPO_ROOT,
        check=True,
        timeout=_IMAGE_BUILD_SECONDS,
    )
    try:
        yield tag
    finally:
        subprocess.run(["docker", "image", "rm", tag], check=True, timeout=30)


@pytest.fixture
def empty_model_api(weight_free_image: str) -> Generator[httpx.Client]:
    """Start the weight-free image with its own unmodified filesystem."""
    container = (
        DockerContainer(weight_free_image)
        .with_env("IMG_CLASSIFIER_AUTH_DISABLED", "true")
        .with_exposed_ports(_CONTAINER_PORT)
    )
    with container:
        _wait_for_startup(container)
        probe = container.exec(["python", "-c", _CHECK_MODEL_FILES])
        assert probe.exit_code == 0, probe.output
        host = container.get_container_host_ip()
        port = container.get_exposed_port(_CONTAINER_PORT)
        with httpx.Client(base_url=f"http://{host}:{port}", timeout=_HEALTH_REQUEST_TIMEOUT) as api:
            yield api


@pytest.fixture(scope="session")
def api_server(
    built_image: str,
) -> Generator[str]:
    """Start the API container, wait until it is healthy and yield its base URL.

    Authentication is off here; test_keycloak_stack.py exercises it against a real Keycloak.
    """
    from testcontainers.core.container import DockerContainer

    container: DockerContainer = (
        DockerContainer(built_image)
        .with_env("IMG_CLASSIFIER_AUTH_DISABLED", "true")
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
        yield base_url
    finally:
        container.stop()


@pytest.fixture(scope="session")
def client(api_server: str) -> Generator[httpx.Client]:
    """An HTTP client of the running container."""
    with httpx.Client(base_url=api_server, timeout=30) as session:
        yield session


@pytest.fixture(scope="module")
def test_jpeg() -> bytes:
    """A real 64×64 JPEG image accepted by OpenCV."""
    return _make_test_jpeg()
