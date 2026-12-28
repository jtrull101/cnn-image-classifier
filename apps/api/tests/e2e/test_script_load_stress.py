"""Exercise the prediction page with fresh browser caches and connections."""

import pytest
from fixtures.api_responses import MODELS_EMPTY
from playwright.sync_api import Browser, Page, Request

pytestmark = pytest.mark.e2e
_NAVIGATIONS = 100
_PINNED_SCRIPTS = 3
_BATCH_TIMEOUT_MS = 15_000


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


def test_sustained_dashboard_scripts(page: Page, live_server_url: str) -> None:
    """Read all three pinned assets concurrently on each round without using cached responses."""
    page.goto(f"{live_server_url}/predict")
    sources = page.locator('script[src^="/static/ui/"][integrity]')
    assert sources.count() == _PINNED_SCRIPTS
    durations = sources.evaluate_all(
        """
        async (scripts, [rounds, timeout]) => {
            const samples = [];
            for (let round = 0; round < rounds; round++) {
                const start = performance.now();
                await Promise.all(scripts.map(async ({src, integrity}) => {
                    const response = await fetch(src, {
                        cache: "no-store", integrity, signal: AbortSignal.timeout(timeout)
                    });
                    if (response.status !== 200 || !(await response.arrayBuffer()).byteLength) {
                        throw new Error("Dashboard script unavailable");
                    }
                }));
                samples.push(performance.now() - start);
            }
            return samples;
        }
        """,
        (_NAVIGATIONS, _BATCH_TIMEOUT_MS),
    )
    assert len(durations) == _NAVIGATIONS
    assert max(durations) < _BATCH_TIMEOUT_MS
