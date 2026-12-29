"""Validate and persist independently recoverable browser history entries."""

from collections.abc import Mapping, Sequence
from contextlib import nullcontext
from datetime import UTC, datetime
from itertools import batched
from sqlite3 import SQLITE_LIMIT_VARIABLE_NUMBER
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, FiniteFloat, StrictStr
from sqlalchemy import exists, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from img_classifier_api.crud.predictions import prediction_record
from img_classifier_api.models.prediction import PredictionHistory
from img_classifier_api.timestamps import UtcDatetime


def _storage_time(value: datetime) -> datetime:
    """Normalize before SQLite discards the offset, preserving the original instant."""
    try:
        return value.astimezone(UTC)
    except OverflowError as error:
        raise ValueError from error


def _utf8(value: str) -> str:
    """Reject unpaired surrogates before SQLite writes or JSON serialization."""
    value.encode()
    return value


def import_text(value: object) -> str | None:
    """Read a safe lookup key or error label before validating the complete row."""
    if not isinstance(value, str):
        return None
    try:
        return _utf8(value)
    except UnicodeEncodeError:
        return None


HistoryText = Annotated[StrictStr, AfterValidator(_utf8)]
HistoryTimestamp = Annotated[UtcDatetime, AfterValidator(_storage_time)]


class ImportedPrediction(BaseModel):
    """One browser record, validated separately to preserve partial sync results."""

    model_config = ConfigDict(frozen=True)

    image_name: HistoryText
    model_name: HistoryText
    predicted_class: HistoryText
    confidence: FiniteFloat
    probabilities: dict[HistoryText, FiniteFloat]
    image_hash: HistoryText | None = None
    user_session: HistoryText | None = None
    image_thumbnail: HistoryText | None = None
    timestamp: HistoryTimestamp | None = None


def stored_hashes(db: Session, entries: Sequence[Mapping[str, object]]) -> set[str]:
    """Look up distinct hashes in groups that fit the connection's bind limit."""
    hashes = {value for entry in entries if (value := import_text(entry.get("image_hash")))}
    if not hashes:
        return set()
    connection = db.connection().connection.driver_connection
    if connection is None:
        raise SQLAlchemyError
    limit = connection.getlimit(SQLITE_LIMIT_VARIABLE_NUMBER)
    if not limit:
        raise SQLAlchemyError
    column = PredictionHistory.image_hash
    return {
        digest
        for group in batched(hashes, limit)
        for (digest,) in db.query(column).filter(column.in_(group))
    }


def save_once(db: Session, entry: ImportedPrediction, known: set[str], *, has_writes: bool) -> bool:
    """Flush a new row inside the caller's transaction and reserve only successful hashes."""
    digest = entry.image_hash
    if digest and digest in known:
        return False
    # SQLite starts its outer transaction on the first insert. A savepoint
    # before that would commit the first row when released.
    with db.begin_nested() if has_writes else nullcontext():
        row = prediction_record(entry.model_dump())
        db.add(row)
        db.flush()
        # The first lookup can race another import. SQLite now holds the writer
        # lock, so only this uncommitted row can be a late duplicate.
        if digest and db.scalar(
            select(
                exists().where(
                    PredictionHistory.image_hash == digest, PredictionHistory.id != row.id
                )
            )
        ):
            db.delete(row)
            return False
    if digest:
        known.add(digest)
    return True
