"""``Idempotency-Key`` for requests that start work, so a retry does not start it twice.

A client that times out cannot know whether its request ran. With a key it can send the same request
again: the first outcome is replayed instead of a second job being started. Keys are remembered in
this process for a day, like the job stores; the API runs one worker.

The check is a route dependency (``idempotency``), so it runs after the router's authentication and
an unauthenticated caller never sees a stored response. ``IdempotencyMiddleware`` records the
response of a request that reserved a key.
"""

import hashlib
import re
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Annotated, Any

from fastapi import FastAPI, Header, Request, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from img_classifier_api.problem import ProblemError
from img_classifier_api.schemas import error_response

IDEMPOTENCY_KEY_HEADER = "Idempotency-Key"
REPLAYED_HEADER = "Idempotent-Replayed"

_KEY_PATTERN = re.compile(r"[\x21-\x7e]{1,255}")  # printable ASCII, no spaces
_STATE_ATTRIBUTE = "idempotency"
_DEFAULT_TTL_SECONDS = 24 * 60 * 60
_DEFAULT_CAPACITY = 10_000
_DEFAULT_MAX_RESPONSE_BYTES = 64 * 1024
_SUCCESS = range(200, 300)

# For a route's ``responses``: what the dependency can answer besides the route's own results.
IDEMPOTENCY_RESPONSES: dict[int | str, dict[str, Any]] = {
    400: error_response("The Idempotency-Key is malformed"),
    409: error_response("A request with this Idempotency-Key is still running"),
    422: error_response("The Idempotency-Key was used for a different request"),
}

type Slot = tuple[str, str, str]  # method, path, key


class KeyReusedError(Exception):
    """The key was already used for a different request."""


class RequestInProgressError(Exception):
    """The request with this key has not finished yet."""


@dataclass(frozen=True)
class StoredResponse:
    """What is replayed: the status, the body and its media type."""

    status: int
    body: bytes
    media_type: str


@dataclass(frozen=True)
class _Entry:
    """One remembered key: the request it belongs to, who owns it and its response once finished."""

    fingerprint: str
    owner: object
    expires_at: float
    response: StoredResponse | None = None


@dataclass(frozen=True)
class Reservation:
    """The right to run the request for a key; finish it with ``complete`` or ``release``."""

    store: "IdempotencyStore"
    slot: Slot
    owner: object

    def complete(self, response: StoredResponse) -> None:
        """Remember ``response`` for repeats of this request."""
        self.store.complete(self, response)

    def release(self) -> None:
        """Forget an unfinished request, so the key can be used again."""
        self.store.release(self)


class IdempotencyStore:
    """Remembers requests by key for a limited time and a limited number."""

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        ttl_seconds: float = _DEFAULT_TTL_SECONDS,
        capacity: int = _DEFAULT_CAPACITY,
        max_response_bytes: int = _DEFAULT_MAX_RESPONSE_BYTES,
    ) -> None:
        self._clock = clock
        self._ttl = ttl_seconds
        self._capacity = capacity
        self._max_response_bytes = max_response_bytes
        self._entries: OrderedDict[Slot, _Entry] = OrderedDict()

    def __len__(self) -> int:
        return len(self._entries)

    def begin(self, slot: Slot, fingerprint: str) -> Reservation | StoredResponse:
        """Reserve a new key, or return the stored response of a finished request.

        Raises:
            KeyReusedError: the key belongs to a different request.
            RequestInProgressError: the same request is still running.
        """
        entry = self._live(slot)
        if entry is None:
            owner = object()
            self._entries[slot] = _Entry(fingerprint, owner, self._clock() + self._ttl)
            while len(self._entries) > self._capacity:
                del self._entries[next(iter(self._entries))]  # the oldest
            return Reservation(self, slot, owner)
        if entry.fingerprint != fingerprint:
            raise KeyReusedError
        if entry.response is None:
            raise RequestInProgressError
        return entry.response

    def complete(self, reservation: Reservation, response: StoredResponse) -> None:
        """Keep ``response`` for the key, unless the reservation was lost or the response is too big."""
        entry = self._entries.get(reservation.slot)
        if entry is None or entry.owner is not reservation.owner:
            return
        if len(response.body) > self._max_response_bytes:
            del self._entries[reservation.slot]
            return
        self._entries[reservation.slot] = replace(
            entry, response=response, expires_at=self._clock() + self._ttl
        )

    def release(self, reservation: Reservation) -> None:
        """Drop an unfinished reservation; a finished one stays."""
        entry = self._entries.get(reservation.slot)
        if entry is not None and entry.owner is reservation.owner and entry.response is None:
            del self._entries[reservation.slot]

    def _live(self, slot: Slot) -> _Entry | None:
        """The entry for ``slot`` if it has not expired; an expired one is removed."""
        entry = self._entries.get(slot)
        if entry is not None and entry.expires_at <= self._clock():
            del self._entries[slot]
            return None
        return entry


class ReplayedResponse(Exception):
    """Raised by the dependency to answer a repeat with the stored response."""

    def __init__(self, response: StoredResponse) -> None:
        super().__init__()
        self.response = response


def _fingerprint(body: bytes) -> str:
    """A digest of the request body; the slot already holds the method, path and key."""
    return hashlib.sha256(body).hexdigest()


async def idempotency(
    request: Request,
    key: Annotated[
        str | None,
        Header(
            alias=IDEMPOTENCY_KEY_HEADER,
            description=(
                "Makes a retry safe: repeating the same request with the same key returns the first "
                "response (marked `Idempotent-Replayed: true`) instead of starting the work again. "
                "1 to 255 printable ASCII characters; remembered for 24 hours."
            ),
        ),
    ] = None,
) -> None:
    """Reserve the request's key, or replay its stored response; without a key do nothing."""
    if key is None:
        return
    slot = (request.method, request.url.path, key)
    outcome = reserve(request.app.state.idempotency, slot, await request.body())
    if isinstance(outcome, StoredResponse):
        raise ReplayedResponse(outcome)
    setattr(request.state, _STATE_ATTRIBUTE, outcome)


def reserve(store: IdempotencyStore, slot: Slot, body: bytes) -> Reservation | StoredResponse:
    """Reserve a key after authorization or return the original serialized receipt."""
    _, _, key = slot
    if not _KEY_PATTERN.fullmatch(key):
        raise ProblemError(
            400,
            f"{IDEMPOTENCY_KEY_HEADER} must be 1 to 255 printable ASCII characters",
            code="idempotency_key_invalid",
        )
    try:
        return store.begin(slot, _fingerprint(body))
    except KeyReusedError:
        raise ProblemError(
            422,
            f"This {IDEMPOTENCY_KEY_HEADER} was used for a different request",
            code="idempotency_key_reused",
        ) from None
    except RequestInProgressError:
        raise ProblemError(
            409,
            "A request with this Idempotency-Key is still running",
            code="idempotency_request_in_progress",
        ) from None


class IdempotencyMiddleware:
    """Records the response of a request that reserved a key, or frees the key if it failed."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Pass the request through, capturing its response when a key is reserved."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        status = 500
        media_type = ""
        chunks: list[bytes] = []

        async def capture(message: Message) -> None:
            """Publish a delivered receipt before Starlette starts the background job."""
            nonlocal status, media_type
            await send(message)
            reservation = _reservation(scope)
            if reservation is None:
                return
            if message["type"] == "http.response.start":
                status = message["status"]
                media_type = _content_type(message)
            elif message["type"] == "http.response.body" and status in _SUCCESS:
                chunks.append(message.get("body", b""))
                if not message.get("more_body", False):
                    reservation.complete(StoredResponse(status, b"".join(chunks), media_type))

        try:
            await self.app(scope, receive, capture)
        finally:
            reservation = _reservation(scope)
            if reservation is not None:
                reservation.release()


def _reservation(scope: Scope) -> Reservation | None:
    """The reservation the dependency made for this request, if any."""
    found = scope.get("state", {}).get(_STATE_ATTRIBUTE)
    return found if isinstance(found, Reservation) else None


def _content_type(message: Message) -> str:
    """The ``content-type`` of a response-start message, or an empty string."""
    for name, value in message.get("headers", ()):
        if name == b"content-type":
            return value.decode()
    return ""


def install(app: FastAPI, store: IdempotencyStore) -> None:
    """Give ``app`` its store, the replay handler and the recording middleware."""
    app.state.idempotency = store

    async def replay(_request: Request, error: Exception) -> Response:
        assert isinstance(error, ReplayedResponse)
        stored = error.response
        return Response(
            content=stored.body,
            status_code=stored.status,
            media_type=stored.media_type or None,
            headers={REPLAYED_HEADER: "true"},
        )

    app.add_exception_handler(ReplayedResponse, replay)
    app.add_middleware(IdempotencyMiddleware)
