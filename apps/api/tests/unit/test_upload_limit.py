"""The upload size limit comes from the environment and a bad value stops the server."""

from collections.abc import Mapping

import pytest
from fastapi.testclient import TestClient

from img_classifier_api.app import app
from img_classifier_api.upload_limit import UploadLimitError, max_upload_bytes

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
