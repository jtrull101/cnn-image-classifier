"""Checks for the page and the backing JSON endpoints that have no UI page of their own yet.

History and analytics have no UI page: the navigation does not link to them (see
test_navigation.py), and their JSON endpoints are checked here.
"""

import pytest
from playwright.sync_api import Page

pytestmark = [pytest.mark.e2e, pytest.mark.serial]


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/compare", "/batch"])
def test_built_page_loads(page: Page, live_server_url: str, path: str) -> None:
    """The pages the navigation links to answer 200 with an HTML document."""
    response = page.goto(f"{live_server_url}{path}")
    assert response is not None
    assert response.status == 200
    assert "html" in page.content().lower()


# ---------------------------------------------------------------------------
# API-level checks — these endpoints must exist even without UI pages
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "api_path",
    [
        "/api/v1/history",
        "/api/v1/analytics/summary",
        "/api/v1/analytics/performance",
    ],
)
def test_api_endpoint_returns_200(page: Page, live_server_url: str, api_path: str) -> None:
    """The backing JSON API endpoint returns HTTP 200."""
    response = page.request.get(f"{live_server_url}{api_path}")
    assert response.status == 200, (
        f"Expected 200 from {api_path}, got {response.status}: {response.text()[:200]}"
    )
