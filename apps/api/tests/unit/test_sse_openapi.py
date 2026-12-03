"""Event-stream responses are rewritten to what OpenAPI 3.1 allows."""

from typing import Any

import pytest

from img_classifier_api.sse_openapi import downgrade_event_streams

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
