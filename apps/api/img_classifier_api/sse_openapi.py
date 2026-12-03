"""Keeps the generated spec valid OpenAPI 3.1 for Server-Sent Events routes.

FastAPI describes an event stream with ``itemSchema``, a keyword that only exists in OpenAPI
3.2, while the spec it writes says 3.1; generators such as openapi-generator reject it. This
rewrites each such response as a plain string body whose description names the JSON model in
every ``data:`` line, so clients can still decode the events from the shared component schema.
"""

from collections.abc import Callable
from typing import Any

from fastapi import FastAPI

_EVENT_STREAM = "text/event-stream"
_COMPONENT_PREFIX = "#/components/schemas/"
_REFERENCE_KEY = "$ref"


def _payload_name(item_schema: dict[str, Any]) -> str | None:
    """The component name of the JSON each ``data:`` line holds, if the route declared one."""
    content_schema = item_schema.get("properties", {}).get("data", {}).get("contentSchema", {})
    reference = content_schema.get(_REFERENCE_KEY)
    if reference is None or not reference.startswith(_COMPONENT_PREFIX):
        return None
    return reference.removeprefix(_COMPONENT_PREFIX)


def _describe(payload: str | None) -> str:
    """The response description for an event stream whose events are ``payload``."""
    events = f"a JSON `{payload}`" if payload else "JSON"
    return f"Server-Sent Events. Each `data:` line is {events}; the stream ends after a terminal event."


def downgrade_event_streams(spec: dict[str, Any]) -> dict[str, Any]:
    """Rewrite every ``itemSchema`` event-stream response in ``spec`` to valid 3.1, in place."""
    for operations in spec.get("paths", {}).values():
        for operation in operations.values():
            for response in operation.get("responses", {}).values():
                stream = response.get("content", {}).get(_EVENT_STREAM, {})
                if "itemSchema" not in stream:
                    continue
                response["description"] = _describe(_payload_name(stream["itemSchema"]))
                response["content"][_EVENT_STREAM] = {"schema": {"type": "string"}}
    return spec


def install(app: FastAPI) -> None:
    """Make ``app.openapi()`` return the downgraded spec (still cached by FastAPI)."""
    generate: Callable[[], dict[str, Any]] = app.openapi

    def openapi() -> dict[str, Any]:
        """The app's spec with event streams described in OpenAPI 3.1 terms."""
        if app.openapi_schema is None:
            app.openapi_schema = downgrade_event_streams(generate())
        return app.openapi_schema

    app.openapi = openapi
