"""Check how comparisons present partial and complete model failures."""

import pytest
from fixtures.api_responses import MODELS_TWO_LOADED
from fixtures.test_image import create_png_1x1
from playwright.sync_api import Page, Route, expect

pytestmark = pytest.mark.e2e


@pytest.mark.parametrize(
    ("scores", "winner"),
    [
        pytest.param((None, None), None, id="all-failed-no-winner"),
        pytest.param((None, 0.0), 1, id="failed-and-zero-valid-zero-wins"),
        pytest.param((0.8, 0.2), 0, id="higher-score-wins"),
    ],
)
def test_comparison_winner(
    page: Page,
    live_server_url: str,
    scores: tuple[float | None, float | None],
    winner: int | None,
) -> None:
    """Only successful predictions can win, even when the best score is zero."""
    names = tuple(model["name"] for model in MODELS_TWO_LOADED["models"])
    page.route("**/api/v1/models", lambda route: route.fulfill(json=MODELS_TWO_LOADED))
    # The real server has an empty registry, as if both models were unloaded after selection.
    if winner is not None:
        predictions = {
            name: {
                "model_name": name,
                "class_name": "ERROR" if score is None else "sample",
                "confidence": score if score is not None else 0.0,
                "probabilities": {},
            }
            for name, score in zip(names, scores, strict=True)
        }
        page.route(
            "**/api/v1/predict/compare?*",
            lambda route: route.fulfill(
                json={"image_name": "test.png", "predictions": predictions}
            ),
        )
    page.goto(f"{live_server_url}/compare")
    page.locator('input[type="file"]').set_input_files(
        {"name": "test.png", "mimeType": "image/png", "buffer": create_png_1x1()}
    )
    page.get_by_role("button", name="Compare", exact=True).click()
    expect(page.get_by_role("heading", name=names[0], exact=True)).to_be_visible()
    expect(page.get_by_text("Error", exact=True).filter(visible=True)).to_have_count(
        scores.count(None)
    )
    banner = page.get_by_text("Most confident prediction", exact=True)
    failure = page.get_by_role("alert").filter(has_text="No model could classify this image.")
    if winner is None:
        expect(banner).not_to_be_visible()
        expect(failure).to_be_visible()
        expect(page.get_by_text("-100.0% confidence")).not_to_be_visible()
    else:
        expect(banner).to_be_visible()
        expect(page.get_by_text(f"{names[winner]} → sample")).to_be_visible()
        expect(failure).not_to_be_visible()


@pytest.mark.parametrize(
    "success", [pytest.param(True, id="success"), pytest.param(False, id="503")]
)
def test_pending_comparison_inputs(page: Page, live_server_url: str, success: bool) -> None:
    """Keep a delayed response tied to the file and models submitted with it."""
    pending: list[Route] = []
    page.route("**/api/v1/models", lambda route: route.fulfill(json=MODELS_TWO_LOADED))
    page.route("**/api/v1/predict/compare?*", lambda route: pending.append(route))
    page.goto(f"{live_server_url}/compare")
    upload = page.locator('input[type="file"]')
    upload.set_input_files(
        {"name": "first.png", "mimeType": "image/png", "buffer": create_png_1x1()}
    )
    preview = page.get_by_alt_text("Preview")
    source = preview.get_attribute("src")
    clear = page.get_by_role("button", name="Clear", exact=True)
    compare = page.get_by_role("button", name="Compare", exact=True)
    with page.expect_request("**/api/v1/predict/compare?*"):
        compare.click()
    zone = page.locator(".upload-zone")
    zone.dispatch_event("dragover")
    assert "border-primary" not in zone.evaluate("element => Array.from(element.classList)")
    zone.evaluate(
        """zone => {
            const dataTransfer = new DataTransfer();
            dataTransfer.items.add(new File(["replacement"], "second.png", {type: "image/png"}));
            zone.dispatchEvent(new DragEvent("drop", {dataTransfer, bubbles: true}));
        }"""
    )
    assert preview.get_attribute("src") == source
    expect(page.get_by_role("checkbox")).to_have_count(len(MODELS_TWO_LOADED["models"]))
    controls = (
        upload,
        clear,
        page.get_by_role("button", name="All", exact=True),
        page.get_by_role("button", name="None", exact=True),
        *page.get_by_role("checkbox").all(),
    )
    for control in controls:
        expect(control).to_be_disabled()
    (route,) = pending
    if success:
        route.continue_()
        expect(page.get_by_text("No model could classify this image.")).to_be_visible()
    else:
        route.fulfill(status=503, json={"detail": "Service unavailable"})
        expect(page.get_by_text("Service unavailable", exact=True)).to_be_visible()
    for control in controls:
        expect(control).to_be_enabled()
    expect(compare).to_be_enabled()
    zone.dispatch_event("dragover")
    assert "border-primary" in zone.evaluate("element => Array.from(element.classList)")
    zone.dispatch_event("dragleave")
    clear.click()
    expect(preview).not_to_be_visible()
    expect(compare).to_be_disabled()


@pytest.mark.parametrize("replace", [False, True], ids=["clear", "replace"])
def test_comparison_preview_lifetime(page: Page, live_server_url: str, replace: bool) -> None:
    """Discarded previews must stop resolving and cleared files must be selectable again."""
    page.route("**/api/v1/models", lambda route: route.fulfill(json=MODELS_TWO_LOADED))
    page.goto(f"{live_server_url}/compare")
    upload = page.locator('input[type="file"]')
    preview = page.get_by_alt_text("Preview")
    clear = page.get_by_role("button", name="Clear", exact=True)
    image = create_png_1x1()
    upload.set_input_files({"name": "first.png", "mimeType": "image/png", "buffer": image})
    source = preview.get_attribute("src")
    assert source
    if replace:
        upload.set_input_files({"name": "second.png", "mimeType": "image/png", "buffer": image})
        expect(preview).not_to_have_attribute("src", source)
        expect(page.get_by_text("second.png", exact=True)).to_be_visible()
    else:
        clear.click()
        expect(preview).to_have_count(0)
        expect(upload).to_have_value("")
    assert page.evaluate(
        """async source => {
        const discarded = new Image();
        discarded.src = source;
        return discarded.decode().then(() => false, () => true);
    }""",
        source,
    )
    upload.set_input_files({"name": "first.png", "mimeType": "image/png", "buffer": image})
    expect(page.get_by_text("first.png", exact=True)).to_be_visible()
    preview.evaluate("image => image.decode()")


@pytest.mark.parametrize(
    ("action", "failed"),
    [("checkbox", False), ("None", False), ("All", True)],
    ids=["uncheck-winner", "clear-selection", "select-all-after-outage"],
)
def test_comparison_selection(page: Page, live_server_url: str, action: str, failed: bool) -> None:
    """Changing the model set invalidates old results without losing the upload."""
    models = MODELS_TWO_LOADED["models"]
    names = [model["name"] for model in models]
    page.route("**/api/v1/models", lambda route: route.fulfill(json=MODELS_TWO_LOADED))
    predictions = {
        name: {"class_name": "sample", "confidence": score, "probabilities": {}}
        for name, score in zip(names, (0.9, 0.1), strict=True)
    }
    endpoint = "**/api/v1/predict/compare?*"
    page.route(endpoint, lambda route: route.fulfill(json={"predictions": predictions}))
    if failed:
        page.route(
            endpoint, lambda route: route.fulfill(status=503, json={"detail": "Offline"}), times=1
        )
    page.goto(f"{live_server_url}/compare")
    page.locator('input[type="file"]').set_input_files(
        {"name": "scan.png", "mimeType": "image/png", "buffer": create_png_1x1()}
    )
    checkbox = page.get_by_role("checkbox").first
    if action == "All":
        checkbox.uncheck()
    compare = page.get_by_role("button", name="Compare", exact=True)
    compare.click()
    winner = page.get_by_text(f"{names[0]} → sample", exact=True)
    error = page.get_by_text("Offline", exact=True)
    expect(error if failed else winner).to_be_visible()
    if action == "checkbox":
        checkbox.uncheck()
    else:
        page.get_by_role("button", name=action, exact=True).click()
    expect(error).to_be_hidden()
    expect(winner).to_be_hidden()
    expect(page.get_by_role("heading", name=names[0], exact=True)).to_have_count(0)
    expect(page.get_by_alt_text("Preview")).to_be_visible()
    if action != "All":
        page.get_by_role("button", name="All", exact=True).click()
    expect(winner).to_be_hidden()
    compare.click()
    expect(winner).to_be_visible()
    page.get_by_role("button", name="All", exact=True).click()
    expect(winner).to_be_visible()


@pytest.mark.parametrize(
    ("outage", "page_size"),
    [(False, 1), (True, 1), (False, 100)],
    ids=["two-pages", "page-two-retry", "past-default-limit"],
)
def test_comparison_inventory(
    page: Page, live_server_url: str, outage: bool, page_size: int
) -> None:
    """Select all pages together and restart from the beginning after a failed page."""
    first, last = MODELS_TWO_LOADED["models"]
    models = [dict(first, name=f"model-{i}") for i in range(page_size)]
    requests: list[str] = []

    def serve(route: Route) -> None:
        """Fail only the first continuation in the outage case."""
        query = route.request.url.partition("?")[2]
        requests.append(query)
        if not query:
            route.fulfill(json={"models": models, "next_cursor": "a+/="})
        elif outage and requests.count(query) == 1:
            route.fulfill(status=503)
        else:
            route.fulfill(json={"models": [last], "next_cursor": None})

    page.route("**/api/v1/models*", serve)
    page.goto(f"{live_server_url}/compare")
    choices = page.get_by_role("checkbox")
    if outage:
        retry = page.get_by_role("button", name="Retry loading models")
        expect(retry).to_be_visible()
        expect(choices).to_have_count(0)
        retry.click()
    expect(choices).to_have_count(page_size + 1)
    expect(choices.last).to_be_checked()
    # The global active-model indicator independently requests the first page.
    assert requests == [""] + ["", "cursor=a%2B%2F%3D"] * (2 if outage else 1)
