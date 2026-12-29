"""A shared chronological order for SQLite history pages and exports."""

from datetime import datetime

from sqlalchemy import Column, ColumnElement, func, literal_column, tuple_
from sqlalchemy.orm import Query

from img_classifier_api.models.prediction import PredictionHistory

# SQLite matches expression indexes only when the fixed SQL literals are identical.
_ZERO_FRACTION = literal_column("'.000000'")
_EMPTY = literal_column("''")


def _instant(value: Column[datetime] | datetime) -> ColumnElement[str]:
    """Match SQLite CURRENT_TIMESTAMP seconds to SQLAlchemy's six-digit fractions."""
    return func.replace(value, _ZERO_FRACTION, _EMPTY)


def ordered_history(
    query: Query[PredictionHistory],
    *,
    after: tuple[datetime, int] | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
) -> Query[PredictionHistory]:
    """Use the same inclusive time bounds and strict cursor order at either precision."""
    timestamp = _instant(PredictionHistory.timestamp)
    if start_date is not None:
        query = query.filter(timestamp >= _instant(start_date))
    if end_date is not None:
        query = query.filter(timestamp <= _instant(end_date))
    if after is not None:
        seen_at, seen_id = after
        query = query.filter(
            tuple_(timestamp, PredictionHistory.id) < tuple_(_instant(seen_at), seen_id)
        )
    return query.order_by(timestamp.desc(), PredictionHistory.id.desc())
