"""Exercise history migrations inside the application image with a disposable database."""

from pathlib import Path
from tempfile import TemporaryDirectory

from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from alembic import command
from img_classifier_api.crud.predictions import create_prediction, get_predictions

_PREVIOUS = "c71a6be0aa56"
_ARCHIVE_SIZE = 128
_INSTRUCTION_BUDGET = 500


def _seed(url: str) -> None:
    """Use the same repository as the application to exercise database-assigned times."""
    engine = create_engine(url)
    try:
        with Session(engine) as db:
            for index in range(_ARCHIVE_SIZE):
                create_prediction(
                    db,
                    {
                        "image_name": str(index),
                        "model_name": "migration",
                        "predicted_class": "cat",
                        "confidence": 1.0,
                        "probabilities": {"cat": 1.0},
                    },
                )
    finally:
        engine.dispose()


def _verify(url: str, indexed: bool) -> None:
    """Check row preservation and require indexed reads on the upgraded schema."""
    engine = create_engine(url)
    try:
        with Session(engine) as db:
            if indexed:
                connection = db.connection().connection.driver_connection
                connection.set_progress_handler(lambda: 1, _INSTRUCTION_BUDGET)
                first = get_predictions(db, limit=1)
                connection.set_progress_handler(None, 0)
                assert first[0].image_name == str(_ARCHIVE_SIZE - 1)
            rows = get_predictions(db, limit=_ARCHIVE_SIZE + 1)
            assert [row.image_name for row in rows] == [
                str(i) for i in reversed(range(_ARCHIVE_SIZE))
            ]
    finally:
        engine.dispose()


def verify_migrations() -> None:
    """Upgrade empty and populated databases and round-trip the index migration."""
    with TemporaryDirectory() as directory:
        for initial in ("head", _PREVIOUS):
            url = f"sqlite:///{Path(directory) / initial}.db"
            config = Config("alembic.ini")
            config.set_main_option("sqlalchemy.url", url)
            command.upgrade(config, initial)
            _seed(url)
            command.upgrade(config, "head")
            _verify(url, indexed=True)
            command.downgrade(config, _PREVIOUS)
            _verify(url, indexed=False)
            command.upgrade(config, "head")
            _verify(url, indexed=True)


if __name__ == "__main__":
    verify_migrations()
