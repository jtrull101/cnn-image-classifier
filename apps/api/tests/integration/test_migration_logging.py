"""Running the database migrations at startup must not silence the application's logging."""

import logging
from collections.abc import Generator
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration


class _Collect(logging.Handler):
    """Keeps the messages of the records it handles."""

    def __init__(self) -> None:
        super().__init__()
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


@pytest.fixture
def migrated_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[None]:
    """Point the app at an empty database file, which init_db() migrates with Alembic."""
    from img_classifier_api.database import reset_db_state

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'migrated.db'}")
    reset_db_state()
    yield
    monkeypatch.undo()
    reset_db_state()


@pytest.mark.usefixtures("migrated_database")
def test_loggers_created_before_the_migration_keep_logging() -> None:
    """Module-level loggers, and uvicorn's, exist before startup runs the migrations."""
    from img_classifier_api.database import init_db

    existing = logging.getLogger("img_classifier_api.created_before_migration")
    collected = _Collect()
    existing.addHandler(collected)
    try:
        init_db()
        existing.warning("after the migration")
    finally:
        existing.removeHandler(collected)

    assert collected.messages == ["after the migration"]


@pytest.mark.usefixtures("migrated_database")
def test_the_migration_keeps_the_json_log_handler_on_the_root_logger() -> None:
    """Alembic's logging file must not replace the JSON handler the app configured."""
    from img_classifier_api.database import init_db
    from img_classifier_api.logging_setup import JsonFormatter, configure_logging

    root = logging.getLogger()
    before = list(root.handlers)
    try:
        configure_logging()
        init_db()
        formatters = [type(handler.formatter) for handler in root.handlers]
        assert formatters.count(JsonFormatter) == 1
        assert root.level == logging.INFO
    finally:
        root.handlers[:] = before
