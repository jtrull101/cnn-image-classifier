"""The container fixtures must fail, not skip, when the thing under test is broken.

A skip passes CI, so it is only right for a developer machine without Docker.
"""

import inspect
import runpy
import subprocess
from collections.abc import Callable, Generator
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
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr(subprocess, "run", _fake_docker("build"))

    assert _outcome(_fixture("built_image")()) == "failed"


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
        api_server.__globals__, "_wait_for_health", MagicMock(side_effect=RuntimeError("unhealthy"))
    )

    assert _outcome(api_server("image")) == "failed"
    container.stop.assert_called_once()
