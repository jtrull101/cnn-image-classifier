"""Unit tests for the history router."""

import asyncio
import json
import sqlite3
from collections.abc import Generator
from datetime import UTC
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from img_classifier_api.app import app
from img_classifier_api.crud.history_sync import ImportedPrediction, save_once, stored_hashes
from img_classifier_api.crud.predictions import create_prediction
from img_classifier_api.database import get_db
from img_classifier_api.models.prediction import PredictionHistory
from img_classifier_api.routers._constants import _HTMX_REQUEST_HEADER, _HTMX_REQUEST_VALUE

pytestmark = pytest.mark.unit

_HTMX_HEADERS = {_HTMX_REQUEST_HEADER: _HTMX_REQUEST_VALUE}


def _pred(**kwargs) -> dict:
    base = {
        "image_name": "test.jpg",
        "model_name": "model_a",
        "predicted_class": "cat",
        "confidence": 0.85,
        "probabilities": {"cat": 0.85, "dog": 0.15},
    }
    base.update(kwargs)
    return base


@pytest.fixture
def db() -> Generator[Session]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    PredictionHistory.metadata.create_all(engine)
    _Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = _Session()
    try:
        yield session
    finally:
        session.close()
        PredictionHistory.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def client(db: Session) -> Generator[TestClient]:
    """Use the real routes without starting TensorFlow or shutting down global telemetry."""

    def override() -> Generator[Session]:
        """Supply the isolated prediction database."""
        yield db

    app.dependency_overrides[get_db] = override
    client = TestClient(app)
    try:
        yield client
    finally:
        client.close()
        app.dependency_overrides.pop(get_db, None)


# ---------------------------------------------------------------------------
# GET /api/v1/history — JSON
# ---------------------------------------------------------------------------


class TestGetHistoryJson:
    def test_empty_db_returns_empty_list(self, client: TestClient) -> None:
        data = client.get("/api/v1/history").json()
        assert data["predictions"] == []
        assert data["total"] == 0

    def test_returns_all_predictions(self, client: TestClient, db: Session) -> None:
        create_prediction(db, _pred())
        create_prediction(db, _pred())
        data = client.get("/api/v1/history").json()
        assert len(data["predictions"]) == 2
        assert data["total"] == 2

    def test_pagination_limit(self, client: TestClient, db: Session) -> None:
        for i in range(5):
            create_prediction(db, _pred(image_name=f"img_{i}.jpg"))
        data = client.get("/api/v1/history?limit=3").json()
        assert len(data["predictions"]) == 3

    def test_pagination_skip(self, client: TestClient, db: Session) -> None:
        for i in range(5):
            create_prediction(db, _pred(image_name=f"img_{i}.jpg"))
        data = client.get("/api/v1/history?skip=4&limit=10").json()
        assert len(data["predictions"]) == 1

    def test_filter_by_model_name(self, client: TestClient, db: Session) -> None:
        create_prediction(db, _pred(model_name="m1"))
        create_prediction(db, _pred(model_name="m2"))
        data = client.get("/api/v1/history?model_name=m1").json()
        assert len(data["predictions"]) == 1
        assert data["predictions"][0]["model_name"] == "m1"

    def test_filter_by_user_session(self, client: TestClient, db: Session) -> None:
        create_prediction(db, _pred(user_session="sess1"))
        create_prediction(db, _pred(user_session="sess2"))
        data = client.get("/api/v1/history?user_session=sess1").json()
        assert len(data["predictions"]) == 1

    def test_response_includes_required_fields(self, client: TestClient, db: Session) -> None:
        create_prediction(db, _pred())
        item = client.get("/api/v1/history").json()["predictions"][0]
        for field in (
            "id",
            "timestamp",
            "image_name",
            "model_name",
            "predicted_class",
            "confidence",
        ):
            assert field in item


# ---------------------------------------------------------------------------
# GET /api/v1/history — HTMX
# ---------------------------------------------------------------------------


class TestGetHistoryHtmx:
    def test_empty_db_returns_html(self, client: TestClient) -> None:
        response = client.get("/api/v1/history", headers=_HTMX_HEADERS)
        assert response.status_code == 200
        assert "text/html" in response.headers.get("content-type", "")

    def test_empty_db_shows_no_predictions_message(self, client: TestClient) -> None:
        response = client.get("/api/v1/history", headers=_HTMX_HEADERS)
        assert "No predictions" in response.text

    def test_shows_predicted_class(self, client: TestClient, db: Session) -> None:
        create_prediction(db, _pred(predicted_class="sparrow"))
        assert "sparrow" in client.get("/api/v1/history", headers=_HTMX_HEADERS).text

    def test_shows_image_name(self, client: TestClient, db: Session) -> None:
        create_prediction(db, _pred(image_name="bird.jpg"))
        assert "bird.jpg" in client.get("/api/v1/history", headers=_HTMX_HEADERS).text

    def test_escapes_html_in_image_name(self, client: TestClient, db: Session) -> None:
        """Image filenames with HTML must be escaped in HTMX output (XSS guard)."""
        create_prediction(db, _pred(image_name='<script>alert("xss")</script>.jpg'))
        response = client.get("/api/v1/history", headers=_HTMX_HEADERS)
        assert "<script>" not in response.text
        assert "&lt;script&gt;" in response.text

    def test_escapes_html_in_model_name(self, client: TestClient, db: Session) -> None:
        create_prediction(db, _pred(model_name="<b>evil model</b>"))
        response = client.get("/api/v1/history", headers=_HTMX_HEADERS)
        assert "<b>evil model</b>" not in response.text
        assert "&lt;b&gt;" in response.text

    def test_escapes_html_in_predicted_class(self, client: TestClient, db: Session) -> None:
        create_prediction(db, _pred(predicted_class="<img src=x onerror=alert(1)>"))
        response = client.get("/api/v1/history", headers=_HTMX_HEADERS)
        assert "<img src=x" not in response.text
        assert "&lt;img" in response.text


# ---------------------------------------------------------------------------
# GET /api/v1/history/export
# ---------------------------------------------------------------------------


class TestExportHistory:
    def test_json_export_content_type(self, client: TestClient, db: Session) -> None:
        create_prediction(db, _pred())
        response = client.get("/api/v1/history/export?export_format=json")
        assert response.status_code == 200
        assert "application/json" in response.headers.get("content-type", "")

    def test_csv_export_content_type(self, client: TestClient, db: Session) -> None:
        create_prediction(db, _pred())
        response = client.get("/api/v1/history/export?export_format=csv")
        assert response.status_code == 200
        assert "text/csv" in response.headers.get("content-type", "")

    def test_csv_contains_expected_headers(self, client: TestClient) -> None:
        response = client.get("/api/v1/history/export?export_format=csv")
        assert "image_name" in response.text
        assert "model_name" in response.text
        assert "predicted_class" in response.text

    def test_json_export_has_attachment_disposition(self, client: TestClient) -> None:
        response = client.get("/api/v1/history/export?export_format=json")
        assert "attachment" in response.headers.get("content-disposition", "")

    def test_csv_empty_db_contains_only_headers(self, client: TestClient) -> None:
        response = client.get("/api/v1/history/export?export_format=csv")
        lines = [ln for ln in response.text.strip().splitlines() if ln]
        assert len(lines) == 1  # header row only

    def test_start_date_excludes_old_records(self, client: TestClient, db: Session) -> None:
        """Records before start_date must be excluded from the export."""
        import json as _json
        from datetime import datetime

        from img_classifier_api.models.prediction import PredictionHistory as PH

        old = PH(
            image_name="old.jpg",
            model_name="m",
            predicted_class="cat",
            confidence=0.9,
            probabilities=_json.dumps({"cat": 0.9}),
            timestamp=datetime(2020, 1, 1, 0, 0, 0, tzinfo=UTC),
        )
        db.add(old)
        db.commit()

        response = client.get("/api/v1/history/export?export_format=json&start_date=2025-01-01")
        assert response.status_code == 200
        records = _json.loads(response.text)
        assert records == []

    def test_end_date_excludes_future_records(self, client: TestClient, db: Session) -> None:
        """Records after end_date must be excluded from the export."""
        import json as _json
        from datetime import datetime

        from img_classifier_api.models.prediction import PredictionHistory as PH

        recent = PH(
            image_name="recent.jpg",
            model_name="m",
            predicted_class="dog",
            confidence=0.8,
            probabilities=_json.dumps({"dog": 0.8}),
            timestamp=datetime(2030, 6, 1, 0, 0, 0, tzinfo=UTC),
        )
        db.add(recent)
        db.commit()

        response = client.get("/api/v1/history/export?export_format=json&end_date=2025-01-01")
        assert response.status_code == 200
        records = _json.loads(response.text)
        assert records == []


# ---------------------------------------------------------------------------
# GET /api/v1/history/{prediction_id}
# ---------------------------------------------------------------------------


class TestGetHistoryItem:
    def test_returns_correct_item(self, client: TestClient, db: Session) -> None:
        created = create_prediction(db, _pred())
        response = client.get(f"/api/v1/history/{created.id}")
        assert response.status_code == 200
        assert response.json()["id"] == created.id

    def test_404_for_unknown_id(self, client: TestClient) -> None:
        assert client.get("/api/v1/history/999999").status_code == 404


# ---------------------------------------------------------------------------
# DELETE /api/v1/history/{prediction_id}
# ---------------------------------------------------------------------------


class TestDeleteHistoryItem:
    def test_deletes_existing_item(self, client: TestClient, db: Session) -> None:
        created = create_prediction(db, _pred())
        response = client.delete(f"/api/v1/history/{created.id}")
        assert response.status_code == 200
        assert "message" in response.json()

    def test_item_absent_after_deletion(self, client: TestClient, db: Session) -> None:
        created = create_prediction(db, _pred())
        client.delete(f"/api/v1/history/{created.id}")
        assert client.get(f"/api/v1/history/{created.id}").status_code == 404

    def test_404_for_unknown_id(self, client: TestClient) -> None:
        assert client.delete("/api/v1/history/999999").status_code == 404


# ---------------------------------------------------------------------------
# POST /api/v1/history/sync
# ---------------------------------------------------------------------------


class TestSyncHistory:
    def _sync_payload(self, **kwargs) -> dict:
        base = {
            "image_name": "img.jpg",
            "model_name": "model_a",
            "predicted_class": "cat",
            "confidence": 0.9,
            "probabilities": {"cat": 0.9},
            "image_hash": "unique_hash_001",
        }
        base.update(kwargs)
        return {"predictions": [base]}

    def test_syncs_new_prediction(self, client: TestClient) -> None:
        data = client.post("/api/v1/history/sync", json=self._sync_payload()).json()
        assert data["synced"] == 1
        assert data["skipped"] == 0
        assert data["total_processed"] == 1

    def test_skips_duplicate_hash(self, client: TestClient, db: Session) -> None:
        create_prediction(db, _pred(image_hash="existing_hash"))
        data = client.post(
            "/api/v1/history/sync",
            json=self._sync_payload(image_hash="existing_hash"),
        ).json()
        assert data["synced"] == 0
        assert data["skipped"] == 1

    def test_empty_list_returns_zero_counts(self, client: TestClient) -> None:
        data = client.post("/api/v1/history/sync", json={"predictions": []}).json()
        assert data["synced"] == 0
        assert data["skipped"] == 0
        assert data["total_processed"] == 0

    def test_predictions_without_hash_always_synced(self, client: TestClient) -> None:
        """Predictions with no image_hash bypass dedup and are always inserted."""
        payload = {
            "predictions": [
                {
                    "image_name": "no_hash.jpg",
                    "model_name": "m",
                    "predicted_class": "x",
                    "confidence": 0.5,
                    "probabilities": {},
                }
            ]
        }
        data = client.post("/api/v1/history/sync", json=payload).json()
        assert data["synced"] == 1

    def test_returns_message_field(self, client: TestClient) -> None:
        data = client.post("/api/v1/history/sync", json={"predictions": []}).json()
        assert "message" in data


@pytest.mark.parametrize(
    ("hashes", "saved", "skipped"),
    [
        pytest.param(("a", "b", "a"), 2, 1, id="non-adjacent-repeat"),
        pytest.param(("a",) * 1000, 1, 999, id="thousand-identical-hashes"),
        pytest.param((None, None, "", ""), 4, 0, id="no-deduplication-without-hash"),
    ],
)
def test_sync_reserves_only_present_hashes(
    client: TestClient, db: Session, hashes: tuple[str | None, ...], saved: int, skipped: int
) -> None:
    """Apply duplicate checks within one payload as well as against stored predictions."""
    rows = [
        _pred(image_hash=value, image_name=f"{index}.png") for index, value in enumerate(hashes)
    ]
    data = client.post("/api/v1/history/sync", json={"predictions": rows}).json()
    assert (data["synced"], data["skipped"], data["errors"]) == (saved, skipped, [])
    assert data["total_processed"] == len(rows)
    records = db.query(PredictionHistory).order_by(PredictionHistory.id).all()
    assert [record.image_name for record in records] == [row["image_name"] for row in rows[:saved]]


def test_sync_recovers_after_rejected_row(client: TestClient, db: Session) -> None:
    """A failed insert cannot reserve a hash or invalidate the next insert."""
    rows = [
        _pred(image_hash="one", image_name="first.png"),
        _pred(image_hash="two", image_name="rejected.png", confidence=None),
        _pred(image_hash="two", image_name="corrected.png"),
        _pred(image_hash="two", image_name="repeat.png"),
    ]
    data = client.post("/api/v1/history/sync", json={"predictions": rows}).json()
    assert data["errors"] == [{"prediction": "rejected.png", "error": "Could not be saved"}]
    assert (data["synced"], data["skipped"], data["total_processed"]) == (2, 1, 4)
    records = db.query(PredictionHistory).order_by(PredictionHistory.id).all()
    assert [record.image_name for record in records] == ["first.png", "corrected.png"]


@pytest.mark.parametrize(
    "invalid",
    [
        pytest.param({"image_name": "invalid.png"}, id="missing-model-and-scores"),
        pytest.param(_pred(image_name="invalid.png", image_hash=["x"]), id="non-string-hash"),
        pytest.param(_pred(image_name="invalid.png", image_hash=7), id="numeric-hash"),
        pytest.param(_pred(image_name=None), id="null-filename"),
    ],
)
def test_sync_isolates_invalid_entries(client: TestClient, invalid: dict[str, object]) -> None:
    """Report malformed entries without discarding the following valid item."""
    rows = [invalid, _pred(image_name="valid.png", image_hash="x")]
    response = client.post("/api/v1/history/sync", json={"predictions": rows})
    assert response.status_code == 200
    data = response.json()
    assert data["errors"] == [
        {"prediction": invalid["image_name"] or "unknown", "error": "Could not be saved"}
    ]
    assert (data["synced"], data["skipped"], data["total_processed"]) == (1, 0, 2)


def test_sync_rolls_back_only_the_failed_write(client: TestClient, db: Session) -> None:
    """Fail a real database flush between two good writes without poisoning the session."""

    def reject_second_write(_session: Session, _context: object, _instances: object) -> None:
        """Cause a real NOT NULL violation during flush of the marked insert."""
        for row in db.new:
            if isinstance(row, PredictionHistory) and row.image_name == "rejected.png":
                row.confidence = None

    rows = [
        _pred(image_hash="one", image_name="first.png"),
        _pred(image_hash="two", image_name="rejected.png"),
        _pred(image_hash="two", image_name="corrected.png"),
        _pred(image_hash="two", image_name="duplicate.png"),
    ]
    event.listen(db, "before_flush", reject_second_write)
    try:
        response = client.post("/api/v1/history/sync", json={"predictions": rows})
    finally:
        event.remove(db, "before_flush", reject_second_write)
    data = response.json()
    assert data["errors"] == [{"prediction": "rejected.png", "error": "Could not be saved"}]
    assert (data["synced"], data["skipped"], data["total_processed"]) == (2, 1, 4)
    assert db.is_active
    assert [
        row.image_name for row in db.query(PredictionHistory).order_by(PredictionHistory.id)
    ] == ["first.png", "corrected.png"]


@pytest.mark.parametrize("digest", [None, "", "new"])
def test_import_tracks_only_nonempty_hashes(db: Session, digest: str | None) -> None:
    """Reject neither repeated hashless rows nor a distinct, new hash."""
    known = {"previous"}
    entry = ImportedPrediction.model_validate(_pred(image_hash=digest))
    assert save_once(db, entry, known, has_writes=False)
    assert db.query(PredictionHistory).count() == 1
    assert known == ({"previous", "new"} if digest else {"previous"})


def test_hash_lookup_filters_invalid_and_unrelated_values(db: Session) -> None:
    """Query only nonempty string hashes submitted in the current request."""
    for digest in ("match", "other", "", "7"):
        create_prediction(db, _pred(image_hash=digest))
    rows = [{"image_hash": value} for value in ("match", "", 7, ["invalid"], "absent")]
    assert stored_hashes(db, rows) == {"match"}
    assert stored_hashes(db, []) == set()


@pytest.mark.parametrize(
    ("sent", "utc"),
    [
        pytest.param("2026-05-01T01:30:00+05:00", "2026-04-30T20:30:00Z", id="east-previous-day"),
        pytest.param("2026-05-01T23:30:00-04:00", "2026-05-02T03:30:00Z", id="west-next-day"),
        pytest.param("2026-05-01T12:30:00", "2026-05-01T12:30:00Z", id="naive-as-utc"),
    ],
)
def test_synced_timestamp_keeps_the_instant(client: TestClient, sent: str, utc: str) -> None:
    """Round-tripping through SQLite must not shift the time of a browser prediction."""
    row = _pred(timestamp=sent)
    parsed = ImportedPrediction.model_validate(row)
    assert parsed.timestamp is not None
    assert parsed.timestamp.tzinfo is UTC
    data = client.post("/api/v1/history/sync", json={"predictions": [row]}).json()
    assert data["synced"] == 1
    assert client.get("/api/v1/history").json()["predictions"][0]["timestamp"] == utc
    exported = client.get("/api/v1/history/export", params={"start_date": sent, "end_date": sent})
    assert exported.status_code == 200
    assert [item["image_name"] for item in exported.json()] == [row["image_name"]]


def test_save_once_returns_skipped_before_writing(db: Session) -> None:
    """Known content must be counted as skipped without another database write."""
    entry = ImportedPrediction.model_validate(_pred(image_hash="known"))
    known = {"known"}
    assert save_once(db, entry, known, has_writes=False) is False
    assert known == {"known"}
    assert db.query(PredictionHistory).count() == 0


@pytest.mark.parametrize(
    ("sent", "field"),
    [
        pytest.param("0001-01-01T00:00:00+01:00", "start_date", id="before-year-one"),
        pytest.param("9999-12-31T23:59:59-01:00", "end_date", id="after-year-9999"),
    ],
)
def test_history_rejects_unrepresentable_utc(client: TestClient, sent: str, field: str) -> None:
    """Reject impossible UTC bounds and preserve the next valid import."""
    invalid = _pred(image_name="bad.png", timestamp=sent)
    result = client.post("/api/v1/history/sync", json={"predictions": [invalid, _pred()]})
    assert result.status_code == 200
    assert result.json()["synced"] == 1
    assert result.json()["errors"] == [{"prediction": "bad.png", "error": "Could not be saved"}]
    response = client.get("/api/v1/history/export", params={field: sent})
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")


@pytest.mark.parametrize(
    ("method", "suffix"),
    [
        pytest.param("GET", "", id="page"),
        pytest.param("GET", "/export", id="export"),
        pytest.param("POST", "/sync", id="sync"),
        pytest.param("GET", "/{item}", id="read-one"),
        pytest.param("DELETE", "/{item}", id="delete-one"),
    ],
)
def test_history_queries_leave_event_loop_free(
    client: TestClient, db: Session, method: str, suffix: str
) -> None:
    """A waiting SQL checkout must leave the event loop free to release other sessions."""
    item = create_prediction(db, _pred()).id
    observations: list[bool] = []

    def observe_query(_state: object) -> None:
        """Record whether the SQL operation runs on an active asyncio event loop."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            observations.append(False)
        else:
            observations.append(True)

    event.listen(db, "do_orm_execute", observe_query)
    try:
        path = "/api/v1/history" + suffix.format(item=item)
        body = {"predictions": [_pred(image_hash="new")]} if method == "POST" else None
        response = client.request(method, path, json=body)
    finally:
        event.remove(db, "do_orm_execute", observe_query)
    assert response.status_code == 200
    assert observations
    assert not any(observations)


@pytest.mark.parametrize("count", [1, 101], ids=["single", "over-one-page"])
def test_sync_commits_once(client: TestClient, db: Session, count: int) -> None:
    """One transaction persists every valid record without per-row commit costs."""
    commits: list[int] = []

    def record_commit(session: Session) -> None:
        """Count only outer transaction commits."""
        if not session.in_nested_transaction():
            commits.append(1)

    event.listen(db, "after_commit", record_commit)
    try:
        rows = [_pred(image_name=f"item-{i}.png") for i in range(count)]
        response = client.post("/api/v1/history/sync", json={"predictions": rows})
    finally:
        event.remove(db, "after_commit", record_commit)
    assert response.json()["synced"] == count
    assert commits == [1]
    assert db.query(PredictionHistory).count() == count


def test_sync_failed_commit_rolls_back_batch(client: TestClient, db: Session) -> None:
    """A failed final commit leaves no early rows and a subsequent import succeeds."""
    rows = [_pred(image_name="one.png"), _pred(image_name="two.png")]

    def fail_commit(session: Session) -> None:
        """Reject only the outer commit after successful row flushes."""
        if not session.in_nested_transaction():
            raise SQLAlchemyError("private storage failure")

    event.listen(db, "before_commit", fail_commit)
    try:
        response = client.post("/api/v1/history/sync", json={"predictions": rows})
    finally:
        event.remove(db, "before_commit", fail_commit)
    assert response.status_code == 503
    assert "private storage failure" not in response.text
    assert db.query(PredictionHistory).count() == 0
    retry = client.post("/api/v1/history/sync", json={"predictions": rows})
    assert retry.json()["synced"] == 2


def test_failed_savepoint_does_not_reserve_hash(client: TestClient, db: Session) -> None:
    """An import can correct the same digest after savepoint release fails."""

    def reject_once(session: Session) -> None:
        """Inject one storage error after the first nested flush."""
        if session.in_nested_transaction():
            raise SQLAlchemyError("cannot release savepoint")

    rows = [
        _pred(image_hash="one", image_name="first.png"),
        _pred(image_hash="two", image_name="failed.png"),
        _pred(image_hash="two", image_name="corrected.png"),
    ]
    event.listen(db, "before_commit", reject_once, once=True)
    try:
        response = client.post("/api/v1/history/sync", json={"predictions": rows})
    finally:
        event.remove(db, "before_commit", reject_once)
    result = response.json()
    assert result["errors"] == [{"prediction": "failed.png", "error": "Could not be saved"}]
    assert (result["synced"], result["skipped"]) == (2, 0)
    assert [
        row.image_name for row in db.query(PredictionHistory).order_by(PredictionHistory.id)
    ] == [
        "first.png",
        "corrected.png",
    ]


@pytest.mark.parametrize("prior_count", [1, 2], ids=["one-winner", "existing-repeat-predictions"])
@pytest.mark.parametrize("has_writes", [False, True], ids=["first-row", "later-row"])
def test_sync_rechecks_stale_hashes(db: Session, prior_count: int, has_writes: bool) -> None:
    """Preserve predictions committed between the initial hash read and this batch's write."""
    incoming = _pred(image_hash="shared", image_name="late.png")
    known = stored_hashes(db, [incoming])
    assert not known
    expected = [f"existing-{index}.png" for index in range(prior_count)]
    for name in expected:
        create_prediction(db, _pred(image_hash="shared", image_name=name))
    if has_writes:
        earlier = ImportedPrediction.model_validate(
            _pred(image_hash="first", image_name="first.png")
        )
        assert save_once(db, earlier, known, has_writes=False)
        expected.append("first.png")
    entry = ImportedPrediction.model_validate(incoming)
    assert not save_once(db, entry, known, has_writes=has_writes)
    final = ImportedPrediction.model_validate(_pred(image_hash="last", image_name="last.png"))
    assert save_once(db, final, known, has_writes=has_writes)
    db.commit()
    names = [row.image_name for row in db.query(PredictionHistory).order_by(PredictionHistory.id)]
    assert names == [*expected, "last.png"]


@pytest.mark.parametrize(
    ("field", "invalid", "label"),
    [
        pytest.param("image_hash", "bad\ud800", "test.jpg", id="unpaired-high-hash"),
        pytest.param("image_name", "bad\udfff", "unknown", id="unpaired-low-name"),
        pytest.param("probabilities", {"\ud800": 1.0}, "test.jpg", id="unpaired-class"),
    ],
)
@pytest.mark.parametrize("first", [True, False], ids=["before-valid", "after-valid"])
def test_malformed_unicode_is_isolated(
    client: TestClient, db: Session, field: str, invalid: object, label: str, first: bool
) -> None:
    """A malformed string cannot prevent lookup or poison a receipt after a valid insert."""
    bad = _pred(**{field: invalid})
    good = _pred(image_name="photo-🧠.jpg")
    rows = [bad, good] if first else [good, bad]
    response = client.post(
        "/api/v1/history/sync",
        content=json.dumps({"predictions": rows}),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 200
    receipt = response.json()
    assert (receipt["synced"], receipt["skipped"], receipt["total_processed"]) == (1, 0, 2)
    assert receipt["errors"] == [{"prediction": label, "error": "Could not be saved"}]
    assert db.query(PredictionHistory).one().image_name == good["image_name"]


@pytest.mark.parametrize(
    "count",
    [
        pytest.param(32, id="at-limit"),
        pytest.param(33, id="one-over"),
        pytest.param(97, id="four-groups"),
    ],
)
def test_sync_respects_sqlite_bind_limit(client: TestClient, db: Session, count: int) -> None:
    """Read every existing hash across the bind boundary without losing new or invalid rows."""
    limit = 32
    connection = db.connection().connection.driver_connection
    original = connection.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, limit)
    rows = [_pred(image_hash=f"hash-{i}", image_name=f"item-{i}.jpg") for i in range(count)]
    try:
        first = client.post("/api/v1/history/sync", json={"predictions": rows})
        assert first.status_code == 200
        assert first.json()["synced"] == count
        assert stored_hashes(db, rows) == {row["image_hash"] for row in rows}
        mixed = [*rows, rows[0], _pred(image_hash="new"), {"image_name": "invalid"}]
        replay = client.post("/api/v1/history/sync", json={"predictions": mixed})
        assert replay.status_code == 200
        receipt = replay.json()
        assert receipt["synced"] == 1
        assert receipt["skipped"] == count + 1
        assert len(receipt["errors"]) == 1
        assert db.query(PredictionHistory).count() == count + 1
    finally:
        connection.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, original)


def test_sync_disconnected_driver_is_storage_failure(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A detached pooled connection must yield the same 503 as a failed query."""
    detached = Mock()
    detached.connection.driver_connection = None
    monkeypatch.setattr(db, "connection", Mock(return_value=detached))
    response = client.post("/api/v1/history/sync", json={"predictions": [_pred(image_hash="one")]})
    assert response.status_code == 503
    assert response.json()["detail"] == "History storage unavailable"


def test_sync_no_sqlite_parameters_is_storage_failure(client: TestClient, db: Session) -> None:
    """A connection refusing all binds cannot import rows and must not return a partial result."""
    connection = db.connection().connection.driver_connection
    original = connection.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 0)
    try:
        response = client.post(
            "/api/v1/history/sync", json={"predictions": [_pred(image_hash="one")]}
        )
        assert response.status_code == 503
        assert response.json()["detail"] == "History storage unavailable"
    finally:
        connection.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, original)
