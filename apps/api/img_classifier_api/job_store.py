"""Typed in-memory store for job records.

Records are frozen pydantic models, so a change is a copy with new values, never an in-place
edit. The store lives in one process and loses its jobs on restart, like the event hub.
"""

from collections.abc import ValuesView

from pydantic import BaseModel, ValidationError


class JobStore[T: BaseModel]:
    """Holds job records by id and replaces them on update."""

    def __init__(self) -> None:
        self._jobs: dict[str, T] = {}

    def __contains__(self, job_id: object) -> bool:
        return job_id in self._jobs

    def __len__(self) -> int:
        return len(self._jobs)

    def add(self, job_id: str, job: T) -> None:
        """Store ``job`` under ``job_id``, replacing any record with that id."""
        self._jobs[job_id] = job

    def get(self, job_id: str) -> T | None:
        """The record for ``job_id``, or None when it is unknown or was removed."""
        return self._jobs.get(job_id)

    def update(self, job_id: str, **changes: object) -> T | None:
        """Replace the record with a validated copy that has ``changes`` applied.

        Returns the new record, or None when the job was removed meanwhile (a running task may
        outlive a cancelled job). An unknown field or a value of the wrong type raises
        ``ValueError`` and leaves the stored record as it was.
        """
        job = self._jobs.get(job_id)
        if job is None:
            return None
        unknown = changes.keys() - type(job).model_fields.keys()
        if unknown:
            raise ValueError(f"unknown job fields: {', '.join(sorted(unknown))}")
        try:
            updated = type(job).model_validate({**dict(job), **changes})
        except ValidationError as error:
            raise ValueError(str(error)) from None
        self._jobs[job_id] = updated
        return updated

    def remove(self, job_id: str) -> None:
        """Forget ``job_id``; an unknown id is ignored."""
        self._jobs.pop(job_id, None)

    def values(self) -> ValuesView[T]:
        """Every stored record."""
        return self._jobs.values()

    def clear(self) -> None:
        """Forget every job."""
        self._jobs.clear()
