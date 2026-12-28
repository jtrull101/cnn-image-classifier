"""Validate and persist independently recoverable browser history entries."""

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, FiniteFloat, StrictStr
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from img_classifier_api.crud.predictions import create_prediction
from img_classifier_api.models.prediction import PredictionHistory
from img_classifier_api.timestamps import UtcDatetime


def _storage_time(value: datetime) -> datetime:
    """Normalize before SQLite discards the offset, preserving the original instant."""
    return value.astimezone(UTC)


class ImportedPrediction(BaseModel):
    """One browser record, validated separately to preserve partial sync results."""

    model_config = ConfigDict(frozen=True)

    image_name: StrictStr
    model_name: StrictStr
    predicted_class: StrictStr
    confidence: FiniteFloat
    probabilities: dict[str, FiniteFloat]
    image_hash: StrictStr | None = None
    user_session: StrictStr | None = None
    image_thumbnail: StrictStr | None = None
    timestamp: Annotated[UtcDatetime, AfterValidator(_storage_time)] | None = None


def stored_hashes(db: Session, entries: Sequence[Mapping[str, object]]) -> set[str]:
    """Read existing hashes once, leaving malformed entries for per-row validation."""
    hashes = {
        value for entry in entries if isinstance(value := entry.get("image_hash"), str) and value
    }
    if not hashes:
        return set()
    rows = db.query(PredictionHistory.image_hash).filter(PredictionHistory.image_hash.in_(hashes))
    return {row[0] for row in rows}


def save_once(db: Session, entry: ImportedPrediction, known: set[str]) -> bool:
    """Return false for duplicates and restore the session before propagating a failed write."""
    digest = entry.image_hash
    if digest and digest in known:
        return False
    try:
        create_prediction(db, entry.model_dump())
    except SQLAlchemyError:
        db.rollback()
        raise
    if digest:
        known.add(digest)
    return True
