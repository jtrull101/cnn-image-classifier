"""Opaque cursors for list endpoints.

A cursor names the last item a client saw, so the next page starts after it even when items are
added or removed meanwhile, which an offset cannot promise. Clients treat it as a string to hand
back; its content is not part of the contract.
"""

import json
from binascii import unhexlify
from collections.abc import Callable, Sequence
from typing import Annotated

from fastapi import Query

_MAX_CURSOR_LENGTH = 512
_NAME_PREFIX = "n"
MAX_NAME_BYTES = (_MAX_CURSOR_LENGTH - len(_NAME_PREFIX)) // 2
MAX_PAGE_SIZE = 1000
DEFAULT_PAGE_SIZE = 100

# The query parameters every list route takes, so they are documented once.
PageLimit = Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE, description="Items per page")]
PageSkip = Annotated[int, Query(ge=0, description="Items to skip; use `cursor` instead")]
PageCursor = Annotated[
    str | None,
    Query(description="`next_cursor` of the previous page; not allowed together with `skip`"),
]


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
        if cursor.startswith(_NAME_PREFIX) and cursor != _NAME_PREFIX:
            parts = [unhexlify(cursor.removeprefix(_NAME_PREFIX)).decode()]
        else:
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


def page_by_name[T](
    items: Sequence[T], name_of: Callable[[T], str], limit: int, cursor: str | None, skip: int
) -> tuple[Sequence[T], str | None]:
    """One page of ``items`` in name order, and the cursor of the next page if there is one.

    The cursor holds the last name returned, so the next page starts after it even if that item
    was removed, or others were added, in between.

    Raises:
        InvalidCursorError: the cursor is not valid, or is combined with ``skip``.
    """
    ordered = sorted(items, key=name_of)
    after = decode_page_cursor(cursor, skip, 1)
    remaining = ordered if after is None else [i for i in ordered if name_of(i) > after[0]]
    page = remaining[skip : skip + limit]
    more = len(remaining) > skip + limit
    return page, _name_cursor(name_of(page[-1])) if page and more else None


def _name_cursor(name: str) -> str:
    """Keep legacy cursors when possible and omit JSON overhead for long names."""
    cursor = encode_cursor(name)
    if len(cursor) <= _MAX_CURSOR_LENGTH:
        return cursor
    return _NAME_PREFIX + name.encode().hex()
