"""The container fixtures must fail, not skip, when the thing under test is broken.

A skip passes CI, so it is only right for a developer machine without Docker.
"""

import inspect
import runpy
import subprocess
import threading
from collections.abc import Callable, Generator, Iterator
from pathlib import Path
from unittest.mock import MagicMock

import pytest

pytestmark = [pytest.mark.unit, pytest.mark.smoke]

_CONFTEST = Path(__file__).parents[1] / "integration" / "conftest.py"


def _fixture(name: str) -> Callable[..., Generator]:
    return inspect.unwrap(runpy.run_path(str(_CONFTEST))[name])


def _outcome(generator: Generator) -> str:
    """Start a fixture and name how it ended; catching both keeps a skip from skipping the test."""
    try:
        next(generator)
    except pytest.skip.Exception:
        return "skipped"
    except pytest.fail.Exception:
        return "failed"
    return "ready"


def _fake_docker(failing_command: str) -> Callable[..., subprocess.CompletedProcess]:
    def run(args: list[str], **kwargs: object) -> subprocess.CompletedProcess:
        code = 1 if args[1] == failing_command else 0
        if code and kwargs.get("check"):
            raise subprocess.CalledProcessError(code, args)
        return subprocess.CompletedProcess(args, code, stdout="", stderr="boom")

    return run


@pytest.mark.parametrize(("ci", "expected"), [(None, "skipped"), ("true", "failed")])
def test_missing_docker_only_skips_outside_ci(
    monkeypatch: pytest.MonkeyPatch, ci: str | None, expected: str
) -> None:
    if ci is None:
        monkeypatch.delenv("CI", raising=False)
    else:
        monkeypatch.setenv("CI", ci)
    monkeypatch.setattr(subprocess, "run", _fake_docker("info"))

    assert _outcome(_fixture("built_image")()) == expected


def test_broken_image_build_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    """A standalone pytest run must surface a failed Docker build."""
    monkeypatch.delenv("CLASSIFIER_CHECK_IMAGE", raising=False)
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr(subprocess, "run", _fake_docker("build"))

    assert _outcome(_fixture("built_image")()) == "failed"


def test_check_image_belongs_to_make(monkeypatch: pytest.MonkeyPatch) -> None:
    """A worker must neither rebuild nor remove the image shared with other workers."""
    image = "img-classifier-api:test-fixture"
    monkeypatch.setenv("CLASSIFIER_CHECK_IMAGE", image)
    docker = MagicMock(side_effect=_fake_docker("build"))
    monkeypatch.setattr(subprocess, "run", docker)

    assert tuple(_fixture("built_image")()) == (image,)
    docker.assert_called_once()
    assert docker.call_args.args[0] == ["docker", "info"]


def test_unhealthy_container_fails_and_is_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CI", raising=False)
    container = MagicMock()
    for builder in ("with_env", "with_exposed_ports"):
        getattr(container, builder).return_value = container
    container.get_logs.return_value = (b"startup log", b"")
    monkeypatch.setattr(
        "testcontainers.core.container.DockerContainer", MagicMock(return_value=container)
    )
    api_server = _fixture("api_server")
    monkeypatch.setitem(
        api_server.__globals__,
        "_wait_for_startup",
        MagicMock(side_effect=RuntimeError("unhealthy")),
    )

    assert _outcome(api_server("image")) == "failed"
    container.stop.assert_called_once()


_LIFESPAN_DONE = b"INFO:     Application startup complete.\n"
_STARTED = b"INFO:     Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)\n"
_DEADLINE_SECONDS = 0.05


class _LogStream:
    """Stands in for Docker's log stream: it yields its chunks, then blocks until closed."""

    def __init__(self, chunks: list[bytes], stays_open: bool) -> None:
        self._chunks = chunks
        self._stays_open = stays_open
        self.closed = threading.Event()
        self._response = MagicMock()

    def __iter__(self) -> Iterator[bytes]:
        yield from self._chunks
        if self._stays_open:
            self.closed.wait()

    def close(self) -> None:
        self.closed.set()


def _container_logging(chunks: list[bytes], stays_open: bool) -> tuple[MagicMock, _LogStream]:
    """Return a container whose log stream carries ``chunks``, and that stream."""
    stream = _LogStream(chunks, stays_open)
    container = MagicMock()
    container.get_wrapped_container.return_value.logs.return_value = stream
    return container, stream


@pytest.mark.parametrize(
    "chunks",
    [[b"loading model\n", _STARTED], [_STARTED[:20], _STARTED[20:]]],
    ids=["own-chunk", "split-across-chunks"],
)
def test_startup_is_detected_from_the_log_stream(chunks: list[bytes]) -> None:
    """The wait ends once the server is listening, however Docker chunks the log."""
    container, stream = _container_logging(chunks, stays_open=True)

    runpy.run_path(str(_CONFTEST))["_wait_for_startup"](container)

    assert stream.closed.is_set()


def test_finished_lifespan_alone_is_not_ready() -> None:
    """uvicorn logs the lifespan as done before it opens the socket, so a request then is reset."""
    container, _ = _container_logging([_LIFESPAN_DONE], stays_open=True)

    with pytest.raises(RuntimeError, match="did not finish starting"):
        runpy.run_path(str(_CONFTEST))["_wait_for_startup"](container, _DEADLINE_SECONDS)


def test_the_http_response_behind_the_stream_is_closed() -> None:
    """Docker's stream.close() leaves its response open, which warns of a leaked socket later."""
    container, stream = _container_logging([_STARTED], stays_open=True)

    runpy.run_path(str(_CONFTEST))["_wait_for_startup"](container)

    stream._response.close.assert_called_once()


def test_container_that_exits_before_starting_fails_at_once() -> None:
    """A crash ends the log stream, which is reported without waiting for a deadline."""
    container, _ = _container_logging([b"Traceback ...\n"], stays_open=False)

    with pytest.raises(RuntimeError, match="exited before"):
        runpy.run_path(str(_CONFTEST))["_wait_for_startup"](container)


def test_container_that_never_starts_fails_at_the_deadline() -> None:
    """A deadline timer closes a silent stream, so the wait ends without polling."""
    container, _ = _container_logging([b"loading model\n"], stays_open=True)

    with pytest.raises(RuntimeError, match="did not finish starting"):
        runpy.run_path(str(_CONFTEST))["_wait_for_startup"](container, _DEADLINE_SECONDS)


def test_unhealthy_response_after_startup_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    """A started app that does not answer /health through the mapped port is a failure."""
    conftest = runpy.run_path(str(_CONFTEST))
    monkeypatch.setitem(
        conftest["_assert_healthy"].__globals__,
        "httpx",
        MagicMock(get=MagicMock(return_value=MagicMock(status_code=503))),
    )

    with pytest.raises(RuntimeError, match="503"):
        conftest["_assert_healthy"]("http://127.0.0.1:1")
