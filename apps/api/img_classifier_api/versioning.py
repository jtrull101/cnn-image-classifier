"""URL versioning: the API lives under ``/api/v1``; ``/api`` stays as a deprecated alias.

Every router is mounted twice by ``mount``. The ``/api/v1`` copy is documented. The ``/api`` copy
is the same code, left out of the spec, and ``DeprecationMiddleware`` marks its responses with
``Deprecation: true`` and a ``Link`` to the successor, as RFC 9745 and RFC 8288 describe. Removing
the alias later is deleting one ``include_router`` call.
"""

from collections.abc import Sequence
from typing import Any

from fastapi import APIRouter, FastAPI
from starlette.types import ASGIApp, Message, Receive, Scope, Send

API_PREFIX = "/api"
VERSION = "v1"
VERSIONED_PREFIX = f"{API_PREFIX}/{VERSION}"
# The deprecated alias is served but not documented.
_ALIAS_OPTIONS: dict[str, Any] = {"include_in_schema": False}
DEPRECATION_HEADER = b"deprecation"
LINK_HEADER = b"link"


def mount(app: FastAPI, router: APIRouter, **options: Any) -> None:
    """Serve ``router`` under the versioned prefix, and under the deprecated one without docs."""
    app.include_router(router, prefix=VERSIONED_PREFIX, **options)
    app.include_router(router, prefix=API_PREFIX, **_ALIAS_OPTIONS, **options)


def is_deprecated_path(path: str) -> bool:
    """True for an /api path that is not under /api/v1."""
    return path.startswith(f"{API_PREFIX}/") and not (
        path == VERSIONED_PREFIX or path.startswith(f"{VERSIONED_PREFIX}/")
    )


def successor(path: str) -> str:
    """The versioned path that replaces a deprecated one."""
    return VERSIONED_PREFIX + path.removeprefix(API_PREFIX)


class DeprecationMiddleware:
    """Marks every response from a deprecated /api path, errors and streams included."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Pass the request on, adding the headers to the response start of a deprecated path."""
        if scope["type"] != "http" or not is_deprecated_path(scope["path"]):
            await self.app(scope, receive, send)
            return
        link = f'<{successor(scope["path"])}>; rel="successor-version"'.encode()
        extra: Sequence[tuple[bytes, bytes]] = (
            (DEPRECATION_HEADER, b"true"),
            (LINK_HEADER, link),
        )

        async def send_marked(message: Message) -> None:
            if message["type"] == "http.response.start":
                message.setdefault("headers", []).extend(extra)
            await send(message)

        await self.app(scope, receive, send_marked)
