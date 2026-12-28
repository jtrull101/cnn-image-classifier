"""Verify browser workers keep their loopback ports through the Uvicorn handoff."""

import errno
import inspect
import os
import runpy
import socket
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
import uvicorn

pytestmark = pytest.mark.integration
_FIXTURE = Path(__file__).parents[1] / "e2e" / "conftest.py"


def test_listener_handoff(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Compete for the real port before Uvicorn begins serving and verify cleanup."""
    original = uvicorn.Server.run
    listeners: list[socket.socket] = []
    conflicts: list[int | None] = []

    def observe(server: uvicorn.Server, sockets: list[socket.socket] | None = None) -> None:
        """Observe startup without changing the sockets passed to the server."""
        if sockets:
            listeners.extend(sockets)
            with socket.socket() as competitor:
                try:
                    competitor.bind(sockets[0].getsockname())
                except OSError as error:
                    conflicts.append(error.errno)
        original(server, sockets=sockets)

    monkeypatch.setattr(uvicorn.Server, "run", observe)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    fixture = inspect.unwrap(runpy.run_path(str(_FIXTURE))["live_server_url"])
    with patch.dict(os.environ):
        server = fixture(tmp_path_factory)
        try:
            url = next(server)
            assert conflicts == [errno.EADDRINUSE]
            (listener,) = listeners
            host, port = listener.getsockname()
            assert url == f"http://{host}:{port}"
        finally:
            server.close()
        assert listener.fileno() == -1
