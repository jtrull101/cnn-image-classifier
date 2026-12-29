"""Verify offline dashboard integrity refresh against the actual template."""

import base64
import hashlib
from pathlib import Path

import pytest
from integrity import refresh


pytestmark = pytest.mark.integration
_ROOT = next(parent for parent in Path(__file__).parents if (parent / "apps/api").is_dir())
_TEMPLATE = _ROOT / "apps/api/img_classifier_api/templates/base.html"
_FILES = ("htmx.min.js", "alpine.min.js", "chart.umd.js")


@pytest.mark.parametrize("script", _FILES)
def test_refresh_updates_only_matching_tag(tmp_path: Path, script: str) -> None:
    """Rebuild exactly one altered digest and leave a second refresh byte-identical."""
    template = tmp_path / "base.html"
    source = _TEMPLATE.read_bytes()
    template.write_bytes(source)
    for name in _FILES:
        original = (_TEMPLATE.parents[1] / "static/ui" / name).read_bytes()
        (tmp_path / name).write_bytes(original)
    asset = tmp_path / script
    old = base64.b64encode(hashlib.sha384(asset.read_bytes()).digest())
    asset.write_bytes(b"updated script")
    new = base64.b64encode(hashlib.sha384(asset.read_bytes()).digest())
    assert old in source
    for _ in range(2):
        refresh(tmp_path, template)
        assert template.read_bytes() == source.replace(old, new)


@pytest.mark.parametrize("copies", [0, 2], ids=["missing", "duplicate"])
def test_invalid_template_is_unchanged(tmp_path: Path, copies: int) -> None:
    """A missing or duplicate script must not leave a partially updated template."""
    template = tmp_path / "base.html"
    source = _TEMPLATE.read_bytes() * copies
    template.write_bytes(source)
    for name in _FILES:
        (tmp_path / name).write_bytes(b"updated script")
    with pytest.raises(ValueError) as error:
        refresh(tmp_path, template)
    assert str(error.value) == f"expected one integrity attribute for htmx.min.js, found {copies}"
    assert template.read_bytes() == source


@pytest.mark.parametrize("missing", _FILES)
def test_missing_asset_preserves_every_digest(tmp_path: Path, missing: str) -> None:
    """A read failure after earlier replacements must leave the original file intact."""
    template = tmp_path / "base.html"
    original = _TEMPLATE.read_bytes()
    template.write_bytes(original)
    for name in _FILES:
        if name != missing:
            (tmp_path / name).write_bytes(b"changed upstream bytes")
    with pytest.raises(FileNotFoundError) as error:
        refresh(tmp_path, template)
    assert error.value.filename == str(tmp_path / missing)
    assert template.read_bytes() == original
