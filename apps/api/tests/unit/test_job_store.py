"""Unit tests for the typed in-memory job store."""

import pytest
from pydantic import BaseModel, ConfigDict

from img_classifier_api.job_store import JobStore

pytestmark = pytest.mark.unit


class Job(BaseModel):
    """A minimal frozen job record."""

    model_config = ConfigDict(frozen=True)

    job_id: str
    status: str = "queued"
    rank: int = 0


def _job(job_id: str = "a", **fields: object) -> Job:
    return Job.model_validate({"job_id": job_id, **fields})


def test_add_then_get_returns_the_same_record() -> None:
    store: JobStore[Job] = JobStore()
    job = _job()
    store.add("a", job)
    assert store.get("a") is job


def test_get_of_unknown_id_is_none() -> None:
    assert JobStore[Job]().get("missing") is None


def test_contains_follows_add_and_remove() -> None:
    store: JobStore[Job] = JobStore()
    store.add("a", _job())
    assert "a" in store
    store.remove("a")
    assert "a" not in store


def test_remove_of_unknown_id_is_a_no_op() -> None:
    store: JobStore[Job] = JobStore()
    store.remove("missing")
    assert len(store) == 0


def test_update_replaces_the_record_and_leaves_the_old_one_unchanged() -> None:
    store: JobStore[Job] = JobStore()
    original = _job()
    store.add("a", original)
    updated = store.update("a", status="running", rank=3)
    assert updated == _job(status="running", rank=3)
    assert store.get("a") == updated
    assert original.status == "queued"


def test_update_of_removed_job_returns_none_and_adds_nothing() -> None:
    store: JobStore[Job] = JobStore()
    assert store.update("gone", status="running") is None
    assert "gone" not in store


def test_update_rejects_a_field_the_record_does_not_have() -> None:
    store: JobStore[Job] = JobStore()
    store.add("a", _job())
    with pytest.raises(ValueError, match="nope"):
        store.update("a", nope=1)
    assert store.get("a") == _job()


def test_update_rejects_a_value_of_the_wrong_type() -> None:
    store: JobStore[Job] = JobStore()
    store.add("a", _job())
    with pytest.raises(ValueError, match="rank"):
        store.update("a", rank="high")
    assert store.get("a") == _job()


def test_values_lists_every_record_and_clear_empties_the_store() -> None:
    store: JobStore[Job] = JobStore()
    store.add("a", _job("a"))
    store.add("b", _job("b"))
    assert {job.job_id for job in store.values()} == {"a", "b"}
    assert len(store) == 2
    store.clear()
    assert len(store) == 0
