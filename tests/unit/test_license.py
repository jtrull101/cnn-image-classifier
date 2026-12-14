"""The repository ships the MIT license its README badge and package metadata promise."""

import tomllib
from pathlib import Path

import pytest


pytestmark = pytest.mark.unit

_ROOT = Path(__file__).parents[2]
_MANIFESTS = [
    *(_ROOT / "packages").glob("*/pyproject.toml"),
    _ROOT / "apps" / "api" / "pyproject.toml",
]


def test_the_license_file_is_the_mit_license() -> None:
    """A LICENSE file at the root is what makes the code open source."""
    text = (_ROOT / "LICENSE").read_text(encoding="utf-8")

    assert text.startswith("MIT License\n")
    assert "Permission is hereby granted, free of charge" in text
    assert 'THE SOFTWARE IS PROVIDED "AS IS"' in text


@pytest.mark.parametrize("manifest", _MANIFESTS, ids=lambda path: path.parent.name)
def test_every_package_declares_the_same_license(manifest: Path) -> None:
    """Package metadata and the LICENSE file must agree."""
    project = tomllib.loads(manifest.read_text(encoding="utf-8"))["project"]

    assert project["license"] == {"text": "MIT"}


def test_the_readme_says_nvidia_libraries_are_not_covered() -> None:
    """The image's CUDA libraries stay under NVIDIA's terms; the README must not imply otherwise."""
    readme = (_ROOT / "README.md").read_text(encoding="utf-8")

    assert "[LICENSE](LICENSE)" in readme
    assert "NVIDIA" in readme.split("## License", 1)[1]
