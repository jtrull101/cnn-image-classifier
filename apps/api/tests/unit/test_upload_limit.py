"""The upload size limit comes from the environment and a bad value stops the server."""

from collections.abc import Mapping
from io import BytesIO

import pytest
from fastapi import HTTPException, UploadFile
from fastapi.testclient import TestClient

from img_classifier_api.app import app
from img_classifier_api.upload_limit import (
    UploadLimitError,
    max_upload_bytes,
    read_comparison_image,
)

pytestmark = pytest.mark.unit

_VARIABLE = "IMG_CLASSIFIER_MAX_UPLOAD_BYTES"
_DEFAULT = 10 * 1024 * 1024


@pytest.mark.parametrize(
    ("environment", "expected"),
    [
        pytest.param({}, _DEFAULT, id="unset->default"),
        pytest.param({_VARIABLE: "  "}, _DEFAULT, id="blank->default"),
        pytest.param({_VARIABLE: "1"}, 1, id="1->1"),
        pytest.param({_VARIABLE: " 2048 "}, 2048, id="padded->2048"),
    ],
)
def test_the_limit_is_read_from_the_environment(
    environment: Mapping[str, str], expected: int
) -> None:
    """Unset means the default; a positive whole number is used as given."""
    assert max_upload_bytes(environment) == expected


@pytest.mark.parametrize("value", ["0", "-5", "abc", "1.5", "10MB"])
def test_a_value_that_is_not_a_positive_whole_number_is_refused(value: str) -> None:
    """A typo must not silently become the default, and 0 would refuse every upload."""
    with pytest.raises(UploadLimitError) as refused:
        max_upload_bytes({_VARIABLE: value})

    assert str(refused.value) == f"{_VARIABLE} must be a whole number above 0"


def test_the_server_does_not_start_with_a_bad_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    """The mistake shows at startup, not as 413s on the first uploads."""
    monkeypatch.setenv(_VARIABLE, "ten")

    with pytest.raises(UploadLimitError), TestClient(app):
        pass


def test_the_limit_in_force_is_the_one_in_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """A request is judged against the current setting."""
    monkeypatch.setenv(_VARIABLE, "100")
    client = TestClient(app)
    over = client.post("/api/v1/predict", files={"file": ("a.jpg", b"x" * 101, "image/jpeg")})
    within = client.post("/api/v1/predict", files={"file": ("a.jpg", b"x" * 100, "image/jpeg")})

    assert (over.status_code, within.status_code != 413) == (413, True)


@pytest.mark.parametrize(
    ("size", "status"),
    [
        pytest.param(100, 200, id="at-limit-per-model-failure"),
        pytest.param(101, 413, id="one-byte-over"),
        pytest.param(8192, 413, id="beyond-framing-budget"),
    ],
)
def test_comparison_upload_limit(monkeypatch: pytest.MonkeyPatch, size: int, status: int) -> None:
    """Reject oversized uploads before an unavailable model can mask the refusal."""
    monkeypatch.setenv(_VARIABLE, "100")
    response = TestClient(app).post(
        "/api/v1/predict/compare",
        params={"model_names": ["missing", "another"]},
        files={"file": ("private.jpg", bytes(size), "image/jpeg")},
    )
    assert response.status_code == status
    if status == 413:
        assert response.headers["content-type"] == "application/problem+json"
        assert "private.jpg" not in response.text
    else:
        assert response.json()["predictions"]["missing"]["class_name"] == "ERROR"


@pytest.mark.asyncio
async def test_comparison_reads_only_one_extra_byte() -> None:
    """Leave the rest of an oversized upload unread and accept the exact original bytes."""
    limit = 100
    payload = bytes(range(limit))
    assert await read_comparison_image(UploadFile(BytesIO(payload)), limit) == payload
    stream = BytesIO(payload * 2)
    with pytest.raises(HTTPException) as rejected:
        await read_comparison_image(UploadFile(stream), limit)
    assert rejected.value.status_code == 413
    assert stream.tell() == limit + 1
