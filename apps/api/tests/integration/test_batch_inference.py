"""Check single-image inference against the original Keras prediction path."""

import asyncio
from pathlib import Path

import cv2
import numpy as np
import pytest
import tensorflow as tf
from fastapi import FastAPI

from img_classifier_api.app import ModelManager
from img_classifier_api.routers.predictions import predict_bytes

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("name", [None, "fixture"], ids=["active", "explicit"])
async def test_concurrent_scores_match_predict(tmp_path: Path, name: str | None) -> None:
    """Classify distinct images concurrently and preserve every original per-class score."""
    model = tf.keras.Sequential(
        [
            tf.keras.Input(shape=(16, 16, 3)),
            tf.keras.layers.GlobalAveragePooling2D(),
            tf.keras.layers.Softmax(),
        ]
    )
    path = tmp_path / "fixture.keras"
    model.save(path)
    manager = ModelManager()
    manager.load_model(path)
    application = FastAPI()
    application.state.model_manager = manager
    pixels = np.array([[255, 0, 0], [0, 255, 0], [0, 0, 255]], dtype=np.uint8)
    images = np.broadcast_to(pixels[:, None, None, :], (len(pixels), 16, 16, 3))
    encoded = [cv2.imencode(".png", image)[1].tobytes() for image in images]
    expected = model.predict(images.astype(np.float32) / 255.0, verbose=0)

    results = await asyncio.gather(*(predict_bytes(application, data, name) for data in encoded))
    for index, (result, contents, image) in enumerate(results):
        assert contents == encoded[index]
        np.testing.assert_array_equal(image, images[index])
        assert result.model_name == "fixture"
        assert result.class_name == f"Class_{index}"
        assert result.confidence == pytest.approx(expected[index, index])
        for label, score in enumerate(expected[index]):
            assert result.probabilities[f"Class_{label}"] == pytest.approx(score)
