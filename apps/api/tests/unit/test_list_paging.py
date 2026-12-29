"""The models and datasets lists page by name with a cursor, like history and training jobs."""

from collections.abc import Iterator
from os import stat_result
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from img_classifier_api.app import app
from img_classifier_api.dataset_inventory import ListDatasetsResponse, dataset_page
from img_classifier_api.schemas import ModelInfo

pytestmark = pytest.mark.unit

_NAMES = ["delta", "alpha", "echo", "charlie", "bravo"]
_LISTS = [
    pytest.param("/api/v1/models", "models", id="models"),
    pytest.param("/api/v1/datasets", "datasets", id="datasets"),
]


@pytest.fixture(autouse=True)
def _five_models_and_datasets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Five models loaded and five dataset directories, named out of order."""
    manager = app.state.model_manager
    original = dict(manager.model_info)
    manager.model_info.clear()
    for name in _NAMES:
        manager.model_info[name] = ModelInfo(
            name=name, path=f"/m/{name}", num_classes=2, class_names=["a", "b"], input_shape=[1]
        )
    monkeypatch.setenv("IMG_CLASSIFIER_WORKING_DIR", str(tmp_path))
    for name in _NAMES:
        (tmp_path / "datasets" / name).mkdir(parents=True)
    try:
        yield
    finally:
        manager.model_info.clear()
        manager.model_info.update(original)


def _names(body: dict[str, Any], key: str) -> list[str]:
    return [item["name"] for item in body[key]]


@pytest.mark.parametrize(("path", "key"), _LISTS)
def test_without_parameters_everything_is_listed_by_name_with_no_cursor(
    path: str, key: str
) -> None:
    body = TestClient(app).get(path).json()
    assert _names(body, key) == sorted(_NAMES)
    assert body["total"] == 5
    assert body["next_cursor"] is None


@pytest.mark.parametrize(("path", "key"), _LISTS)
def test_following_next_cursor_visits_every_item_once(path: str, key: str) -> None:
    """Require each endpoint to advance one page and stop at the fixture boundary."""
    client = TestClient(app)
    expected = sorted(_NAMES)
    limit = 2
    seen: list[str] = []
    cursor: str | None = None
    pages = 0
    for offset in range(0, len(expected), limit):
        params = {"limit": limit, **({"cursor": cursor} if cursor else {})}
        body = client.get(path, params=params).json()
        names = _names(body, key)
        assert names == expected[offset : offset + limit]
        seen += names
        assert body["total"] == 5
        pages += 1
        cursor = body["next_cursor"]
        assert (cursor is not None) == (offset + limit < len(expected))
    assert seen == expected
    assert pages == 3


@pytest.mark.parametrize(("path", "key"), _LISTS)
def test_skip_still_works_for_old_clients(path: str, key: str) -> None:
    body = TestClient(app).get(path, params={"skip": 3, "limit": 10}).json()
    assert _names(body, key) == ["delta", "echo"]


@pytest.mark.parametrize("path", [p.values[0] for p in _LISTS])
@pytest.mark.parametrize(
    ("params", "detail"),
    [
        pytest.param({"cursor": "not-a-cursor"}, "cursor is not valid", id="garbage-cursor"),
        pytest.param({"cursor": "zz"}, "cursor is not valid", id="not-hex"),
    ],
)
def test_a_bad_cursor_is_a_400_problem(path: str, params: dict[str, str], detail: str) -> None:
    response = TestClient(app).get(path, params=params)
    assert response.status_code == 400
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["detail"] == detail


@pytest.mark.parametrize(("path", "key"), _LISTS)
def test_a_cursor_with_skip_is_a_400(path: str, key: str) -> None:
    client = TestClient(app)
    cursor = client.get(path, params={"limit": 2}).json()["next_cursor"]
    response = client.get(path, params={"cursor": cursor, "skip": 1})
    assert response.status_code == 400
    assert response.json()["detail"] == "cursor cannot be combined with skip"


@pytest.mark.parametrize("path", [p.values[0] for p in _LISTS])
@pytest.mark.parametrize(
    "params",
    [
        pytest.param({"limit": 0}, id="limit-zero"),
        pytest.param({"limit": 1001}, id="limit-too-big"),
        pytest.param({"skip": -1}, id="negative-skip"),
    ],
)
def test_out_of_range_parameters_are_a_422(path: str, params: dict[str, int]) -> None:
    assert TestClient(app).get(path, params=params).status_code == 422


@pytest.mark.parametrize("path", [p.values[0] for p in _LISTS])
def test_the_largest_allowed_limit_is_accepted(path: str) -> None:
    assert TestClient(app).get(path, params={"limit": 1000}).status_code == 200


def test_the_models_page_keeps_the_current_model() -> None:
    app.state.model_manager.current_model_name = "echo"
    body = TestClient(app).get("/api/v1/models", params={"limit": 1}).json()
    assert body["current_model"] == "echo"


def test_the_datasets_page_keeps_the_directory_and_counts() -> None:
    body = TestClient(app).get("/api/v1/datasets", params={"limit": 1}).json()
    assert body["datasets"][0]["num_items"] == 0
    assert body["datasets_dir"].endswith("datasets")


def test_the_spec_documents_cursor_limit_and_skip_on_both_lists() -> None:
    paths = app.openapi()["paths"]
    for path in ("/api/v1/models", "/api/v1/datasets"):
        names = {p["name"] for p in paths[path]["get"]["parameters"]}
        assert names == {"limit", "skip", "cursor"}
        assert "400" in paths[path]["get"]["responses"]


@pytest.mark.parametrize(
    ("query", "status", "expected"),
    [("limit=2&skip=1", 200, ["bravo", "charlie"]), ("cursor=!", 400, [])],
    ids=["middle-page", "invalid-cursor"],
)
def test_only_selected_dataset_contents_are_read(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, query: str, status: int, expected: list[str]
) -> None:
    """A page must not enumerate unrelated datasets, even on malformed input."""
    root = tmp_path / "datasets"
    (root / "ignored.txt").touch()
    (root / "bravo" / "sample").touch()
    opened: list[str] = []
    original = Path.iterdir

    def record(directory: Path) -> Iterator[Path]:
        """Record only direct dataset scans."""
        if directory.parent == root:
            opened.append(directory.name)
        return original(directory)

    monkeypatch.setattr(Path, "iterdir", record)
    response = TestClient(app).get(f"/api/v1/datasets?{query}")
    assert response.status_code == status
    assert opened == expected
    if expected:
        assert response.json()["total"] == len(_NAMES)
        assert [row["num_items"] for row in response.json()["datasets"]] == [1, 0]


def test_missing_dataset_root_is_empty(tmp_path: Path) -> None:
    """Fresh installations have no dataset directory until their first download."""
    root = tmp_path / "absent"
    assert dataset_page(root, len(_NAMES), None, 0) == ListDatasetsResponse(
        datasets=[], datasets_dir=str(root), total=0, next_cursor=None
    )


@pytest.mark.parametrize("limit", [1, 5], ids=["first-dataset", "full-page"])
def test_dataset_page_reuses_directory_metadata(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, limit: int
) -> None:
    """Avoid explicit per-entry stat calls when directory enumeration supplies types."""
    root = tmp_path / "datasets"
    (root / "ignored.txt").touch()
    queried: list[str] = []
    original = Path.stat

    def record(path: Path, *, follow_symlinks: bool = True) -> stat_result:
        """Track redundant path checks without changing filesystem results."""
        if path.parent == root:
            queried.append(path.name)
        return original(path, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(Path, "stat", record)
    page = dataset_page(root, limit, None, 0)
    assert page.total == len(_NAMES)
    assert [item.path for item in page.datasets] == [
        str(root / name) for name in sorted(_NAMES)[:limit]
    ]
    assert queried == []
