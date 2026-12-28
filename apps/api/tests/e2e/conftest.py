"""E2E test configuration: live uvicorn server + Playwright browser fixtures."""

import os
import socket
import sys
import threading
from collections.abc import Generator
from contextlib import closing
from http import HTTPStatus
from http.client import HTTPConnection
from pathlib import Path

import pytest

# Add the e2e package directory to sys.path so tests can import
#   from fixtures.api_responses import ...
# without needing __init__.py files in all ancestor directories.
_E2E_DIR = str(Path(__file__).parent)
if _E2E_DIR not in sys.path:
    sys.path.insert(0, _E2E_DIR)


_LOOPBACK = "127.0.0.1"
_STARTUP_SECONDS = 30
_SHUTDOWN_SECONDS = 10


@pytest.fixture(scope="session")
def live_server_url(tmp_path_factory: pytest.TempPathFactory) -> Generator[str]:
    """Start a real uvicorn server once for the entire e2e test session.

    * Points IMG_CLASSIFIER_MODEL_DIR at a fresh temp dir → "no model loaded" state.
    * Sets IMG_CLASSIFIER_AUTH_DISABLED, so no tokens are needed.
    * IMG_CLASSIFIER_WORKING_DIR is also pointed at the temp dir to avoid
      writing to the real user home directory.
    """
    tmp_root = tmp_path_factory.mktemp("e2e_server")
    model_dir = tmp_root / "models"
    model_dir.mkdir()

    # Must set env vars BEFORE importing img_classifier_api.app because
    # model_manager = ModelManager() runs at module level and calls
    # _default_model_dirs() which reads IMG_CLASSIFIER_MODEL_DIR.
    os.environ["IMG_CLASSIFIER_MODEL_DIR"] = str(model_dir)
    os.environ["IMG_CLASSIFIER_WORKING_DIR"] = str(tmp_root)
    # Alembic otherwise resolves its relative SQLite path from the test launch directory.
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp_root}/dashboard.db"
    os.environ["IMG_CLASSIFIER_AUTH_DISABLED"] = "true"

    import uvicorn

    from img_classifier_api.app import app

    # Queue the health request on the same socket that Uvicorn will accept it from.
    with socket.socket() as listener:
        listener.bind((_LOOPBACK, 0))
        listener.listen()
        host, port = listener.getsockname()
        config = uvicorn.Config(app=app, host=host, port=port, log_level="warning", lifespan="on")
        server = uvicorn.Server(config)
        failure: Exception | SystemExit | None = None

        def serve() -> None:
            """Release queued connections and propagate Uvicorn failures to the fixture."""
            nonlocal failure
            try:
                server.run(sockets=[listener])
            except (OSError, RuntimeError, SystemExit) as error:
                failure = error
            finally:
                listener.close()

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        try:
            with closing(HTTPConnection(host, port, timeout=_STARTUP_SECONDS)) as client:
                client.request("GET", "/health")
                with client.getresponse() as response:
                    assert response.status == HTTPStatus.OK
                    response.read()
            yield f"http://{host}:{port}"
        finally:
            server.should_exit = True
            thread.join(timeout=_SHUTDOWN_SECONDS)
            if thread.is_alive():
                raise TimeoutError("Browser server failed to shut down")
            if failure is not None:
                raise RuntimeError("Browser server failed") from failure


# ---------------------------------------------------------------------------
# Function-scoped page override
# ---------------------------------------------------------------------------


@pytest.fixture()
def page(page, live_server_url: str):
    """Override pytest-playwright's page fixture to set defaults."""
    page.set_default_timeout(15_000)
    return page
