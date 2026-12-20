"""Check how comparisons present partial and complete model failures."""

import pytest
from fixtures.api_responses import MODELS_TWO_LOADED
from fixtures.test_image import create_png_1x1
from playwright.sync_api import Page, expect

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
