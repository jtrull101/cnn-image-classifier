"""Check complete model inventories across browser entry points."""

import pytest
from fixtures.api_responses import MODELS_TWO_LOADED
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


@pytest.mark.parametrize("path", ["/", "/predict", "/models-ui"], ids=["home", "predict", "manage"])
def test_active_model_on_second_page(page: Page, live_server_url: str, path: str) -> None:
    """The active model named on page one must be selectable even when listed later."""
    first, active = MODELS_TWO_LOADED["models"]
    page.route(
        "**/api/v1/models",
        lambda route: route.fulfill(
            json={"models": [first], "current_model": active["name"], "next_cursor": "later"}
        ),
    )
    page.route(
        "**/api/v1/models?cursor=later",
        lambda route: route.fulfill(json={"models": [active], "next_cursor": None}),
    )
    page.goto(f"{live_server_url}{path}")
    if path == "/predict":
        expect(page.locator("#prediction-model")).to_have_value(active["name"])
    elif path == "/":
        expect(page.locator(".model-card-active")).to_contain_text(active["name"])
    else:
        expect(page.locator("main").get_by_text(active["name"], exact=True).first).to_be_visible()
        expect(page.locator(".model-card-active h3")).to_have_text(active["name"])
