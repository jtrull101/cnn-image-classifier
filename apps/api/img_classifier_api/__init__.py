"""FastAPI application for generic image classification."""

import atexit
import os
import shutil
import tempfile
from pathlib import Path

from fastapi import FastAPI


def _load_app() -> FastAPI:
    """Seed a private font cache before TensorFlow imports Keras in the runtime image."""
    seed = Path(__file__).with_name("_font_cache")
    if seed.is_dir() and os.environ.get("MPLCONFIGDIR") == "/tmp/matplotlib":
        cache = tempfile.mkdtemp(prefix="classifier-fonts-", dir="/tmp")
        atexit.register(shutil.rmtree, cache)
        for index in seed.glob("fontlist-v*.json"):
            shutil.copy(index, cache)
        os.environ["MPLCONFIGDIR"] = cache

    from img_classifier_api.app import app

    return app


app = _load_app()
__all__ = ["app"]
__version__ = "0.2.0"
