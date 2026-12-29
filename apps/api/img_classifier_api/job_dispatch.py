"""Publish queued jobs only once their transport dispatches the work."""

from collections.abc import Callable
from functools import partial

from fastapi import BackgroundTasks
from pydantic import BaseModel

from img_classifier_api.job_store import JobStore


class WorkerTasks(BackgroundTasks):
    """Stage registrations until the RPC worker group accepts the tasks."""

    def __init__(self) -> None:
        """Keep registrations local to one submission."""
        super().__init__()
        self.registrations: list[Callable[[], None]] = []


def stage_job[T: BaseModel](
    tasks: BackgroundTasks, store: JobStore[T], job_id: str, job: T
) -> None:
    """Make a job visible before its worker runs, never before a failed HTTP send."""
    if isinstance(tasks, WorkerTasks):
        tasks.registrations.append(partial(store.add, job_id, job))
        return

    async def publish() -> None:
        """Register on the event loop as the first task after the final HTTP send."""
        store.add(job_id, job)

    tasks.add_task(publish)
