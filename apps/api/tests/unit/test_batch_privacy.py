"""Keep upload names out of shared batch progress and diagnostics."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from img_classifier_api.app import app
from img_classifier_api.schemas import PredictionResponse
from img_classifier_api.websocket_manager import WebSocketManager

pytestmark = pytest.mark.unit

_FILENAME = "private-subject-123.png"


@pytest.mark.parametrize(
    ("failure", "collection"),
    [
        pytest.param(None, "results", id="success-private-progress"),
        pytest.param(HTTPException(400, "Empty image"), "errors", id="refusal-private-log"),
        pytest.param(RuntimeError("Inference error"), "errors", id="failure-private-log"),
        pytest.param(HTTPException(400, _FILENAME), "errors", id="refusal-with-name"),
        pytest.param(RuntimeError(_FILENAME), "errors", id="exception-with-name"),
    ],
)
def test_batch_names_stay_in_the_response(
    failure: Exception | None, collection: str, caplog: pytest.LogCaptureFixture
) -> None:
    """Only the uploader needs a filename to correlate a result with an input."""
    prediction = PredictionResponse(
        class_name="cat", confidence=1.0, probabilities={"cat": 1.0}, model_name="m"
    )
    with (
        patch.object(app.state.ws_manager, "broadcast") as broadcast,
        patch(
            "img_classifier_api.routers.predictions._run_prediction",
            side_effect=failure,
            return_value=(prediction, b"data", None),
        ),
    ):
        response = TestClient(app).post(
            "/api/v1/predict/batch",
            files=[("files", (_FILENAME, b"data", "image/png"))],
            params={"save_to_history": "false"},
        )
    assert response.status_code == 200
    assert response.json()[collection][0]["filename"] == _FILENAME
    assert _FILENAME not in caplog.text
    assert _FILENAME not in repr(broadcast.await_args_list)
    frames = [call.args[0] for call in broadcast.await_args_list]
    assert [frame["completed"] for frame in frames] == ([0, 1, 1] if failure is None else [0, 1])
    if failure is None:
        assert "current_image" not in frames[1]
    else:
        outcome = "refused" if isinstance(failure, HTTPException) else "failed"
        assert [message for message in caplog.messages if message.startswith("Batch item")] == [
            f"Batch item 1 {outcome}"
        ]
        record = next(record for record in caplog.records if record.msg.startswith("Batch item"))
        if outcome == "failed":
            assert record.exc_info is not None
            assert record.exc_info[2] is failure.__traceback__
            assert str(record.exc_info[1]) == response.json()["errors"][0]["error"]
            assert record.exc_info[1] is not failure
        else:
            assert record.exc_info is None
        assert record.levelname == "WARNING"
    assert {frame["total"] for frame in frames} == {1}
    assert len({frame["batch_id"] for frame in frames}) == 1


@pytest.mark.parametrize(
    "departure",
    [pytest.param(i, id=name) for i, name in enumerate(("start", "item", "complete"), start=1)],
)
def test_viewer_departure_preserves_each_batch_result(departure: int) -> None:
    """Disconnecting during any progress frame must not alter inference outcomes."""
    manager = WebSocketManager()
    leaving = MagicMock()
    remaining = MagicMock()

    async def disconnect_on_frame(_message: object) -> None:
        """Model the socket receive loop removing a viewer while a send is suspended."""
        if leaving.send_json.await_count == departure:
            manager.disconnect(leaving)

    leaving.send_json = AsyncMock(side_effect=disconnect_on_frame)
    remaining.send_json = AsyncMock()
    manager.active_connections.update((leaving, remaining))
    prediction = PredictionResponse(
        class_name="cat", confidence=1.0, probabilities={"cat": 1.0}, model_name="m"
    )
    with (
        patch.object(app.state, "ws_manager", manager),
        patch(
            "img_classifier_api.routers.predictions._run_prediction",
            return_value=(prediction, b"data", None),
        ) as run,
    ):
        response = TestClient(app, raise_server_exceptions=False).post(
            "/api/v1/predict/batch",
            files=[("files", (_FILENAME, b"data", "image/png"))],
            params={"save_to_history": "false"},
        )
    assert response.status_code == 200
    data = response.json()
    assert (data["total"], data["successful"], data["failed"]) == (1, 1, 0)
    assert data["errors"] == []
    assert data["results"][0]["filename"] == _FILENAME
    run.assert_awaited_once()
    assert leaving.send_json.await_count == departure
    assert [call.args[0]["completed"] for call in remaining.send_json.await_args_list] == [0, 1, 1]
