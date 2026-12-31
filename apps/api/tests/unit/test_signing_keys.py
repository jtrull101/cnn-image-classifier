"""Signing keys refresh in the background, so requests answer from the cached keys meanwhile."""

import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

import pytest
from jwt import PyJWKClient, PyJWKClientConnectionError, PyJWKClientError, PyJWKSetError
from oidc_tokens import KEY_ID, USER_ROLE, Signer

from img_classifier_api.auth import _SigningKeys, _start_in_background

pytestmark = pytest.mark.unit

_SIGNER = Signer.generate()
_REFRESH_AFTER = 240.0
_RETRY_AFTER = 30.0
_START = 1000.0
_CONCURRENT_CALLERS = 20
_CALLS = 400
_CALL_DEADLINE_SECONDS = 30


class _ScriptedClient(PyJWKClient):
    """A real PyJWKClient whose network fetch is replaced by ``fetch``."""

    def __init__(self, fetch: Callable[[], dict[str, Any]]) -> None:
        """Point at a dummy endpoint; every fetch calls ``fetch`` instead."""
        super().__init__("https://keys.test/certs")
        self._scripted_fetch = fetch

    def fetch_data(self) -> Any:
        """The scripted reply, recorded as pyjwt records a real fetch."""
        return self._scripted_fetch()


@dataclass
class _Rig:
    """A key cache with a hand-moved clock, a scripted endpoint and refreshes run on demand."""

    now: float = _START
    replies: list[Callable[[], dict[str, Any]]] = field(default_factory=list)
    fetches: int = 0
    started: list[Callable[[], None]] = field(default_factory=list)
    start: Callable[[Callable[[], None]], None] | None = None
    keys: _SigningKeys = field(init=False)

    def __post_init__(self) -> None:
        """Build the cache around a client whose fetch follows ``replies``."""
        self.keys = _SigningKeys(
            _ScriptedClient(self._fetch),
            refresh_after=_REFRESH_AFTER,
            retry_after=_RETRY_AFTER,
            clock=lambda: self.now,
            start=self.start or self.started.append,
        )

    def _fetch(self) -> dict[str, Any]:
        """The next scripted reply, or the signer's keys once the script runs out."""
        self.fetches += 1
        reply = self.replies.pop(0) if self.replies else _SIGNER.jwks
        return reply()

    def verify(self) -> str:
        """The key ID that signed a fresh token."""
        key = self.keys.for_token(_SIGNER.token(USER_ROLE))
        assert key.key_id is not None
        return key.key_id

    def run_refreshes(self) -> None:
        """Run, in order, every refresh requests have started."""
        while self.started:
            self.started.pop(0)()


def _down() -> dict[str, Any]:
    """An unreachable endpoint."""
    raise PyJWKClientConnectionError("connection refused")


def _empty() -> dict[str, Any]:
    """An endpoint that answers with no usable keys."""
    raise PyJWKSetError("The JWK Set did not contain any keys")


def _not_json() -> dict[str, Any]:
    """An endpoint that answers with something other than a key set."""
    raise PyJWKClientError("The JWKS endpoint did not return a JSON object")


@pytest.mark.parametrize(
    ("elapsed", "refreshes"),
    [
        pytest.param(0.0, 0, id="just-fetched->none"),
        pytest.param(_REFRESH_AFTER - 1, 0, id="before-due->none"),
        pytest.param(_REFRESH_AFTER, 1, id="due->one"),
        pytest.param(_REFRESH_AFTER * 10, 1, id="long-overdue->one"),
    ],
)
def test_a_refresh_starts_once_it_is_due(elapsed: float, refreshes: int) -> None:
    """The first request fetches; later ones start a refresh only after the interval."""
    rig = _Rig()
    rig.verify()
    rig.now += elapsed

    assert rig.verify() == KEY_ID
    assert (rig.fetches, len(rig.started)) == (1, refreshes)


def test_requests_use_the_cached_keys_while_a_refresh_is_pending() -> None:
    """A started refresh hasn't fetched yet, and requests don't wait for it."""
    rig = _Rig()
    rig.verify()
    rig.now += _REFRESH_AFTER

    answered = [rig.verify() for _ in range(3)]

    assert answered == [KEY_ID] * 3
    assert (rig.fetches, len(rig.started)) == (1, 1)


def test_a_refresh_fetches_and_sets_the_next_one_a_full_interval_away() -> None:
    """After a refresh the cache is fresh, and the next refresh is due an interval later."""
    rig = _Rig()
    rig.verify()
    rig.now += _REFRESH_AFTER
    rig.verify()
    rig.run_refreshes()

    rig.now += _REFRESH_AFTER - 1
    rig.verify()
    assert (rig.fetches, rig.started) == (2, [])
    rig.now += 1
    rig.verify()
    assert len(rig.started) == 1


@pytest.mark.parametrize("failure", [_down, _empty, _not_json], ids=["down", "empty", "not-json"])
def test_a_failed_refresh_keeps_the_keys_and_retries_sooner(
    failure: Callable[[], dict[str, Any]], caplog: pytest.LogCaptureFixture
) -> None:
    """Keycloak failing mid-life costs no requests; the cache retries after the short delay."""
    rig = _Rig(replies=[_SIGNER.jwks, failure])
    rig.verify()
    rig.now += _REFRESH_AFTER
    rig.verify()
    with caplog.at_level(logging.WARNING):
        rig.run_refreshes()

    assert "Could not refresh the identity provider's signing keys" in caplog.text
    assert rig.verify() == KEY_ID
    rig.now += _RETRY_AFTER - 1
    rig.verify()
    assert rig.started == []
    rig.now += 1
    rig.verify()
    assert len(rig.started) == 1


def test_a_failure_log_names_the_error_but_not_its_details(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Error text can carry hostnames; the warning keeps only the error's type."""
    rig = _Rig(replies=[_SIGNER.jwks, _down])
    rig.verify()
    rig.now += _REFRESH_AFTER
    rig.verify()
    with caplog.at_level(logging.WARNING):
        rig.run_refreshes()

    assert [record.getMessage() for record in caplog.records] == [
        "Could not refresh the identity provider's signing keys: PyJWKClientConnectionError"
    ]


def test_an_unexpected_error_still_lets_the_next_refresh_start() -> None:
    """A bug in a refresh propagates, but never leaves the cache thinking one is running."""

    def _broken() -> dict[str, Any]:
        raise RuntimeError("bug")

    rig = _Rig(replies=[_SIGNER.jwks, _broken])
    rig.verify()
    rig.now += _REFRESH_AFTER
    rig.verify()
    with pytest.raises(RuntimeError, match="bug"):
        rig.run_refreshes()

    rig.now += _RETRY_AFTER
    rig.verify()
    assert len(rig.started) == 1


def test_no_keys_yet_and_keycloak_down_fails_the_request() -> None:
    """Without cached keys there is nothing to serve from, so the request reports the outage."""
    rig = _Rig(replies=[_down])

    with pytest.raises(PyJWKClientConnectionError):
        rig.verify()


def test_concurrent_requests_start_exactly_one_refresh() -> None:
    """However many callers find the refresh due at once, one of them starts it."""
    lock = threading.Lock()
    started: list[Callable[[], None]] = []

    def _record(task: Callable[[], None]) -> None:
        with lock:
            started.append(task)

    rig = _Rig(start=_record)
    rig.verify()
    rig.now += _REFRESH_AFTER
    token = _SIGNER.token(USER_ROLE)

    with ThreadPoolExecutor(_CONCURRENT_CALLERS) as pool:
        calls = [pool.submit(rig.keys.for_token, token) for _ in range(_CALLS)]
        ids = {call.result(timeout=_CALL_DEADLINE_SECONDS).key_id for call in calls}

    assert ids == {KEY_ID}
    assert (rig.fetches, len(started)) == (1, 1)


def test_requests_finish_while_a_refresh_is_stuck_on_keycloak() -> None:
    """A refresh that hangs (Keycloak slow) delays no request: the load test's 6 s stalls."""
    release = threading.Event()

    def _stuck() -> dict[str, Any]:
        release.wait(_CALL_DEADLINE_SECONDS)
        return _SIGNER.jwks()

    rig = _Rig(replies=[_SIGNER.jwks, _stuck])
    rig.verify()
    rig.now += _REFRESH_AFTER
    rig.verify()
    token = _SIGNER.token(USER_ROLE)
    refresher = threading.Thread(target=rig.run_refreshes)
    refresher.start()
    try:
        with ThreadPoolExecutor(_CONCURRENT_CALLERS) as pool:
            calls = [pool.submit(rig.keys.for_token, token) for _ in range(_CALLS)]
            ids = {call.result(timeout=_CALL_DEADLINE_SECONDS).key_id for call in calls}
        assert not release.is_set()
    finally:
        release.set()
        refresher.join(_CALL_DEADLINE_SECONDS)

    assert ids == {KEY_ID}
    assert rig.fetches == 2


def test_a_background_refresh_runs_on_its_own_daemon_thread() -> None:
    """The refresh leaves the request's thread, and never keeps the process from exiting."""
    ran = threading.Event()
    seen: list[threading.Thread] = []

    def _task() -> None:
        seen.append(threading.current_thread())
        ran.set()

    _start_in_background(_task)

    assert ran.wait(_CALL_DEADLINE_SECONDS)
    (thread,) = seen
    assert (thread.name, thread.daemon) == ("jwks-refresh", True)
    assert thread is not threading.current_thread()
