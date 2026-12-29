"""Validate and persist independently recoverable browser history entries."""

from collections.abc import Mapping, Sequence
from contextlib import nullcontext
from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, FiniteFloat, StrictStr
from sqlalchemy import exists, select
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
    """Read existing hashes once, leaving malformed entries for per-row validation."""
    hashes = {value for entry in entries if (value := import_text(entry.get("image_hash")))}
    if not hashes:
        return set()
    rows = db.query(PredictionHistory.image_hash).filter(PredictionHistory.image_hash.in_(hashes))
    return {row[0] for row in rows}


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
