"""Time zones for the API: every date-time it returns says which offset it is in."""

from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator


def as_utc(value: datetime) -> datetime:
    """``value`` with an offset: a naive one is UTC (SQLite drops the zone of stored times)."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


UtcDatetime = Annotated[datetime, AfterValidator(as_utc)]
"""A response date-time that always serialises with an offset, as RFC 3339 requires."""
