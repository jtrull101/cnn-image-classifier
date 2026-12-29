"""Job events reach open streams as they happen, with no polling and no lost terminal event."""

import asyncio
from collections.abc import Callable

import pytest

from img_classifier_api.job_events import JobEventHub, stream_job_events

pytestmark = pytest.mark.unit

_QUEUE_LIMIT = 3
_DELIVERY_DEADLINE_SECONDS = 1
_TERMINAL = {"completed", "failed", "cancelled"}


def _is_terminal(status: str) -> bool:
    """Whether a status ends the stream."""
    assert isinstance(status, str)
    return status in _TERMINAL


def _snapshot(value: str | None) -> Callable[[], str | None]:
    """A snapshot function that always reports ``value`` (None means no such job)."""
    return lambda: value


class _Reader:
    """Reads one stream in the background and signals once its first event has arrived."""

    def __init__(self, hub: JobEventHub[str], job_id: str, current: str | None) -> None:
        self.events: list[str] = []
        self.started = asyncio.Event()
        self._stream = stream_job_events(hub, job_id, _snapshot(current), _is_terminal)
        self.task = asyncio.create_task(self._read())

    async def _read(self) -> list[str]:
        """Collect every event until the stream ends."""
        try:
            async with asyncio.timeout(_DELIVERY_DEADLINE_SECONDS):
                async for event in self._stream:
                    assert isinstance(event, str)
                    self.events.append(event)
                    self.started.set()
            return self.events
        finally:
            self.started.set()

    async def subscribed(self) -> None:
        """Wait until the stream has subscribed and sent its first event."""
        await self.started.wait()
        if self.task.done():
            await self.task
        assert self.events


async def _collect(hub: JobEventHub[str], job_id: str, current: str | None) -> list[str]:
    """Everything one stream yields until it ends."""
    return await _Reader(hub, job_id, current).task


async def test_unknown_job_yields_nothing() -> None:
    """A job without a snapshot has nothing to stream."""
    assert await _collect(JobEventHub[str](), "missing", None) == []


async def test_finished_job_yields_its_final_event_and_ends() -> None:
    """A subscriber that arrives late still learns the outcome and is not left waiting."""
    assert await _collect(JobEventHub[str](), "job", "completed") == ["completed"]


async def test_stream_yields_updates_as_they_are_published_until_a_terminal_one() -> None:
    """Each published event wakes the stream; the terminal event ends it."""
    hub = JobEventHub[str]()
    reader = _Reader(hub, "job", "queued")
    await reader.subscribed()

    for status in ("running", "completed", "ignored-after-terminal"):
        hub.publish("job", status)

    assert await reader.task == ["queued", "running", "completed"]


@pytest.mark.parametrize("terminal", sorted(_TERMINAL))
async def test_every_terminal_status_ends_the_stream(terminal: str) -> None:
    """Completed, failed and cancelled all close the stream."""
    hub = JobEventHub[str]()
    reader = _Reader(hub, "job", "running")
    await reader.subscribed()

    hub.publish("job", terminal)

    assert await reader.task == ["running", terminal]


async def test_events_of_other_jobs_are_not_delivered() -> None:
    """A stream only sees its own job."""
    hub = JobEventHub[str]()
    reader = _Reader(hub, "mine", "running")
    await reader.subscribed()

    hub.publish("theirs", "failed")
    hub.publish("mine", "completed")

    assert await reader.task == ["running", "completed"]


async def test_every_subscriber_of_a_job_gets_each_event() -> None:
    """Two open streams on one job both see the whole sequence."""
    hub = JobEventHub[str]()
    readers = [_Reader(hub, "job", "running") for _ in range(2)]
    for reader in readers:
        await reader.subscribed()

    hub.publish("job", "completed")

    assert [await reader.task for reader in readers] == [["running", "completed"]] * 2


async def test_a_closed_stream_unsubscribes() -> None:
    """Cancelling a stream, as a client disconnect does, leaves no subscriber behind."""
    hub = JobEventHub[str]()
    reader = _Reader(hub, "job", "running")
    await reader.subscribed()
    assert hub.subscriber_count("job") == 1

    reader.task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await reader.task

    assert hub.subscriber_count("job") == 0


async def test_a_slow_consumer_loses_old_events_but_never_the_terminal_one() -> None:
    """A bounded queue drops the oldest events, so memory stays flat and the end still arrives."""
    hub = JobEventHub[str](queue_limit=_QUEUE_LIMIT)
    stream = stream_job_events(hub, "job", _snapshot("queued"), _is_terminal)
    async with asyncio.timeout(_DELIVERY_DEADLINE_SECONDS):
        assert await anext(stream) == "queued"  # subscribed, now stops consuming

    for number in range(10):
        hub.publish("job", f"running-{number}")
    hub.publish("job", "completed")

    async with asyncio.timeout(_DELIVERY_DEADLINE_SECONDS):
        received = [event async for event in stream]
    assert received == ["running-8", "running-9", "completed"]
