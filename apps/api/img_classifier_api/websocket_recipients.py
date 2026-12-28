"""Select recipients for a single WebSocket frame."""

from collections.abc import Iterator
from collections.abc import Set as AbstractSet

from fastapi import WebSocket


def recipients(members: AbstractSet[WebSocket]) -> Iterator[WebSocket]:
    """Snapshot before the first send and recheck membership after each await."""
    return (viewer for viewer in tuple(members) if viewer in members)
