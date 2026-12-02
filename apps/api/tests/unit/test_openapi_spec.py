"""The committed OpenAPI spec is the API's contract: generated from the app, never edited by hand."""

from pathlib import Path

import pytest

from img_classifier_api.app import app
from img_classifier_api.openapi_spec import SPEC_PATH, main, render

pytestmark = pytest.mark.unit


def test_the_committed_spec_matches_the_app() -> None:
    """Fails when a route or schema changed without `make openapi`, so clients never drift."""
    assert SPEC_PATH.read_text(encoding="utf-8") == render(app), "run `make openapi`"


def test_rendering_is_stable() -> None:
    """Two renders are byte-identical, so the drift check never fails on ordering alone."""
    assert render(app) == render(app)


@pytest.mark.parametrize(
    ("path", "method"),
    [
        ("/api/predict", "post"),
        ("/api/models", "get"),
        ("/api/training/start", "post"),
        ("/health", "get"),
    ],
)
def test_the_spec_describes_the_api_routes(path: str, method: str) -> None:
    """The routes clients call are in the spec."""
    assert method in app.openapi()["paths"][path]


@pytest.mark.parametrize(
    ("written", "check", "code"),
    [
        ("current", True, 0),
        ("stale", True, 1),
        ("missing", True, 1),
        ("stale", False, 0),
    ],
    ids=[
        "check passes when current",
        "check fails when stale",
        "check fails when missing",
        "write",
    ],
)
def test_main_writes_or_checks_the_spec(
    tmp_path: Path, written: str, check: bool, code: int
) -> None:
    """`main` rewrites the file, or with `--check` exits non-zero when it differs from the app."""
    target = tmp_path / "openapi.json"
    if written == "current":
        target.write_text(render(app), encoding="utf-8")
    elif written == "stale":
        target.write_text("{}\n", encoding="utf-8")
    args = [str(target), "--check"] if check else [str(target)]

    assert main(args) == code
    if not check:
        assert target.read_text(encoding="utf-8") == render(app)
