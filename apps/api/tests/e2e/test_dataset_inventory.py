"""Exercise complete dataset inventory reads and recovery in the browser."""

import pytest
from playwright.sync_api import Page, Route, expect

pytestmark = pytest.mark.e2e


@pytest.mark.parametrize("size", [1, 100], ids=["short-page", "default-limit"])
def test_dataset_inventory(page: Page, live_server_url: str, size: int) -> None:
    """Keep the last complete list and item total during a failed continuation."""
    requests: list[str] = []
    continuation = "cursor=a%2B%2F%3D"

    def serve(route: Route) -> None:
        """Change both pages on refresh and fail only the second continuation."""
        query = route.request.url.partition("?")[2]
        requests.append(query)
        revision = requests.count("")
        start = size if query else 0
        if query and revision == 2:
            route.fulfill(status=503)
            return
        rows = [
            {"name": f"set-{revision}-{i}", "path": f"/data/{i}", "num_items": revision}
            for i in range(start, size + 1 if query else size)
        ]
        route.fulfill(
            json={
                "datasets": rows,
                "datasets_dir": "/data",
                "total": size + 1,
                "next_cursor": None if query else "a+/=",
            }
        )

    page.route("**/api/v1/datasets*", serve)
    page.goto(f"{live_server_url}/datasets-ui")
    refresh = page.get_by_role("button", name="Refresh", exact=True)
    rows = page.get_by_role("button", name="Delete dataset")
    total = page.locator('[x-text="totalItems"]')
    expect(rows).to_have_count(size + 1)
    expect(total).to_have_text(str(size + 1))
    refresh.click()
    expect(page.get_by_text("Failed to load datasets:", exact=False)).to_be_visible()
    expect(rows.last).to_have_accessible_name(f"Delete dataset set-1-{size}")
    expect(total).to_have_text(str(size + 1))
    refresh.click()
    expect(rows.last).to_have_accessible_name(f"Delete dataset set-3-{size}")
    expect(total).to_have_text(str(3 * (size + 1)))
    expect(page.get_by_text("Failed to load datasets:", exact=False)).to_be_hidden()
    assert requests == ["", continuation] * 3
