"""Verify package initialization respects cache overrides and copies only the index."""

from pathlib import Path
from unittest.mock import Mock

import pytest

import img_classifier_api as api

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("present", "target", "seeded"),
    [
        pytest.param(True, "/tmp/matplotlib", True, id="image"),
        pytest.param(False, "/tmp/matplotlib", False, id="source"),
        pytest.param(True, "/custom", False, id="operator"),
        pytest.param(True, None, False, id="unset"),
    ],
)
def test_seed_policy(
    monkeypatch: pytest.MonkeyPatch, present: bool, target: str | None, seeded: bool
) -> None:
    """Never overwrite operator settings or copy directory modes onto private scratch."""
    seed = Mock()
    seed.is_dir.return_value = present
    index = Path("/image/fontlist-v3.11.0.json")
    seed.glob.return_value = [index]
    path = Mock()
    path.return_value.with_name.return_value = seed
    monkeypatch.setattr(api, "Path", path)
    env = {} if target is None else {"MPLCONFIGDIR": target}
    monkeypatch.setattr(api, "os", Mock(environ=env))
    scratch = "/tmp/private"
    temporary = Mock()
    temporary.mkdtemp.return_value = scratch
    monkeypatch.setattr(api, "tempfile", temporary)
    files = Mock()
    monkeypatch.setattr(api, "shutil", files)
    cleanup = Mock()
    monkeypatch.setattr(api, "atexit", cleanup)
    assert api._load_app() is api.app
    path.assert_called_once_with(api.__file__)
    path.return_value.with_name.assert_called_once_with("_font_cache")
    if seeded:
        seed.glob.assert_called_once_with("fontlist-v*.json")
        temporary.mkdtemp.assert_called_once_with(prefix="classifier-fonts-", dir="/tmp")
        cleanup.register.assert_called_once_with(files.rmtree, scratch)
        files.copy.assert_called_once_with(index, scratch)
        assert env["MPLCONFIGDIR"] == scratch
    else:
        temporary.mkdtemp.assert_not_called()
        assert env.get("MPLCONFIGDIR") == target
