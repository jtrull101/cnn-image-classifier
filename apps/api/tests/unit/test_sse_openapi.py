"""Event-stream responses are rewritten to what OpenAPI 3.1 allows."""

from collections.abc import AsyncIterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.sse import EventSourceResponse

from img_classifier_api.sse_openapi import downgrade_event_streams, install

pytestmark = pytest.mark.unit

_STRING_BODY = {"schema": {"type": "string"}}


def _spec(content: dict[str, Any]) -> dict[str, Any]:
    """A one-route spec whose 200 response has ``content``."""
    return {
        "paths": {"/x": {"get": {"responses": {"200": {"description": "ok", "content": content}}}}}
    }


def _response(spec: dict[str, Any]) -> dict[str, Any]:
    """The 200 response of the one-route spec."""
    return spec["paths"]["/x"]["get"]["responses"]["200"]


def _item(data: dict[str, Any]) -> dict[str, Any]:
    """An SSE ``itemSchema`` whose ``data`` property is ``data``."""
    return {"itemSchema": {"properties": {"data": data}}}


def test_a_typed_stream_names_its_payload_and_loses_item_schema() -> None:
    """The payload model moves from itemSchema into the description."""
    ref = {"contentSchema": {"$ref": "#/components/schemas/Status"}}

    response = _response(downgrade_event_streams(_spec({"text/event-stream": _item(ref)})))

    assert response["content"] == {"text/event-stream": _STRING_BODY}
    assert "`Status`" in response["description"]


@pytest.mark.parametrize(
    "data",
    [
        pytest.param({}, id="no-content-schema"),
        pytest.param({"contentSchema": {"type": "object"}}, id="inline-schema"),
        pytest.param({"contentSchema": {"$ref": "#/elsewhere/Status"}}, id="foreign-ref"),
    ],
)
def test_a_stream_without_a_named_payload_is_still_valid(data: dict[str, Any]) -> None:
    """With no component to name, the description says only that the data is JSON."""
    response = _response(downgrade_event_streams(_spec({"text/event-stream": _item(data)})))

    assert response["content"] == {"text/event-stream": _STRING_BODY}
    assert "is JSON;" in response["description"]


@pytest.mark.parametrize(
    "content",
    [
        pytest.param({"application/json": {"schema": {"type": "object"}}}, id="json"),
        pytest.param({"text/event-stream": {"schema": {"type": "string"}}}, id="already-3-1"),
        pytest.param({}, id="no-body"),
    ],
)
def test_other_responses_are_left_alone(content: dict[str, Any]) -> None:
    """Only itemSchema event streams are rewritten."""
    spec = _spec(content)

    assert downgrade_event_streams(spec) == _spec(content)


def test_a_spec_without_paths_is_unchanged() -> None:
    """Nothing to rewrite is not an error."""
    assert downgrade_event_streams({}) == {}


@pytest.mark.parametrize(
    "item",
    [
        pytest.param({}, id="no-properties"),
        pytest.param({"properties": {}}, id="no-data"),
    ],
)
def test_a_bare_item_schema_is_downgraded(item: dict[str, Any]) -> None:
    """Missing levels of the item schema are not an error."""
    response = _response(
        downgrade_event_streams(_spec({"text/event-stream": {"itemSchema": item}}))
    )

    assert response["content"] == {"text/event-stream": _STRING_BODY}


def test_every_operation_and_response_is_visited() -> None:
    """A response with no body, or no responses at all, does not stop the rewrite of later ones."""
    stream = {"text/event-stream": {"itemSchema": {}}}
    spec = {
        "paths": {
            "/a": {"get": {}},
            "/b": {"get": {"responses": {"204": {}, "200": {"content": stream}}}},
        }
    }

    downgrade_event_streams(spec)

    assert spec["paths"]["/b"]["get"]["responses"]["200"]["content"] == {
        "text/event-stream": _STRING_BODY
    }


def test_install_downgrades_the_app_spec_once() -> None:
    """The installed function returns the rewritten spec and keeps returning the cached one."""
    app = FastAPI(title="t", version="1")

    @app.get("/events", response_class=EventSourceResponse)
    async def events() -> AsyncIterator[dict[str, str]]:
        """A stream."""
        yield {}

    install(app)
    first = app.openapi()

    content = first["paths"]["/events"]["get"]["responses"]["200"]["content"]
    assert content == {"text/event-stream": _STRING_BODY}
    assert app.openapi() is first
