"""Keep upload names out of shared batch progress and diagnostics."""

from unittest.mock import patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from img_classifier_api.app import app
from img_classifier_api.schemas import PredictionResponse

pytestmark = pytest.mark.unit

_FILENAME = "private-subject-123.png"


@pytest.mark.parametrize(
    ("failure", "collection"),
    [
        pytest.param(None, "results", id="success-private-progress"),
        pytest.param(HTTPException(400, "Empty image"), "errors", id="refusal-private-log"),
        pytest.param(RuntimeError("Inference error"), "errors", id="failure-private-log"),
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
        assert f"Batch item 1 {outcome}: {failure}" in caplog.messages
        record = next(record for record in caplog.records if record.msg.startswith("Batch item"))
        assert bool(record.exc_info) == (outcome == "failed")
    assert {frame["total"] for frame in frames} == {1}
    assert len({frame["batch_id"] for frame in frames}) == 1
