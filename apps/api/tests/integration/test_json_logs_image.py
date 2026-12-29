"""The image writes JSON logs, and a request's trace id reaches them."""

import json
import re
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager

import httpx
import pytest
from testcontainers.core.container import DockerContainer

pytestmark = [
    pytest.mark.integration,
    pytest.mark.image,
    pytest.mark.xdist_group("live_api"),
]

_TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"
_HEALTH_TIMEOUT_SECONDS = 10
_PORT = 8000
_PYTHON_PLAIN_LINE = re.compile(r"[A-Z]+:\s{2,}|[A-Z]+\s+\[")


def test_every_log_line_is_json_and_the_request_trace_is_in_its_access_line(
    run_api: Callable[[Mapping[str, str]], AbstractContextManager[DockerContainer]],
    wait_for_log: Callable[[DockerContainer, bytes], None],
) -> None:
    """Startup lines and the access line parse as JSON; the access line has the caller's trace."""
    with run_api({}) as container:
        url = f"http://{container.get_container_host_ip()}:{container.get_exposed_port(_PORT)}"
        # Docker can probe health during the test. Exercise that case on every run.
        probe = httpx.get(f"{url}/health", timeout=_HEALTH_TIMEOUT_SECONDS)
        assert probe.status_code == 200
        response = httpx.get(
            f"{url}/health",
            headers={"traceparent": f"00-{_TRACE_ID}-00f067aa0ba902b7-01"},
            timeout=_HEALTH_TIMEOUT_SECONDS,
        )
        invalid = httpx.get(
            f"{url}/health",
            headers={"traceparent": f"00-{_TRACE_ID}-0000000000000000-01"},
            timeout=_HEALTH_TIMEOUT_SECONDS,
        )
        assert invalid.status_code == 200
        replacement = invalid.headers["x-trace-id"]
        assert replacement not in {_TRACE_ID, probe.headers["x-trace-id"]}
        # Access lines are written after the responses have gone out.
        wait_for_log(container, probe.headers["x-trace-id"].encode() + b'", "method"')
        wait_for_log(container, _TRACE_ID.encode() + b'", "method"')
        wait_for_log(container, replacement.encode() + b'", "method"')
        stdout, stderr = container.get_logs()

    lines = [line for line in (stdout + stderr).decode().splitlines() if line.strip()]
    plain = [line for line in lines if not _is_json(line)]
    access = [
        json.loads(line)
        for line in lines
        if _is_json(line) and json.loads(line).get("logger") == "img_classifier_api.access"
    ]
    assert response.headers["x-trace-id"] == _TRACE_ID
    assert probe.headers["x-trace-id"] != _TRACE_ID
    assert all((a["path"], a["status"]) == ("/health", 200) for a in access)
    traces = [a["trace_id"] for a in access]
    assert traces.count(_TRACE_ID) == 1
    assert traces.count(replacement) == 1
    assert traces.count(probe.headers["x-trace-id"]) == 1
    # TensorFlow's C++ runtime writes a line of its own ("WARNING: All log messages ..."); only
    # Python logging formats (uvicorn's "INFO:     ", alembic's "INFO  [") count as plain text.
    assert not [line for line in plain if _PYTHON_PLAIN_LINE.match(line)]


def _is_json(line: str) -> bool:
    try:
        return isinstance(json.loads(line), dict)
    except json.JSONDecodeError:
        return False
