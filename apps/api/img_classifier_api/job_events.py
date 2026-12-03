"""In-process delivery of job status events to open Server-Sent Events streams.

A stream waits on a queue that the job code publishes to, so clients are woken by the event
itself. Nothing polls. Jobs and subscribers live in one process, as the job stores do, so events
are lost with it on restart.
"""

import asyncio
from collections import defaultdict
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import contextmanager

DEFAULT_QUEUE_LIMIT = 64


class JobEventHub[T]:
    """Fans each published event out to every stream open on the same job."""

    def __init__(self, queue_limit: int = DEFAULT_QUEUE_LIMIT) -> None:
        self._queue_limit = queue_limit
        self._subscribers: dict[str, set[asyncio.Queue[T]]] = defaultdict(set)

    def subscriber_count(self, job_id: str) -> int:
        """Number of streams currently open on ``job_id``."""
        return len(self._subscribers.get(job_id, ()))

    def publish(self, job_id: str, event: T) -> None:
        """Queue ``event`` for every stream on ``job_id``.

        A full queue drops its oldest event so a slow client cannot grow memory, and the newest
        event, which may be the terminal one, is always kept.
        """
        for queue in self._subscribers.get(job_id, ()):
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(event)

    @contextmanager
    def subscribe(self, job_id: str) -> Iterator[asyncio.Queue[T]]:
        """Receive the events of ``job_id`` published while the block runs."""
        queue: asyncio.Queue[T] = asyncio.Queue(maxsize=self._queue_limit)
        self._subscribers[job_id].add(queue)
        try:
            yield queue
        finally:
            self._subscribers[job_id].discard(queue)
            if not self._subscribers[job_id]:
                del self._subscribers[job_id]


async def stream_job_events[T](
    hub: JobEventHub[T],
    job_id: str,
    snapshot: Callable[[], T | None],
    is_terminal: Callable[[T], bool],
) -> AsyncIterator[T]:
    """Yield the job's current state, then each update, ending after a terminal one.

    The stream subscribes before it reads the snapshot and nothing awaits in between, so no
    update can fall in the gap. A job without a snapshot yields nothing.
    """
    with hub.subscribe(job_id) as queue:
        current = snapshot()
        if current is None:
            return
        yield current
        while not is_terminal(current):
            current = await queue.get()
            yield current
