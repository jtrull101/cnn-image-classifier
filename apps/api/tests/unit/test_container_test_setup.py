"""Guards how the container-based tests are scheduled."""

import runpy
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_LIVE_API_TESTS = Path(__file__).parents[1] / "integration" / "test_live_api.py"


def test_live_api_tests_share_one_xdist_group() -> None:
    """One group means one worker, so the session-scoped image is built once per run."""
    marks = runpy.run_path(str(_LIVE_API_TESTS))["pytestmark"]

    assert [mark.args for mark in marks if mark.name == "xdist_group"] == [("live_api",)]
