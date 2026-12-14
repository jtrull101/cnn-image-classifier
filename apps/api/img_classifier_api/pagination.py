"""Opaque cursors for list endpoints.

A cursor names the last item a client saw, so the next page starts after it even when items are
added or removed meanwhile, which an offset cannot promise. Clients treat it as a string to hand
back; its content is not part of the contract.
"""

import json

_MAX_CURSOR_LENGTH = 512


class InvalidCursorError(ValueError):
    """The cursor was not made by this API, or was altered."""


def encode_cursor(*parts: str) -> str:
    """Pack ``parts`` into a cursor: hexadecimal, so it needs no escaping in a URL."""
    return json.dumps(list(parts)).encode().hex()


def decode_cursor(cursor: str, expected_parts: int) -> tuple[str, ...]:
    """The parts packed by ``encode_cursor``; raises ``InvalidCursorError`` for anything else."""
    if len(cursor) > _MAX_CURSOR_LENGTH:
        raise InvalidCursorError("cursor is not valid")
    try:
        parts = json.loads(bytes.fromhex(cursor))
    except ValueError:
        raise InvalidCursorError("cursor is not valid") from None
    if (
        not isinstance(parts, list)
        or len(parts) != expected_parts
        or not all(isinstance(part, str) for part in parts)
    ):
        raise InvalidCursorError("cursor is not valid")
    return tuple(parts)


def decode_page_cursor(
    cursor: str | None, skip: int, expected_parts: int
) -> tuple[str, ...] | None:
    """The parts of the request's cursor, or None when it has none.

    A cursor and an offset both say where the page starts, so giving both is refused.
    """
    if cursor is None:
        return None
    if skip:
        raise InvalidCursorError("cursor cannot be combined with skip")
    return decode_cursor(cursor, expected_parts)
