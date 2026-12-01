"""Unit tests for database session management and table initialisation."""

import os
from collections.abc import Generator
from unittest.mock import patch

import pytest
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.orm import Session

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def memory_engine() -> Generator[Engine]:
    """Yield a fresh in-memory SQLite engine and close its connections afterwards."""
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    yield engine
    engine.dispose()


# ---------------------------------------------------------------------------
# init_db
# ---------------------------------------------------------------------------


class TestInitDb:
    """init_db() creates all ORM-mapped tables on the bound engine."""

    def test_creates_prediction_history_table(self, memory_engine: Engine) -> None:
        """After init_db() the prediction_history table must exist."""
        from img_classifier_api.database import init_db, reset_db_state
        from img_classifier_api.models.prediction import PredictionHistory

        reset_db_state()
        with (
            patch("img_classifier_api.database.engine", memory_engine),
            patch.dict(os.environ, {"DATABASE_URL": "sqlite:///:memory:"}),
        ):
            init_db()

        table_names = inspect(memory_engine).get_table_names()
        assert PredictionHistory.__tablename__ in table_names

    def test_init_db_is_idempotent(self, memory_engine: Engine) -> None:
        """Calling init_db() twice must not raise."""
        from img_classifier_api.database import init_db, reset_db_state
        from img_classifier_api.models.prediction import PredictionHistory

        reset_db_state()
        with (
            patch("img_classifier_api.database.engine", memory_engine),
            patch.dict(os.environ, {"DATABASE_URL": "sqlite:///:memory:"}),
        ):
            init_db()
            init_db()  # second call — should not raise

        assert PredictionHistory.__tablename__ in inspect(memory_engine).get_table_names()

    def test_tables_have_expected_columns(self, memory_engine: Engine) -> None:
        """prediction_history table must have the id and model_name columns."""
        from img_classifier_api.database import init_db, reset_db_state
        from img_classifier_api.models.prediction import PredictionHistory

        reset_db_state()
        with (
            patch("img_classifier_api.database.engine", memory_engine),
            patch.dict(os.environ, {"DATABASE_URL": "sqlite:///:memory:"}),
        ):
            init_db()

        cols = {
            c["name"] for c in inspect(memory_engine).get_columns(PredictionHistory.__tablename__)
        }
        assert cols == set(PredictionHistory.__table__.columns.keys())


# ---------------------------------------------------------------------------
# get_db
# ---------------------------------------------------------------------------


class TestGetDb:
    """get_db() yields a SQLAlchemy Session and closes it after use."""

    def test_yields_session_instance(self) -> None:
        """get_db() must yield a SQLAlchemy Session."""
        from img_classifier_api.database import get_db

        gen = get_db()
        session = next(gen)
        try:
            assert isinstance(session, Session)
        finally:
            try:
                next(gen)
            except StopIteration:
                pass

    def test_session_is_closed_after_generator_exhausted(self) -> None:
        """session.close() must be called once the generator is exhausted."""
        from unittest.mock import patch

        from img_classifier_api.database import get_db

        gen = get_db()
        session = next(gen)

        with patch.object(session, "close", wraps=session.close) as mock_close:
            try:
                next(gen)
            except StopIteration:
                pass

            mock_close.assert_called_once()

    def test_session_closed_on_exception(self) -> None:
        """session.close() must be called via the finally block even when a route raises."""
        from unittest.mock import patch

        from img_classifier_api.database import get_db

        gen = get_db()
        session = next(gen)

        with patch.object(session, "close", wraps=session.close) as mock_close:
            # Simulate an error in the route handler by throwing into the generator
            try:
                gen.throw(RuntimeError("simulated route error"))
            except RuntimeError:
                pass

            mock_close.assert_called_once()

    def test_each_call_returns_new_session(self) -> None:
        """Two successive calls to get_db() must return distinct session objects."""
        from img_classifier_api.database import get_db

        gen1 = get_db()
        gen2 = get_db()
        s1 = next(gen1)
        s2 = next(gen2)

        assert s1 is not s2

        for gen in (gen1, gen2):
            try:
                next(gen)
            except StopIteration:
                pass

    def test_session_can_execute_query(self) -> None:
        """A session yielded by get_db() must be able to run a trivial query."""
        from img_classifier_api.database import get_db

        gen = get_db()
        session = next(gen)
        result = session.execute(text("SELECT 1")).scalar()
        assert result == 1

        try:
            next(gen)
        except StopIteration:
            pass
