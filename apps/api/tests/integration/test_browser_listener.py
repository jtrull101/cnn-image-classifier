"""Verify browser workers keep their loopback ports through the Uvicorn handoff."""

import errno
import inspect
import os
import runpy
import socket
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

import pytest
import uvicorn
from fastapi import FastAPI

pytestmark = pytest.mark.integration
_FIXTURE = Path(__file__).parents[1] / "e2e" / "conftest.py"


@pytest.mark.parametrize("fail_startup", [False, True], ids=["healthy", "lifespan-failure"])
def test_listener_handoff(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch, fail_startup: bool
) -> None:
    """Compete for the real port before Uvicorn begins serving and verify cleanup."""
    original = uvicorn.Server.run
    listeners: list[socket.socket] = []
    conflicts: list[int | None] = []

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        """Inject a failure before Uvicorn accepts a single request."""
        if fail_startup:
            raise RuntimeError("Injected startup fault")
        yield

    def observe(server: uvicorn.Server, sockets: list[socket.socket] | None = None) -> None:
        """Observe startup without changing the sockets passed to the server."""
        if sockets:
            listeners.extend(sockets)
            with socket.socket() as competitor:
                try:
                    competitor.bind(sockets[0].getsockname())
                except OSError as error:
                    conflicts.append(error.errno)
        if fail_startup:
            server.config.app = FastAPI(lifespan=lifespan)
        original(server, sockets=sockets)

    monkeypatch.setattr(uvicorn.Server, "run", observe)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    fixture = inspect.unwrap(runpy.run_path(str(_FIXTURE))["live_server_url"])
    with patch.dict(os.environ):
        server = fixture(tmp_path_factory)
        try:
            if fail_startup:
                with pytest.raises(RuntimeError, match="Browser server failed") as failure:
                    next(server)
                assert isinstance(failure.value.__cause__, SystemExit)
            else:
                url = next(server)
                host, port = listeners[0].getsockname()
                assert url == f"http://{host}:{port}"
            assert conflicts == [errno.EADDRINUSE]
        finally:
            server.close()
        (listener,) = listeners
        assert listener.fileno() == -1
