"""Every internal page a template links to exists."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from img_classifier_api.app import app

pytestmark = pytest.mark.unit

_TEMPLATES = Path(__file__).parents[2] / "img_classifier_api" / "templates"
_PAGE_LINK = re.compile(r'href="(/[^"#?]*)"')


def _links() -> list[str]:
    """The distinct internal page links of all templates."""
    found = {
        link
        for template in _TEMPLATES.rglob("*.html")
        for link in _PAGE_LINK.findall(template.read_text(encoding="utf-8"))
    }
    return sorted(found)


def test_the_templates_have_links_to_check() -> None:
    """The pattern still finds the links, so the test below cannot pass by checking nothing."""
    assert {"/", "/predict", "/train"} <= set(_links())


@pytest.mark.parametrize("path", _links())
def test_a_navbar_link_does_not_lead_to_a_missing_page(
    path: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Following a link from any page never gives 404."""
    monkeypatch.delenv("IMG_CLASSIFIER_API_KEY", raising=False)

    assert TestClient(app).get(path).status_code == 200
