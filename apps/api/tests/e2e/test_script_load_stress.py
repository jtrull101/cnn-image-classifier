"""Exercise the prediction page with fresh browser caches and connections."""

import pytest
from fixtures.api_responses import MODELS_EMPTY
from playwright.sync_api import Browser, Request

pytestmark = pytest.mark.e2e
_NAVIGATIONS = 100


def test_prediction_script_burst(browser: Browser, live_server_url: str) -> None:
    """Require every script on every cold navigation, reporting browser transport failures."""
    failures: list[str] = []

    def record_failure(request: Request) -> None:
        """Keep browser errors for scripts that may never reach the server."""
        if request.resource_type == "script":
            failures.append(f"{request.url}: {request.failure}")

    for index in range(_NAVIGATIONS):
        with browser.new_context() as context:
            page = context.new_page()
            page.on("requestfailed", record_failure)
            page.route("**/api/v1/models", lambda route: route.fulfill(json=MODELS_EMPTY))
            page.goto(f"{live_server_url}/predict")
            assert not failures, (index, failures)
            assert page.evaluate("() => Boolean(window.Alpine && window.htmx && window.Chart)")
