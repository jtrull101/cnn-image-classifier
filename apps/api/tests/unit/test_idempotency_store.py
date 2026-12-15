"""The idempotency store remembers one request per key and answers repeats of it."""

import pytest

from img_classifier_api.idempotency import (
    IdempotencyStore,
    KeyReusedError,
    RequestInProgressError,
    Reservation,
    StoredResponse,
)

pytestmark = pytest.mark.unit

_SLOT = ("POST", "/api/v1/training/start", "key-1")
_RESPONSE = StoredResponse(status=200, body=b'{"job_id":"j1"}', media_type="application/json")
_TTL = 100.0


class _Clock:
    """A settable clock, so expiry needs no waiting."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _store(clock: _Clock, capacity: int = 3) -> IdempotencyStore:
    return IdempotencyStore(clock=clock, ttl_seconds=_TTL, capacity=capacity)


def _reserve(
    store: IdempotencyStore, slot: tuple[str, str, str], fingerprint: str = "f1"
) -> Reservation:
    outcome = store.begin(slot, fingerprint)
    assert isinstance(outcome, Reservation)
    return outcome


def test_a_new_key_is_reserved() -> None:
    store = _store(_Clock())
    assert isinstance(store.begin(_SLOT, "f1"), Reservation)


def test_a_finished_request_is_replayed_for_the_same_key_and_request() -> None:
    store = _store(_Clock())
    _reserve(store, _SLOT).complete(_RESPONSE)
    assert store.begin(_SLOT, "f1") == _RESPONSE


def test_the_same_key_with_a_different_request_is_refused() -> None:
    store = _store(_Clock())
    _reserve(store, _SLOT).complete(_RESPONSE)
    with pytest.raises(KeyReusedError):
        store.begin(_SLOT, "other")


def test_the_same_key_with_a_different_request_is_refused_while_running_too() -> None:
    store = _store(_Clock())
    _reserve(store, _SLOT)
    with pytest.raises(KeyReusedError):
        store.begin(_SLOT, "other")


def test_a_repeat_while_the_first_is_running_is_refused() -> None:
    store = _store(_Clock())
    _reserve(store, _SLOT)
    with pytest.raises(RequestInProgressError):
        store.begin(_SLOT, "f1")


def test_a_released_key_can_be_used_again() -> None:
    store = _store(_Clock())
    _reserve(store, _SLOT).release()
    assert isinstance(store.begin(_SLOT, "f1"), Reservation)


def test_releasing_after_completing_keeps_the_stored_response() -> None:
    store = _store(_Clock())
    reservation = _reserve(store, _SLOT)
    reservation.complete(_RESPONSE)
    reservation.release()
    assert store.begin(_SLOT, "f1") == _RESPONSE


def test_a_key_is_scoped_to_its_method_and_path() -> None:
    store = _store(_Clock())
    _reserve(store, _SLOT).complete(_RESPONSE)
    assert isinstance(
        store.begin(("POST", "/api/v1/datasets/download/url", "key-1"), "f1"), Reservation
    )
    assert isinstance(store.begin(("PUT", "/api/v1/training/start", "key-1"), "f1"), Reservation)
    assert isinstance(store.begin(("POST", "/api/v1/training/start", "key-2"), "f1"), Reservation)


def test_a_response_is_forgotten_after_the_time_to_live() -> None:
    clock = _Clock()
    store = _store(clock)
    _reserve(store, _SLOT).complete(_RESPONSE)
    clock.now += _TTL - 1
    assert store.begin(_SLOT, "f1") == _RESPONSE
    clock.now += 1
    assert isinstance(store.begin(_SLOT, "f1"), Reservation)


def test_the_time_to_live_runs_from_completion_not_from_the_first_request() -> None:
    clock = _Clock()
    store = _store(clock)
    reservation = _reserve(store, _SLOT)
    clock.now += _TTL - 1  # a slow request
    reservation.complete(_RESPONSE)
    clock.now += _TTL - 1
    assert store.begin(_SLOT, "f1") == _RESPONSE


def test_a_running_request_that_never_finishes_frees_its_key_after_the_time_to_live() -> None:
    clock = _Clock()
    store = _store(clock)
    _reserve(store, _SLOT)
    clock.now += _TTL
    assert isinstance(store.begin(_SLOT, "f1"), Reservation)


def test_the_oldest_entries_are_evicted_beyond_the_capacity() -> None:
    store = _store(_Clock(), capacity=2)
    for number in range(3):
        _reserve(store, ("POST", "/p", f"k{number}")).complete(_RESPONSE)
    assert len(store) == 2
    assert isinstance(store.begin(("POST", "/p", "k0"), "f1"), Reservation)  # evicted
    assert store.begin(("POST", "/p", "k2"), "f1") == _RESPONSE


def test_a_late_completion_of_an_evicted_key_does_not_resurrect_it() -> None:
    store = _store(_Clock(), capacity=1)
    first = _reserve(store, ("POST", "/p", "k0"))
    _reserve(store, ("POST", "/p", "k1"))  # evicts k0
    first.complete(_RESPONSE)
    assert len(store) == 1


def test_a_late_completion_cannot_overwrite_a_newer_reservation_of_the_same_key() -> None:
    clock = _Clock()
    store = _store(clock)
    stale = _reserve(store, _SLOT)
    clock.now += _TTL  # the first request's reservation expired
    fresh = _reserve(store, _SLOT)
    stale.complete(_RESPONSE)
    with pytest.raises(RequestInProgressError):
        store.begin(_SLOT, "f1")
    fresh.release()
