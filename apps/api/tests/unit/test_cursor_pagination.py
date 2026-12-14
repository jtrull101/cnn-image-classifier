"""Lists page by cursor: no item repeats or goes missing, even while items are added."""

from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from img_classifier_api.app import app
from img_classifier_api.crud.predictions import create_prediction
from img_classifier_api.database import get_db
from img_classifier_api.models.prediction import PredictionHistory
from img_classifier_api.pagination import encode_cursor
from img_classifier_api.routers import training as training_module

pytestmark = pytest.mark.unit

_HISTORY = "/api/v1/history"
_JOBS = "/api/v1/training/jobs"
_BASE_TIME = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture
def db() -> Generator[Session]:
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    PredictionHistory.metadata.create_all(engine)
    session = sessionmaker(autocommit=False, autoflush=False, bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture
def client(db: Session) -> Generator[TestClient]:
    def override() -> Generator[Session]:
        yield db

    app.dependency_overrides[get_db] = override
    training_module.training_jobs.clear()
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_db, None)
        training_module.training_jobs.clear()


def _prediction(db: Session, name: str, timestamp: datetime, model: str = "m") -> None:
    create_prediction(
        db,
        {
            "image_name": name,
            "model_name": model,
            "predicted_class": "cat",
            "confidence": 0.9,
            "probabilities": {"cat": 0.9},
            "timestamp": timestamp,
        },
    )


def _job(job_id: str, created_at: datetime) -> None:
    training_module.training_jobs.add(
        job_id,
        training_module.TrainingStatusResponse(
            job_id=job_id,
            status=training_module.JobStatus.QUEUED,
            progress=0.0,
            current_epoch=None,
            total_epochs=1,
            current_metrics=None,
            final_results=None,
            error=None,
            created_at=created_at,
            started_at=None,
            completed_at=None,
        ),
    )


def _history_pages(client: TestClient, limit: int, extra: str = "") -> list[list[str]]:
    pages: list[list[str]] = []
    cursor = ""
    while True:
        query = f"?limit={limit}{extra}" + (f"&cursor={cursor}" if cursor else "")
        body = client.get(_HISTORY + query).json()
        pages.append([item["image_name"] for item in body["predictions"]])
        cursor = body["next_cursor"]
        if cursor is None:
            return pages


def test_history_pages_newest_first_and_the_last_page_has_no_cursor(
    client: TestClient, db: Session
) -> None:
    for index in range(5):
        _prediction(db, f"img{index}", _BASE_TIME + timedelta(minutes=index))
    assert _history_pages(client, 2) == [["img4", "img3"], ["img2", "img1"], ["img0"]]


def test_a_list_that_fits_in_one_page_has_no_cursor(client: TestClient, db: Session) -> None:
    _prediction(db, "only", _BASE_TIME)
    body = client.get(f"{_HISTORY}?limit=5").json()
    assert (len(body["predictions"]), body["next_cursor"]) == (1, None)


def test_a_page_that_ends_exactly_at_the_last_item_has_no_cursor(
    client: TestClient, db: Session
) -> None:
    for index in range(4):
        _prediction(db, f"img{index}", _BASE_TIME + timedelta(minutes=index))
    assert _history_pages(client, 2) == [["img3", "img2"], ["img1", "img0"]]


def test_items_with_the_same_timestamp_are_neither_repeated_nor_skipped(
    client: TestClient, db: Session
) -> None:
    for index in range(7):
        _prediction(db, f"img{index}", _BASE_TIME)
    pages = _history_pages(client, 3)
    assert sorted(name for page in pages for name in page) == [f"img{i}" for i in range(7)]
    assert [len(page) for page in pages] == [3, 3, 1]


def test_a_newer_item_added_between_pages_does_not_shift_the_next_page(
    client: TestClient, db: Session
) -> None:
    for index in range(4):
        _prediction(db, f"img{index}", _BASE_TIME + timedelta(minutes=index))
    first = client.get(f"{_HISTORY}?limit=2").json()
    _prediction(db, "newest", _BASE_TIME + timedelta(hours=1))
    second = client.get(f"{_HISTORY}?limit=2&cursor={first['next_cursor']}").json()
    assert [item["image_name"] for item in second["predictions"]] == ["img1", "img0"]


def test_the_cursor_keeps_the_filter_of_the_request(client: TestClient, db: Session) -> None:
    for index in range(4):
        _prediction(db, f"a{index}", _BASE_TIME + timedelta(minutes=index), model="a")
        _prediction(db, f"b{index}", _BASE_TIME + timedelta(minutes=index), model="b")
    pages = _history_pages(client, 2, "&model_name=a")
    assert pages == [["a3", "a2"], ["a1", "a0"]]


def test_the_total_counts_every_match_not_just_the_page(client: TestClient, db: Session) -> None:
    for index in range(5):
        _prediction(db, f"img{index}", _BASE_TIME + timedelta(minutes=index))
    cursor = client.get(f"{_HISTORY}?limit=2").json()["next_cursor"]
    assert client.get(f"{_HISTORY}?limit=2&cursor={cursor}").json()["total"] == 5


def test_skip_still_works_without_a_cursor(client: TestClient, db: Session) -> None:
    for index in range(3):
        _prediction(db, f"img{index}", _BASE_TIME + timedelta(minutes=index))
    names = [i["image_name"] for i in client.get(f"{_HISTORY}?skip=1").json()["predictions"]]
    assert names == ["img1", "img0"]


@pytest.mark.parametrize("url", [_HISTORY, _JOBS])
def test_a_cursor_together_with_skip_is_refused(client: TestClient, url: str) -> None:
    response = client.get(f"{url}?skip=1&cursor={encode_cursor('a', 'b')}")
    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/problem+json")
    assert "skip" in response.json()["detail"]


@pytest.mark.parametrize("url", [_HISTORY, _JOBS])
@pytest.mark.parametrize(
    "cursor",
    [
        pytest.param("garbage", id="not-a-cursor"),
        pytest.param(encode_cursor("only-one-part"), id="wrong-part-count"),
    ],
)
def test_a_cursor_the_api_did_not_make_is_refused(
    client: TestClient, url: str, cursor: str
) -> None:
    response = client.get(f"{url}?cursor={cursor}")
    assert response.status_code == 400
    assert response.json()["detail"] == "cursor is not valid"


@pytest.mark.parametrize(
    "cursor",
    [
        pytest.param(encode_cursor("not-a-date", "3"), id="history-bad-timestamp"),
        pytest.param(encode_cursor("2026-01-01T00:00:00", "x"), id="history-bad-id"),
    ],
)
def test_a_history_cursor_with_unusable_parts_is_refused(client: TestClient, cursor: str) -> None:
    assert client.get(f"{_HISTORY}?cursor={cursor}").status_code == 400


def test_a_jobs_cursor_with_an_unusable_timestamp_is_refused(client: TestClient) -> None:
    assert client.get(f"{_JOBS}?cursor={encode_cursor('not-a-date', 'j')}").status_code == 400


def _job_pages(client: TestClient, limit: int) -> list[list[str]]:
    pages: list[list[str]] = []
    cursor = ""
    while True:
        query = f"?limit={limit}" + (f"&cursor={cursor}" if cursor else "")
        body = client.get(_JOBS + query).json()
        pages.append([job["job_id"] for job in body["jobs"]])
        cursor = body["next_cursor"]
        if cursor is None:
            return pages


def test_training_jobs_page_newest_first(client: TestClient) -> None:
    for index in range(5):
        _job(f"job{index}", _BASE_TIME + timedelta(minutes=index))
    assert _job_pages(client, 2) == [["job4", "job3"], ["job2", "job1"], ["job0"]]


def test_training_jobs_with_the_same_creation_time_are_neither_repeated_nor_skipped(
    client: TestClient,
) -> None:
    for index in range(7):
        _job(f"job{index}", _BASE_TIME)
    pages = _job_pages(client, 3)
    assert sorted(job for page in pages for job in page) == [f"job{i}" for i in range(7)]


def test_a_job_removed_between_pages_does_not_disturb_the_next_page(client: TestClient) -> None:
    for index in range(4):
        _job(f"job{index}", _BASE_TIME + timedelta(minutes=index))
    first = client.get(f"{_JOBS}?limit=2").json()
    training_module.training_jobs.remove("job3")
    second = client.get(f"{_JOBS}?limit=2&cursor={first['next_cursor']}").json()
    assert [job["job_id"] for job in second["jobs"]] == ["job1", "job0"]


def test_the_job_total_counts_every_job(client: TestClient) -> None:
    for index in range(5):
        _job(f"job{index}", _BASE_TIME + timedelta(minutes=index))
    cursor = client.get(f"{_JOBS}?limit=2").json()["next_cursor"]
    assert client.get(f"{_JOBS}?limit=2&cursor={cursor}").json()["total"] == 5
