"""Dataset paths and names given by a client can never leave the datasets directory."""

from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from img_classifier_api.app import app
from img_classifier_api.dataset_paths import datasets_dir as datasets_dir_path
from img_classifier_api.routers.datasets import delete_dataset
from img_classifier_api.routers.training import TrainingJobRequest

pytestmark = pytest.mark.unit

_ROUTES = ["/api/v1/training/dataset-info", "/api/v1/training/start"]


@pytest.fixture
def datasets_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A datasets directory under a temporary working directory, with a sibling outside it."""
    monkeypatch.setenv("IMG_CLASSIFIER_WORKING_DIR", str(tmp_path))
    inside = tmp_path / "datasets"
    (inside / "mine" / "cats").mkdir(parents=True)
    (tmp_path / "private" / "salaries").mkdir(parents=True)
    (inside / "sneaky").symlink_to(tmp_path / "private")
    return inside


def _post(route: str, dataset_path: str) -> int:
    """The status code of ``route`` for ``dataset_path``, without running any training."""
    body = {"dataset_path": dataset_path, "project_name": "p"}
    with patch("img_classifier_api.routers.training.run_training_job"):
        return TestClient(app).post(route, json=body).status_code


@pytest.mark.parametrize("route", _ROUTES)
@pytest.mark.parametrize(
    "outside",
    [
        "/",
        "/etc",
        "{root}",
        "{root}/private",
        "../private",
        "{inside}",
        "{inside}/../private",
        "sneaky",
        "{inside}/sneaky",
    ],
)
def test_paths_outside_the_datasets_directory_are_forbidden(
    datasets_dir: Path, route: str, outside: str
) -> None:
    """Absolute, relative, parent and symlink escapes all answer 403."""
    path = outside.format(root=datasets_dir.parent, inside=datasets_dir)

    assert _post(route, path) == 403


@pytest.mark.parametrize("route", _ROUTES)
@pytest.mark.parametrize("inside", ["{inside}/mine", "mine"])
def test_paths_inside_the_datasets_directory_are_accepted(
    datasets_dir: Path, route: str, inside: str
) -> None:
    """A full path or a plain dataset name inside the directory works."""
    assert _post(route, inside.format(inside=datasets_dir)) == 200


@pytest.mark.parametrize("route", _ROUTES)
def test_a_missing_dataset_inside_the_directory_is_not_found(
    datasets_dir: Path, route: str
) -> None:
    """Confinement does not hide the ordinary 404."""
    assert _post(route, "nothing-here") == 404


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(
            {"url": "https://example.com/a.zip", "name": "../../escape"}, id="name-parent"
        ),
        pytest.param({"url": "https://example.com/a.zip", "name": "/abs"}, id="name-absolute"),
        pytest.param({"url": "https://example.com/a.zip", "name": "."}, id="name-root"),
        pytest.param({"url": "https://example.com/.."}, id="url-filename-parent"),
    ],
)
def test_url_downloads_cannot_name_a_path_outside(datasets_dir: Path, body: dict[str, str]) -> None:
    """A download name or URL filename that would write elsewhere is rejected up front."""
    with patch("img_classifier_api.routers.datasets._run_url_download"):
        response = TestClient(app).post("/api/v1/datasets/download/url", json=body)

    assert response.status_code == 400


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"dataset": "o/d", "name": "../escape"}, id="name-parent"),
        pytest.param({"dataset": "o/.."}, id="slug-parent"),
        pytest.param({"dataset": "o/d/e"}, id="extra-segment"),
        pytest.param({"dataset": "o/d?x=1"}, id="query"),
    ],
)
def test_kaggle_downloads_cannot_name_a_path_outside(
    datasets_dir: Path, body: dict[str, str]
) -> None:
    """Kaggle names and slugs are checked before the secret store is asked for anything."""
    response = TestClient(app).post("/api/v1/datasets/download/kaggle", json=body)

    assert response.status_code == 400


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/a.zip",
        "ftp://example.com/a",
        "file:///etc/x",
        "https://[bad/a",
        "https://u:p@example.com/a",
    ],
)
def test_only_https_downloads_are_accepted(datasets_dir: Path, url: str) -> None:
    """Plaintext and other schemes are refused when the request arrives."""
    with patch("img_classifier_api.routers.datasets._run_url_download"):
        response = TestClient(app).post("/api/v1/datasets/download/url", json={"url": url})

    assert response.status_code == 400


@pytest.mark.parametrize("configured", [None, "", "   "], ids=["unset", "empty", "blank"])
def test_the_default_datasets_directory(
    monkeypatch: pytest.MonkeyPatch, configured: str | None
) -> None:
    """Without a working directory, datasets live under the user's data directory."""
    monkeypatch.delenv("IMG_CLASSIFIER_WORKING_DIR", raising=False)
    if configured is not None:
        monkeypatch.setenv("IMG_CLASSIFIER_WORKING_DIR", configured)

    assert datasets_dir_path() == Path.home() / ".local/share/img_classifier/datasets"


@pytest.mark.parametrize(
    "name", ["alias", "cats", "mine/cats", "./mine", "mine/../mine", ".", "../private", "sneaky"]
)
async def test_delete_requires_a_direct_name(datasets_dir: Path, name: str) -> None:
    """Refuse names that resolve to a different dataset or a class inside it."""
    (datasets_dir / "alias").symlink_to(datasets_dir / "mine")
    (datasets_dir / "cats").symlink_to(datasets_dir / "mine" / "cats")
    with pytest.raises(HTTPException) as refused:
        await delete_dataset(name)
    assert refused.value.status_code == 400
    assert refused.value.detail == "Invalid dataset name"
    assert (datasets_dir / "mine" / "cats").is_dir()
    assert (datasets_dir.parent / "private" / "salaries").is_dir()


async def test_delete_direct_dataset(datasets_dir: Path) -> None:
    """Deletion removes the selected dataset and preserves sibling directories."""
    sibling = datasets_dir / "sibling"
    sibling.mkdir()
    result = await delete_dataset("mine")
    assert result.message == "Dataset 'mine' deleted successfully"
    assert not (datasets_dir / "mine").exists()
    assert sibling.is_dir()


@pytest.mark.parametrize(
    "name",
    [
        pytest.param("../outside", id="traversal-rejected"),
        pytest.param("/tmp/other", id="absolute-rejected"),
        pytest.param("folder/model", id="slash-rejected"),
        pytest.param(r"folder\model", id="backslash-rejected"),
        pytest.param("drive:model", id="colon-rejected"),
        pytest.param("bad\x00name", id="nul-rejected"),
        pytest.param("bad\x1fname", id="unit-separator-rejected"),
        pytest.param("model\n", id="trailing-newline-rejected"),
        pytest.param("", id="empty-rejected"),
    ],
)
def test_training_project_cannot_redirect_saved_model(name: str) -> None:
    """The project forms a filename prefix and must not change the output directory."""
    with pytest.raises(ValidationError, match="Invalid project name") as rejected:
        TrainingJobRequest(dataset_path="mine", project_name=name)
    assert rejected.value.errors()[0]["msg"] == "Value error, Invalid project name"


@pytest.mark.parametrize(
    "name",
    [
        pytest.param(" ", id="first-non-control-preserved"),
        pytest.param("X-ray trial 1.2", id="spaces-and-dots-preserved"),
        pytest.param("試験", id="unicode-preserved"),
    ],
)
def test_training_project_preserves_filename_prefix(name: str) -> None:
    """Preserve accepted project names exactly across request validation."""
    assert TrainingJobRequest(dataset_path="mine", project_name=name).project_name == name
