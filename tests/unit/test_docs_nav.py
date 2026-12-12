"""Every page under docs/ is reachable from the documentation site's navigation."""

from pathlib import Path

import pytest
import yaml


pytestmark = pytest.mark.unit

_ROOT = Path(__file__).parents[2]
_DOCS = _ROOT / "docs"


class _Loader(yaml.SafeLoader):
    """Reads mkdocs.yml, whose Python tags are not needed to find the pages."""


def _python_tag(loader: yaml.SafeLoader, suffix: str, node: yaml.ScalarNode) -> str:
    """Keep a Python-tagged value as text instead of importing what it names."""
    return f"{suffix}:{loader.construct_scalar(node)}"


_Loader.add_multi_constructor("tag:yaml.org,2002:python/", _python_tag)


def _pages(nav: list) -> set[str]:
    """The page paths listed in a navigation tree."""
    found: set[str] = set()
    for item in nav:
        for value in item.values():
            found |= _pages(value) if isinstance(value, list) else {value}
    return found


def test_every_page_is_in_the_navigation() -> None:
    """A page missing from the nav is invisible on the site."""
    config = yaml.load((_ROOT / "mkdocs.yml").read_text("utf-8"), Loader=_Loader)

    listed = _pages(config["nav"])
    existing = {path.relative_to(_DOCS).as_posix() for path in _DOCS.rglob("*.md")}

    assert existing - listed == set()
